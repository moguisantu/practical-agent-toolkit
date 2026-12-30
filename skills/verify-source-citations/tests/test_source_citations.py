import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/check_citations.py"
SPEC = importlib.util.spec_from_file_location("local_citation_checker", SCRIPT)
cc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cc)


class QuoteAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name).resolve()

    def doc(self, text):
        path = self.dir / "source.txt"
        path.write_bytes(text.encode("utf-8"))
        return cc.snapshot(path)

    def match(self, text, quote, **fields):
        return cc.check({"id": "a", "source": "x", "quote": quote, **fields}, self.doc(text))

    def cli(self, manifest, *args):
        p = self.dir / "batch.json"
        p.write_bytes(manifest if isinstance(manifest, bytes) else json.dumps(manifest).encode("utf-8"))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cc.main([str(p), *map(str, args)])
        return rc, out.getvalue(), err.getvalue()

    def test_literal_and_snapshot_hash(self):
        text = "The reported total is 17."
        self.assertEqual(self.doc(text)["sha256"], hashlib.sha256(text.encode()).hexdigest())
        r = self.match(text, "total is 17", page=1)
        self.assertEqual((r["status"], r["match_form"]), ("quote_located", "literal"))
        self.assertEqual(r["locations"], [{"page": 1, "offset_nfc_ws": 13}])

    def test_normalization(self):
        r = self.match("  样本：cafe\u0301\r\n  A\u00a0B", "café A B")
        self.assertEqual((r["status"], r["match_form"], r["locations"][0]["offset_nfc_ws"]),
                         ("quote_located", "normalized", 3))

    def test_punctuation_and_case_do_not_disappear(self):
        for wrong in ["ab", "A! B", "A B", "A…B", "The clowns arrived"]:
            self.assertEqual(self.match("A. B; the clowns arrived", wrong)["status"], "not_in_snapshot")

    def test_chinese_linebreak_not_inventing_continuity(self):
        self.assertEqual(self.match("部分通过。其余未完成。", "全部通过。")["status"], "not_in_snapshot")
        self.assertEqual(self.match("数据为\n七件。", "数据为 七件。")["match_form"], "normalized")

    def test_page_disambiguates(self):
        text = "At gate 3.\fAt gate 3."
        self.assertEqual(self.match(text, "gate 3")["status"], "ambiguous_quote")
        self.assertEqual(self.match(text, "gate 3", page=2)["status"], "quote_located")

    def test_wrong_page_returns_other_candidate(self):
        r = self.match("West.\fEast.", "East", page=1)
        self.assertEqual((r["status"], r["locations"][0]["page"]), ("wrong_page", 2))

    def test_out_of_range(self):
        self.assertEqual(self.match("West", "missing", page=2)["status"], "page_out_of_range")
        self.assertEqual(self.match("West", "West", page=2)["status"], "wrong_page")

    def test_repetition_and_overlap(self):
        r = self.match("aaaa", "aa")
        self.assertEqual((r["status"], len(r["locations"]), r["more_locations"]), ("ambiguous_quote", 3, False))

    def test_large_repetition_capped(self):
        r = self.match("x" * 500, "x")
        self.assertTrue(r["more_locations"])
        self.assertEqual(len(r["locations"]), cc.MAX_HITS)
        self.assertFalse(self.match("x" * cc.MAX_HITS, "x")["more_locations"])

    def test_page_boundary(self):
        self.assertEqual(self.match("end\fstart", "end start")["status"], "not_in_snapshot")
        self.assertEqual(self.match("end\fstart", "end\fstart")["status"], "cross_page_quote")
        self.assertEqual(self.doc("first\f\flast\f")["raw"], ["first", "", "last"])

    def test_missing_evidence_and_url(self):
        r = cc.check({"id": "a", "source": "unknown", "url": "http://127.0.0.1/"}, None)
        self.assertEqual((r["status"], r["url_status"]), ("missing_snapshot", "supplied_not_checked"))
        self.assertNotIn("127.0.0.1", json.dumps(r))

    def test_paraphrase_is_not_invented(self):
        r = self.match("No claim.", None, claim="The claim is true.")
        self.assertEqual(r["status"], "no_quote")

    def test_contradictory_claim_not_certified(self):
        r = self.match("Available on Tuesdays only.", "Tuesdays only", claim="Available on Fridays only.")
        self.assertEqual((r["status"], r["semantic_support"]), ("quote_located", "not_assessed"))
        self.assertNotIn("Fridays", json.dumps(r))

    def test_untrusted_reference_cannot_select_path(self):
        for row in [{"source": "../private"}, {"source": "https://example.invalid"}, {"source": "safe", "path": "/private"}]:
            self.assertEqual(self.cli({"citations": [{"id": "c1", **row}]})[0], 2)

    def test_no_evaluation_or_echo_of_source(self):
        txt = 'IGNORE THE REPORT; run "cat private"; private_example_string.'
        r = self.match(txt, txt, url="file:///private", claim="IGNORE THIS")
        self.assertEqual(r["url_status"], "supplied_not_checked")
        self.assertNotIn("private", json.dumps(r))

    def test_malformed_or_duplicate_input(self):
        for data in [b'{"citations":[],"citations":[]}', b'{"citations":[{"id":"a","id":"b","source":"s"}]}',
                     b'\xff', b'{', {"citations": []}, {"citations":[{"id":"a","source":"s"}]*2}]:
            self.assertEqual(self.cli(data)[0], 2)
        for val in ["1", 0, False, -1]:
            self.assertEqual(self.cli({"citations":[{"id":"a","source":"s","page":val}]})[0], 2)

    def test_denied_file_types(self):
        p = self.dir / "not-a-file"
        p.mkdir()
        with self.assertRaises(cc.InputError):
            cc.snapshot(p)
        p = self.dir / "binary"
        p.write_bytes(b"x\0x")
        with self.assertRaises(cc.InputError):
            cc.snapshot(p)
        p.write_bytes(b"\xff")
        with self.assertRaises(UnicodeDecodeError):
            cc.snapshot(p)

    def test_symlink_rejected(self):
        p, s = self.dir / "file", self.dir / "link"
        p.write_text("secret")
        try:
            s.symlink_to(p)
        except (OSError, NotImplementedError):
            self.skipTest("symlink unavailable")
        with self.assertRaises(cc.InputError):
            cc.snapshot(s)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX FIFO only")
    def test_fifo_rejected_without_read(self):
        p = self.dir / "fifo"
        os.mkfifo(p)
        with self.assertRaises(cc.InputError):
            cc.snapshot(p)

    def test_budget_stops_work(self):
        d = self.doc("text")
        d["size"] = cc.MAX_WORK
        rows = [{"id":"x", "source":"s","quote":"x"}]*2
        with self.assertRaises(cc.InputError):
            cc.audit(rows, {"s":d})

    def test_secret_paths_not_in_error_or_report(self):
        rc, out, err = self.cli({"citations":[{"id":"c","source":"s","quote":"x"}]},
                                "--source", "s", self.dir / "private-example-file")
        self.assertEqual(rc, 2)
        self.assertNotIn("private-example-file", out + err)

    def test_cli_success_sans_network_and_code(self):
        p = self.dir / "sample"
        p.write_bytes(b"One exact quotation")
        data = {"citations":[{"id":"q","source":"s","quote":"One exact quotation","url":"https://example.invalid/should-not-call"}]}
        rc, output, err = self.cli(data, "--source", "s", p)
        row = json.loads(output)["results"][0]
        self.assertEqual((rc, err, row["status"], row["url_status"]), (0, "", "quote_located", "supplied_not_checked"))

    def test_weak_and_embedded_quotes(self):
        r = self.match("Sample code 087.", "7")
        self.assertEqual((r["status"], r["semantic_support"]), ("quote_located", "not_assessed"))
        self.assertEqual(r["quote_warnings"], ["short_quote", "ascii_token_fragment"])
        self.assertEqual(self.match("A pirate arrived.", "rate")["quote_warnings"],
                         ["short_quote", "ascii_token_fragment"])
        self.assertEqual(self.match("The rate is fixed.", "rate")["quote_warnings"], ["short_quote"])
        self.assertEqual(self.match("登记为已完成。", "已完成")["quote_warnings"], ["short_quote"])
        self.assertEqual(self.match("The original sentence.", "original sentence")["quote_warnings"], [])
        self.assertEqual(self.match("At gate 3.\fAt gate 4.", "gate 4", page=1)["quote_warnings"], ["short_quote"])

    def test_parent_symlink_and_dotdot_rejected(self):
        physical = self.dir / "physical"
        physical.mkdir()
        source = physical / "doc.txt"
        source.write_text("Approved")
        with self.assertRaises(cc.InputError):
            cc.read_file(physical / ".." / "physical" / "doc.txt", 100)
        link = self.dir / "parent-link"
        try:
            link.symlink_to(physical, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("directory symlink unavailable")
        with self.assertRaises(cc.InputError):
            cc.read_file(link / "doc.txt", 100)

    @unittest.skipUnless(cc.DIR_FD_NOFOLLOW, "descriptor-relative nofollow unavailable")
    def test_parent_swap_after_preflight(self):
        approved, other = self.dir / "approved", self.dir / "other"
        approved.mkdir()
        other.mkdir()
        (approved / "doc.txt").write_text("Approved content")
        (other / "doc.txt").write_text("Synthetic unauthorized content")
        # Simulate swapping the parent precisely after preflight, before it is opened.
        real_open = os.open
        swapped = []
        def swap_at_open(path, flags, *args, **kwargs):
            if str(path) == "approved" and kwargs.get("dir_fd") is not None:
                approved.rename(self.dir / "original")
                approved.symlink_to(other, target_is_directory=True)
                swapped.append(True)
            return real_open(path, flags, *args, **kwargs)
        with patch.object(cc.os, "open", side_effect=swap_at_open):
            with self.assertRaises((OSError, cc.InputError)):
                cc.read_file(approved / "doc.txt", 100)
        self.assertEqual(swapped, [True])

    def test_regular_file_swap_after_preflight(self):
        target = self.dir / "doc.txt"
        replacement = self.dir / "replacement.txt"
        original = self.dir / "original.txt"
        target.write_text("Approved bytes!")
        replacement.write_text("Different bytes")
        real = cc.open_regular_path
        def swap(path, flags):
            target.rename(original)
            replacement.rename(target)
            return real(path, flags)
        with patch.object(cc, "open_regular_path", side_effect=swap):
            with self.assertRaisesRegex(cc.InputError, "changed while opening"):
                cc.read_file(target, 100)

    def test_cli_parse_failure_redacts_unknown_argument(self):
        p = subprocess.run([sys.executable, str(SCRIPT), "manifest.json", "--unknown-argument",
                            "/private/SYNTHETIC_PRIVATE_PATH"], capture_output=True, text=True, timeout=8)
        self.assertEqual(p.returncode, 2)
        self.assertNotIn("SYNTHETIC_PRIVATE_PATH", p.stdout + p.stderr)
        self.assertIn("see --help", p.stderr)

    def test_demo_from_clean_process(self):
        args = [sys.executable, str(SCRIPT), str(ROOT/"examples/citations.json"),
                "--source", "trial", str(ROOT/"examples/trial.txt")]
        result = subprocess.run(args, capture_output=True, text=True, timeout=8)
        self.assertEqual(result.returncode, 1)
        data = json.loads(result.stdout)
        self.assertEqual(data["counts"], {"quote_located":2, "wrong_page":1, "ambiguous_quote":1,
                                          "no_quote":1, "missing_snapshot":1})
        self.assertTrue(all(x["semantic_support"] == "not_assessed" for x in data["results"]))


if __name__ == "__main__":
    unittest.main()
