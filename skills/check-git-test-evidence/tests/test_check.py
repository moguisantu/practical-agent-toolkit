"""Black-box offline tests. All input commits are disposable synthetic fixtures."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = Path(__file__).resolve().parents[1]/"scripts"/"check.py"

class EvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.t = Path(tmp.name).resolve(); self.repo = self.t/"fixture"; self.repo.mkdir()
        self.env = {"PATH":os.defpath,"HOME":str(self.t),"GIT_CONFIG_NOSYSTEM":"1", "GIT_CONFIG_GLOBAL":os.devnull}
        self.git("init","-q")
        (self.repo/"lib.py").write_text("one")
        self.git("add","."); self.git("commit","-qm","first")
        self.base = self.git("rev-parse","HEAD")
        (self.repo/"lib.py").write_text("two")
        (self.repo/"test_unit.py").write_text("stub")
        (self.repo/"docs").mkdir()
        (self.repo/"docs"/"new\nline.md").write_text("doc")
        (self.repo/".env").write_text("NEVER-SHOW-THIS")
        (self.repo/"fake_link").symlink_to("DO-NOT-FOLLOW-THIS")
        self.git("add","."); self.git("commit","-qm","next")
        self.head,self.tree = self.git("rev-parse","HEAD"),self.git("rev-parse","HEAD^{tree}")
        self.e = self.t/"receipt.json"
    def git(self,*args):
        return subprocess.check_output(["git","-c","user.name=Fixture","-c","user.email=test@example.invalid",
            *args],cwd=self.repo,env=self.env,stderr=subprocess.DEVNULL,text=True).strip()
    def runcli(self,*args,env_extra=None):
        return subprocess.run([sys.executable,"-I",str(SCRIPT),"--repo", str(self.repo),
             "--base",self.base,"--head",self.head,*args],capture_output=True,text=True,env={**self.env,**(env_extra or {})},timeout=10)
    def record(self,**fields):
        obj=dict(format="test-receipt/v1",commit=self.head,tree=self.tree,argv=["python","-m","unittest"],state="completed",exit_code=0)
        obj.update(fields); self.e.write_text(json.dumps(obj)); return obj
    def call(self,*args,code=0):
        res=self.runcli("--evidence",str(self.e),*args)
        self.assertEqual(res.returncode,code,res.stderr)
        return json.loads(res.stdout) if code != 2 else res.stderr
    def test_exact_record_and_full_diff(self):
        self.record()
        r=self.call("--expect-argv",'["python","-m","unittest"]')
        self.assertEqual(r["counts"],dict(source=1,test=1,docs=1,symlink=1,**{"sensitive-name":1}))
        self.assertEqual(r["evidence"]["command"],"match")
        self.assertFalse(r["test_success_proven"])
        self.assertFalse(r["evidence"]["directly_observed_execution"])
        self.assertIn("docs/new\nline.md",[c["path"] for c in r["changes"]])
        self.assertNotIn("NEVER-SHOW",str(r)); self.assertNotIn("DO-NOT-FOLLOW",str(r))
    def test_receipt_different_tree_or_commit(self):
        for change in (dict(tree="0"*40),dict(commit=self.base)):
            with self.subTest(change=change):
                self.record(**change); self.assertEqual(self.call(code=1)["evidence"]["snapshot"],"mismatch")
    def test_exit_codes(self):
        for code in (1,5,127):
            with self.subTest(code=code):
                self.record(exit_code=code); r=self.call(code=1)
                self.assertEqual(r["evidence"]["outcome"],"reported-exit-nonzero")
                self.assertEqual(r["evidence"]["exit_code"],code)
    def test_non_completion(self):
        for state in ("skipped","not-run","unknown"):
            with self.subTest(state=state):
                self.record(state=state,exit_code=None)
                self.assertEqual(self.call(code=1)["evidence"]["outcome"],"reported-"+state)
    def test_no_receipt_is_unknown_not_skipped(self):
        r=self.runcli(); self.assertEqual(r.returncode,1,r.stderr)
        self.assertEqual(json.loads(r.stdout)["evidence"]["outcome"],"unknown")
    def test_argv_not_run_and_not_echoed(self):
        marker=self.t/"flag"
        self.record(argv=["touch",str(marker),"DO-NOT-ECHO"])
        r=self.call("--expect-argv",'["pytest"]',code=1); self.assertFalse(marker.exists())
        self.assertEqual(r["evidence"]["command"],"mismatch"); self.assertNotIn("DO-NOT-ECHO",str(r))
    def test_contradictory_and_malformed(self):
        for bad in (dict(state="skipped"),dict(exit_code=True),dict(argv="pytest"),dict(unknown_key=1),dict(state=[])):
            self.record(**bad); self.call(code=2)
        self.e.write_text('{"a":0,"a":1}'); self.call(code=2)
    def test_unstaged_staged_and_untracked_hidden(self):
        for name in ("unstaged.txt","only_in_index.txt"):
            (self.repo/name).write_text("nothing")
        self.git("add","only_in_index.txt"); before=self.git("status","--porcelain")
        self.record(); r=self.call()
        self.assertNotIn("only_in_index.txt",str(r)); self.assertNotIn("unstaged.txt",str(r))
        self.assertEqual(before,self.git("status","--porcelain"))
    def test_repo_private_config_not_read(self):
        self.record()
        # The local Git config is deliberately unparseable.
        (self.repo/".git"/"config").write_text("not valid git config [\n")
        self.call()
    def test_external_env_ignored(self):
        self.record()
        r=self.runcli("--evidence",str(self.e),env_extra={"GIT_DIR":"/bogus",
            "GIT_CONFIG_COUNT":"1","GIT_CONFIG_KEY_0":"diff.external","GIT_CONFIG_VALUE_0":"/bogus"})
        self.assertEqual(r.returncode,0,r.stderr)
    def test_symlink_input_refused(self):
        self.record(); s=self.t/"link.json"; s.symlink_to(self.e)
        self.assertEqual(self.runcli("--evidence",str(s)).returncode,2)
    def test_invalid_inputs_and_ref(self):
        self.record()
        self.assertEqual(self.runcli("--evidence",str(self.e),"--head","HEAD").returncode,2)
        self.assertEqual(self.runcli("--evidence",str(self.e),"--head",self.tree).returncode,2)
        self.assertEqual(self.runcli("--evidence",str(self.e),"--base","a"*40).returncode,2)
        self.e.write_text("X"*(2*1024*1024+1)); self.call(code=2)
    def ci(self,job="success",step="skipped",run="success"):
        return {"headSha":self.head,"status":"completed","conclusion":run,"jobs":[{"name":"unit",
            "status":"completed","conclusion":job,"steps":[{"name":"test","status":"completed","conclusion":step}]}]}
    def test_gh_skipped_step_even_if_job_passed(self):
        self.e.write_text(json.dumps(self.ci()))
        r=self.call("--job","unit","--step","test",code=1)["evidence"]
        self.assertEqual([r[x] for x in ("run_head","workflow","job","step","tested_checkout")],["match","success","success","skipped","unknown"])
    def test_gh_run_head_not_checkout_proof(self):
        obj=self.ci(step="success"); obj["headSha"]=self.base
        self.e.write_text(json.dumps(obj)); r=self.call("--job","unit","--step","test",code=1)["evidence"]
        self.assertEqual(r["run_head"],"mismatch"); self.assertEqual(r["tested_checkout"],"unknown")
        self.assertEqual(r["step"],"success"); self.assertFalse(r["directly_observed_execution"])
    def test_ci_ambiguous_and_in_progress(self):
        obj=self.ci(); obj["jobs"]*=2; obj["status"]="in_progress"; obj["conclusion"]=""
        self.e.write_text(json.dumps(obj)); r=self.call("--job","unit","--step","test",code=1)["evidence"]
        self.assertEqual((r["workflow"],r["job"],r["step"]),("in-progress","unknown","unknown"))
    def test_reject_alternate_db(self):
        (self.repo/".git"/"objects"/"info"/"alternates").write_text("/not-to-be-opened\n")
        self.record(); self.call(code=2)
    def test_cancel_failure_and_queued(self):
        for value in ("failure","cancelled","timed_out"):
            with self.subTest(value=value):
                obj=self.ci(job=value,step=value,run=value); self.e.write_text(json.dumps(obj))
                ev=self.call("--job","unit","--step","test",code=1)["evidence"]
                self.assertEqual([ev[k] for k in ("workflow","job","step")],[value]*3)
        obj=self.ci(); obj["status"]="queued"; obj["conclusion"]=""
        self.e.write_text(json.dumps(obj)); self.assertEqual(self.call(code=1)["evidence"]["workflow"],"not-started")
    def test_rename_shown_as_delete_add(self):
        self.base=self.head
        self.git("mv","lib.py","main.py"); self.git("commit","-qm","rename")
        self.head,self.tree=self.git("rev-parse","HEAD"),self.git("rev-parse","HEAD^{tree}")
        self.record(); r=self.call()
        self.assertEqual({x["path"]:x["status"] for x in r["changes"]},{"lib.py":"D","main.py":"A"})
    def test_sha256_commit_snapshots(self):
        self.repo = self.t/"sha256fixture"; self.repo.mkdir()
        try: self.git("init","-q","--object-format=sha256")
        except subprocess.CalledProcessError: self.skipTest("installed Git lacks SHA-256 repositories")
        self.git("commit","--allow-empty","-qm","base")
        self.base=self.git("rev-parse","HEAD"); (self.repo/"file.md").write_text("hello")
        self.git("add","file.md"); self.git("commit","-qm","head")
        self.head,self.tree=self.git("rev-parse","HEAD"),self.git("rev-parse","HEAD^{tree}")
        self.record(); r=self.call(); self.assertEqual(len(r["head_tree"]),64)
    def test_nested_loose_directory_and_file_symlinks_refused(self):
        self.record()
        db = self.repo / ".git" / "objects"
        loose_dir = db / self.head[:2]
        external = self.t / "outside-directory"
        loose_dir.rename(external); loose_dir.symlink_to(external, target_is_directory=True)
        self.call(code=2)
        loose_dir.unlink(); external.rename(loose_dir)
        obj = loose_dir / self.head[2:]
        outside_file = self.t / "outside-object"
        obj.rename(outside_file); obj.symlink_to(outside_file)
        self.call(code=2)
        obj.unlink(); outside_file.rename(obj)
        self.call()

    def test_special_object_and_packed_objects(self):
        self.record()
        fifo = self.repo / ".git" / "objects" / "synthetic-unexpected-fifo"
        os.mkfifo(fifo)
        try:
            self.call(code=2)
        finally:
            fifo.unlink()
        self.git("gc", "--prune=now", "--quiet")
        self.assertEqual(self.call()["head"], self.head)

    def test_loop_paths_and_evidence_special_file_fail_closed(self):
        self.record()
        secret = self.t / "QA_FAKE_PRIVATE_LOOP.json"
        secret.symlink_to(secret)
        p = self.runcli("--evidence", str(secret))
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, "")
        self.assertNotIn(secret.name, p.stderr)
        loop_repo = self.t / "QA_FAKE_PRIVATE_REPO"
        loop_repo.symlink_to(loop_repo)
        p = self.runcli("--repo", str(loop_repo), "--evidence", str(self.e))
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, "")
        self.assertNotIn(loop_repo.name, p.stderr)
        fifo = self.t / "QA_FAKE_PRIVATE_FIFO.json"
        os.mkfifo(fifo)
        p = self.runcli("--evidence", str(fifo))
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, "")
        self.assertNotIn(fifo.name, p.stderr)

    def test_path_to_evidence_via_directory_link_refused(self):
        self.record()
        link = self.t / "linked-parent"
        link.symlink_to(self.t, target_is_directory=True)
        p = self.runcli("--evidence", str(link / self.e.name))
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, "")

    def test_wrong_arguments_never_echo_private_values(self):
        self.record()
        for args in (("--unknown=QA_FAKE_PRIVATE_ARG",), ("--evidenc=QA_FAKE_PRIVATE_ARG",),
                     ("QA_FAKE_PRIVATE_ARG",)):
            p = self.runcli(*args)
            self.assertEqual(p.returncode, 2)
            self.assertEqual(p.stdout, "")
            self.assertEqual(p.stderr, "Input error: invalid command arguments; use --help for accepted flags.\n")
            self.assertNotIn("QA_FAKE_PRIVATE_ARG", p.stderr)

    def test_forged_local_digest_and_claim_never_prove_execution(self):
        marker = self.t / "should-not-exist"
        self.record(argv=["touch", str(marker)])
        digest = hashlib.sha256(self.e.read_bytes()).hexdigest()
        r = self.call("--expect-argv", json.dumps(["touch", str(marker)]))
        self.assertEqual(r["assessment"], "consistent-record-only")
        self.assertEqual(r["evidence"]["evidence_sha256"], digest)
        self.assertFalse(marker.exists())
        self.assertFalse(r["test_success_proven"])
        self.assertFalse(r["evidence"]["directly_observed_execution"])
        obj = self.ci(step="success")
        obj.update(evidence_sha256="0"*64, test_success_proven=True, directly_observed_execution=True)
        self.e.write_text(json.dumps(obj))
        r = self.call("--job", "unit", "--step", "test", code=1)
        self.assertFalse(r["test_success_proven"])
        self.assertFalse(r["evidence"]["directly_observed_execution"])
        self.assertEqual(r["evidence"]["evidence_sha256"], hashlib.sha256(self.e.read_bytes()).hexdigest())

    def test_ci_null_steps_and_conflicting_state_metadata(self):
        obj = self.ci(step="success")
        obj["status"] = "queued"; obj["conclusion"] = "success"
        obj["jobs"][0]["status"] = "in_progress"; obj["jobs"][0]["conclusion"] = "failure"
        obj["jobs"][0]["steps"] = None
        self.e.write_text(json.dumps(obj))
        ev = self.call("--job", "unit", "--step", "test", code=1)["evidence"]
        self.assertEqual([ev[k] for k in ("workflow", "job", "step")], ["unknown"]*3)
        self.assertEqual(ev["state_conflicts"], ["workflow", "job"])
        obj["jobs"][0].update(status="completed",conclusion="cancelled")
        self.e.write_text(json.dumps(obj))
        ev = self.call("--job", "unit", "--step", "test", code=1)["evidence"]
        self.assertEqual((ev["job"],ev["step"]),("cancelled","unknown"))
        self.assertEqual(ev["state_conflicts"],["workflow"])

    def test_ci_malformed_types_refuse_not_misrepresent(self):
        obj = self.ci()
        obj["jobs"] = ["synthetic-invalid"]
        self.e.write_text(json.dumps(obj)); self.call(code=2)
        obj = self.ci()
        obj["jobs"][0]["status"] = ["completed"]
        self.e.write_text(json.dumps(obj)); self.call("--job","unit",code=2)

    def test_merge_checkout_record_and_associated_head_are_distinct(self):
        # The selected branch head and actual synthetic merge have different trees.
        self.git("checkout", "--detach", self.base)
        (self.repo/"base-only.md").write_text("base branch edit")
        self.git("add", "base-only.md"); self.git("commit", "-qm", "other branch")
        self.git("merge", "--no-ff", "-m", "virtual merge", self.head)
        merge = self.git("rev-parse","HEAD")
        merge_tree = self.git("rev-parse","HEAD^{tree}")
        self.assertNotEqual(merge, self.head); self.assertNotEqual(merge_tree, self.tree)
        self.record(commit=merge, tree=merge_tree)
        self.assertEqual(self.call(code=1)["evidence"]["snapshot"],"mismatch")
        self.e.write_text(json.dumps(self.ci(step="success")))
        ev = self.call("--job","unit","--step","test",code=1)["evidence"]
        self.assertEqual((ev["run_head"],ev["step"],ev["tested_checkout"]),("match","success","unknown"))

    def test_git_output_and_entry_limits_enforced(self):
        spec = importlib.util.spec_from_file_location("check_under_test", SCRIPT)
        check = importlib.util.module_from_spec(spec); spec.loader.exec_module(check)
        check.MAX_GIT_OUTPUT = 64
        with self.assertRaisesRegex(check.InputError, "Git output exceeds"):
            check.compare(str(self.repo), self.base, self.head)
        check.MAX_OBJECT_ENTRIES = 1
        with self.assertRaisesRegex(check.InputError, "entry count exceeds"):
            check.checked_object_store(str(self.repo))

    def test_git_process_deadline_reaps_producer(self):
        spec = importlib.util.spec_from_file_location("check_under_test", SCRIPT)
        check = importlib.util.module_from_spec(spec); spec.loader.exec_module(check)
        check.GIT_TIMEOUT = 0.15
        t = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            check.bounded_git([sys.executable,"-I","-c","import time; time.sleep(5)"], self.env, self.t)
        self.assertLess(time.monotonic()-t, 3)

    def test_configured_external_program_never_executed(self):
        self.record()
        script = self.t/"canary.sh"
        marker = self.t/"canary-ran"
        script.write_text("#!/bin/sh\ntouch '" + str(marker) + "'\n")
        script.chmod(0o700)
        self.git("config", "diff.external", str(script))
        # Keep worktree status out of this test; it could independently invoke fsmonitor.
        self.git("config", "core.fsmonitor", str(script))
        self.call()
        self.assertFalse(marker.exists())

    def test_same_commit(self):
        self.base=self.head; self.record(); self.assertEqual(self.call()["changes"],[])

if __name__ == "__main__":
    unittest.main()
