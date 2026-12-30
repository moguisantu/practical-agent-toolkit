#!/usr/bin/env python3
"""Check supplied quotations against explicitly named UTF-8 snapshots, offline."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import unicodedata

MIB = 1024 ** 2
MAX_SOURCE = 2 * MIB
MAX_TOTAL = 8 * MIB
MAX_WORK = 64 * MIB
MAX_HITS = 8
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
SPACES = re.compile(r"\s+")
# Descriptor-relative path walking is available on POSIX, not all platforms.
DIR_FD_NOFOLLOW = (os.open in os.supports_dir_fd
                   and hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY"))


class InputError(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise InputError(message)


def open_regular_path(path, flags):
    # Walk anchored directory descriptors without following links, where supported.
    # A preflight resolve/lstat alone does not prevent a swapped parent link.
    if not DIR_FD_NOFOLLOW:
        return os.open(path, flags)
    dflags = getattr(os, "O_PATH", os.O_RDONLY) | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(path.anchor, dflags)
    try:
        for component in path.parts[1:-1]:
            child = os.open(component, dflags, dir_fd=fd)
            os.close(fd)
            fd = child
        return os.open(path.name, flags, dir_fd=fd)
    finally:
        os.close(fd)


def same_snapshot(a, b):
    return (os.path.samestat(a, b) and a.st_size == b.st_size
            and a.st_mtime_ns == b.st_mtime_ns)


def read_file(path, cap):
    path = Path(path).absolute()
    # Explicit files only; reject symlink components and special files.
    expected = path.lstat()
    require(path.resolve(strict=True) == path and stat.S_ISREG(expected.st_mode),
            "expected an explicit regular file, without symlinks or traversal")
    require(expected.st_size <= cap, "input exceeds size limit")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(open_regular_path(path, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_size <= cap, "input is not regular or exceeds size limit")
        require(same_snapshot(expected, info), "input changed while opening; provide a stable snapshot")
        data = stream.read(cap + 1)
        require(same_snapshot(info, os.fstat(stream.fileno())),
                "input changed while reading; provide a stable snapshot")
    require(len(data) <= cap, "input exceeds size limit")
    return data


def no_duplicates(pairs):
    obj = {}
    for key, val in pairs:
        require(key not in obj, "duplicate key in JSON input")
        obj[key] = val
    return obj


def ident(s):
    return isinstance(s, str) and ID.fullmatch(s)


def manifest(data):
    m = json.loads(data.decode("utf-8-sig"), object_pairs_hook=no_duplicates)
    require(isinstance(m, dict) and set(m) == {"citations"}, "expected one citations array")
    rows = m["citations"]
    require(isinstance(rows, list) and 1 <= len(rows) <= 256, "expected 1 to 256 citation records")
    ids = set()
    for r in rows:
        require(isinstance(r, dict) and not (set(r) - {"id", "source", "claim", "quote", "page", "url"}),
                "unexpected citation field; paths are not allowed in the manifest")
        require(ident(r.get("id")) and r["id"] not in ids, "invalid or repeated citation id")
        ids.add(r["id"])
        require(ident(r.get("source")), "source must be a short identifier, not a path or URL")
        for k, limit in [("quote", 4096), ("claim", 8192), ("url", 2048)]:
            val = r.get(k)
            require(val is None or (isinstance(val, str) and len(val) <= limit),
                    "invalid type or length for citation text")
        require(r.get("page") is None or (type(r["page"]) is int and 1 <= r["page"] <= 100000),
                "page must be a positive physical page number")
    return rows


def canonical(s):
    return SPACES.sub(" ", unicodedata.normalize("NFC", s)).strip()


def snapshot(path):
    data = read_file(path, MAX_SOURCE)
    raw = data.decode("utf-8-sig")
    require("\x00" not in raw, "not a plain-text snapshot")
    pages = raw.split("\f")
    # Standard pdftotext appends a terminator after the final physical page.
    if len(pages) > 1 and not pages[-1]:
        pages.pop()
    require(len(pages) <= 2000, "too many physical pages")
    return {"raw": pages, "canon": [canonical(s) for s in pages],
            "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def find_hits(doc, needle, indices):
    hits = []
    for i in indices:
        text = doc["canon"][i]
        at = text.find(needle)
        while at != -1:
            if len(hits) == MAX_HITS:
                return hits, True
            hits.append({"page": i + 1, "offset_nfc_ws": at})
            at = text.find(needle, at + 1)  # Overlapping occurrences are real alternatives.
    return hits, False


def ascii_token_char(ch):
    return ch.isascii() and (ch.isalnum() or ch == "_")


def embedded_ascii_fragment(doc, needle, hits):
    for hit in hits:
        page = doc["canon"][hit["page"] - 1]
        start = hit["offset_nfc_ws"]
        end = start + len(needle)
        if ((start > 0 and ascii_token_char(page[start - 1]) and ascii_token_char(needle[0]))
                or (end < len(page) and ascii_token_char(page[end]) and ascii_token_char(needle[-1]))):
            return True
    return False


def check(row, doc):
    page, quote = row.get("page"), row.get("quote") or ""
    out = {"id": row["id"], "source": row["source"], "requested_page": page,
           "semantic_support": "not_assessed",
           "url_status": "supplied_not_checked" if row.get("url") else "not_supplied",
           "source_status": "snapshot_supplied" if doc is not None else "no_snapshot",
           "locations": [], "more_locations": False, "quote_warnings": []}
    needle = canonical(quote)
    if needle and sum(ch.isalnum() for ch in needle) < 8:
        out["quote_warnings"].append("short_quote")
    if doc is None:
        out["status"] = "missing_snapshot"
    elif not needle:
        out["status"] = "no_quote"
    elif "\f" in quote:
        out["status"] = "cross_page_quote"
    else:
        n = len(doc["raw"])
        scope = range(n) if page is None else ([page - 1] if page <= n else [])
        hits, more = find_hits(doc, needle, scope)
        if not hits and page is not None:
            hits, more = find_hits(doc, needle, (i for i in range(n) if i != page - 1))
            status = "wrong_page" if hits else "page_out_of_range" if page > n else "not_in_snapshot"
        elif not hits:
            status = "not_in_snapshot"
        elif len(hits) > 1:
            status = "ambiguous_quote"
        else:
            status = "quote_located"
            out["match_form"] = "literal" if quote in doc["raw"][hits[0]["page"] - 1] else "normalized"
        if hits and embedded_ascii_fragment(doc, needle, hits):
            out["quote_warnings"].append("ascii_token_fragment")
        out.update(status=status, locations=hits, more_locations=more)
    return out


def audit(rows, docs):
    budget = sum(docs[r["source"]]["size"] for r in rows if r["source"] in docs and r.get("quote"))
    require(budget <= MAX_WORK, "batch search limit exceeded; split the manifest into smaller batches")
    results = [check(r, docs.get(r["source"])) for r in rows]
    return {"schema": 1, "scope": "local_quote_location_only",
            "snapshots": {k: {"sha256": d["sha256"], "physical_pages": len(d["raw"])} for k, d in docs.items()},
            "counts": dict(Counter(r["status"] for r in results)), "results": results}


class SafeArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's default unknown-argument message can echo private paths.
        self.exit(2, "Input error: invalid command-line arguments; see --help.\n")


def main(argv=None):
    ap = SafeArgumentParser(description=__doc__)
    ap.add_argument("manifest", help="JSON citation list")
    ap.add_argument("--source", nargs=2, metavar=("ID", "FILE"), action="append", default=[],
                    help="allow exactly this user-approved text snapshot; may be repeated")
    args = ap.parse_args(argv)
    try:
        rows = manifest(read_file(args.manifest, MIB))
        docs, total = {}, 0
        require(len(args.source) <= 32, "at most 32 explicit source files")
        for key, path in args.source:
            require(ident(key) and key not in docs, "invalid or duplicate source identifier")
            docs[key] = snapshot(path)
            total += docs[key]["size"]
            require(total <= MAX_TOTAL, "combined source size limit exceeded")
        report = audit(rows, docs)
    except (OSError, UnicodeError, ValueError, RecursionError, RuntimeError) as exc:
        # Unexpected OS/decoder errors may contain local paths or source text.
        print("Input error: " + (str(exc) if isinstance(exc, InputError) else type(exc).__name__), file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0 if len(report["counts"]) == 1 and "quote_located" in report["counts"] else 1


if __name__ == "__main__":
    sys.exit(main())
