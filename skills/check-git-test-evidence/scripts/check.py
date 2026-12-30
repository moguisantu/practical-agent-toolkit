#!/usr/bin/env python3
"""Compare immutable local commits and a local test receipt or gh run view JSON. Offline."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import stat
import subprocess
import sys
import tempfile
import time

ID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
LIMIT = 2 * 1024 * 1024
MAX_GIT_OUTPUT = 8 * 1024 * 1024
MAX_OBJECT_ENTRIES = 1_000_000
MAX_OBJECT_DEPTH = 8
GIT_TIMEOUT = 30


class InputError(ValueError):
    pass


class QuietArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # Do not echo mistyped arguments, which may contain a path or credential.
        self.exit(2, "Input error: invalid command arguments; use --help for accepted flags.\n")


def require(ok, msg):
    if not ok:
        raise InputError(msg)


def parse(raw):
    def unique(pairs):
        out = {}
        for k, v in pairs:
            require(k not in out, "duplicate JSON key")
            out[k] = v
        return out
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(InputError("invalid JSON number")))


def resolved(path):
    try:
        return path.resolve(strict=True)
    except RuntimeError:
        # pathlib on older supported Python releases raises RuntimeError on loops.
        raise InputError("invalid local path or symlink cycle") from None


def read_evidence(path):
    p = Path(path).absolute()
    require(p.suffix.lower() == ".json", "use an explicit, non-symlink JSON file")
    before = p.lstat()
    require(stat.S_ISREG(before.st_mode) and resolved(p) == p,
            "evidence must be a regular, non-symlink local JSON file")
    require(before.st_size <= LIMIT, "evidence exceeds 2 MiB limit")
    with os.fdopen(os.open(p, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as f:
        opened = os.fstat(f.fileno())
        require(stat.S_ISREG(opened.st_mode) and os.path.samestat(before, opened),
                "evidence changed; use a stable regular JSON file")
        raw = f.read(LIMIT + 1)
    require(len(raw) <= LIMIT, "evidence exceeds 2 MiB limit")
    obj = parse(raw)
    require(isinstance(obj, dict), "expected one JSON object")
    return obj, hashlib.sha256(raw).hexdigest()


def classify(path, modes):
    parts = path.lower().split("/")
    f = parts[-1]
    if "160000" in modes:
        return "submodule"
    if "120000" in modes:
        return "symlink"
    if f.startswith((".env", ".npmrc")) or f.endswith((".pem", ".key", ".p12", ".pfx")):
        return "sensitive-name"
    if any(k in parts[:-1] for k in ("tests", "test", "spec", "__tests__")) or f.startswith("test_") or re.search(r"(\.spec\.|\.test\.|_test\.)", f):
        return "test"
    if ".github" in parts or f in ("jenkinsfile", ".gitlab-ci.yml"):
        return "automation"
    if f.endswith((".md", ".rst")) or "docs" in parts[:-1]:
        return "docs"
    if f.endswith((".py", ".js", ".ts", ".c", ".cpp", ".h", ".go", ".rs", ".java", ".swift", ".cs", ".kt", ".tsx", ".jsx", ".rb", ".sh")):
        return "source"
    return "other"


def checked_object_store(repo):
    root = resolved(Path(repo))
    require(root.is_dir(), "use a standalone local repository directory")
    gitdir = root / ".git"
    db = gitdir / "objects"
    require(stat.S_ISDIR(gitdir.lstat().st_mode) and stat.S_ISDIR(db.lstat().st_mode),
            "needs a standalone, non-symlink .git/objects directory")
    device = db.lstat().st_dev
    entries = 0

    def scan(directory, depth):
        nonlocal entries
        require(depth <= MAX_OBJECT_DEPTH, "object store directory nesting exceeds safety limit")
        with os.scandir(directory) as children:
            for child in children:
                entries += 1
                require(entries <= MAX_OBJECT_ENTRIES, "object store entry count exceeds safety limit")
                info = child.stat(follow_symlinks=False)
                require(info.st_dev == device, "object store crosses a filesystem boundary")
                if stat.S_ISDIR(info.st_mode):
                    scan(child.path, depth + 1)
                else:
                    require(stat.S_ISREG(info.st_mode),
                            "object store contains a symlink or special file; use a standalone clone")
    # Check nested hash directories, loose objects, pack files, and metadata
    # before Git can follow paths from the object directory.
    scan(db, 0)
    require(not os.path.lexists(db/"info"/"alternates") and not os.path.lexists(db/"info"/"http-alternates"),
            "alternate object stores are not supported")
    return db


def bounded_git(command, env, cwd):
    # Bound output while the process runs, not after filling a temporary file.
    # POSIX pipes and selectors are supported on Linux/macOS/WSL.
    deadline = time.monotonic() + GIT_TIMEOUT
    with subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        try:
            data = bytearray()
            with selectors.DefaultSelector() as reader:
                reader.register(process.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not reader.select(remaining):
                        raise subprocess.TimeoutExpired("Git comparison", GIT_TIMEOUT)
                    chunk = os.read(process.stdout.fileno(), min(65536, MAX_GIT_OUTPUT + 1 - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
                    require(len(data) <= MAX_GIT_OUTPUT, "Git output exceeds 8 MiB limit")
            process.wait(timeout=max(0, deadline - time.monotonic()))
            require(not process.returncode, "missing/unsupported local Git object or failed comparison")
            return bytes(data)
        finally:
            if process.poll() is None:
                process.kill()


def compare(repo, base, head):
    require(ID.fullmatch(base) and ID.fullmatch(head) and len(head) == len(base), "specify full lowercase commit IDs of the same length")
    db = checked_object_store(repo)
    git = shutil.which("git", path=os.defpath)
    require(git, "system Git executable not found")
    with tempfile.TemporaryDirectory() as t:
        gd = Path(t)
        (gd/"objects").mkdir()
        (gd/"refs").mkdir()
        (gd/"HEAD").write_text("ref: refs/heads/unused\n")
        if len(head) == 64:
            (gd/"config").write_text("[core]\nrepositoryformatversion = 1\nbare = true\n[extensions]\nobjectFormat = sha256\n")
        env = {"PATH": os.defpath, "HOME": t, "LC_ALL": "C", "GIT_DIR": t, "GIT_OBJECT_DIRECTORY": str(db),
               "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_ATTR_NOSYSTEM": "1",
               "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_REPLACE_OBJECTS": "1", "GIT_NO_LAZY_FETCH": "1",
               "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": ""}
        def run(*args):
            return bounded_git([git, "--no-pager", "-c", "protocol.allow=never", *args], env, t)
        for rev in (base, head):
            require(run("cat-file", "-t", rev).strip() == b"commit", "input is not a commit object")
        tree = run("rev-parse", "--verify", head+"^{tree}").strip().decode("ascii")
        raw = run("diff-tree", "-r", "--raw", "-z", "--no-commit-id", "--no-ext-diff", "--no-textconv", "--no-renames", base, head, "--")
    fields = raw.split(b"\0")
    require(fields.pop() == b"" and len(fields) % 2 == 0, "unexpected Git diff record")
    changes = []
    for hdr, name in zip(fields[::2], fields[1::2]):
        a, b, _, _, status = hdr[1:].decode("ascii").split()
        path = name.decode("utf-8", errors="surrogateescape")
        changes.append({"status": status, "category": classify(path, (a,b)), "path": path})
    return tree, changes


def argv(value):
    require(isinstance(value, list) and 1 <= len(value) <= 256 and
            all(isinstance(x, str) and "\0" not in x and len(x) <= 8192 for x in value) and value[0],
            "expected command as nonempty JSON argv array")
    return value


def assess_receipt(obj, head, tree, expected):
    required = {"format", "commit", "tree", "argv", "state", "exit_code"}
    require(set(obj) == required and obj["format"] == "test-receipt/v1", "invalid test-receipt/v1 fields")
    for k in ("commit", "tree"):
        require(isinstance(obj[k], str) and ID.fullmatch(obj[k]) and len(obj[k]) == len(head), "invalid receipt object ID")
    cmd, state, code = argv(obj["argv"]), obj["state"], obj["exit_code"]
    command = "not-requested" if expected is None else "match" if cmd == expected else "mismatch"
    pinned = obj["commit"] == head and obj["tree"] == tree
    if state == "completed":
        require(type(code) is int and 0 <= code <= 255, "completed command needs a POSIX exit code 0..255")
        outcome = "reported-exit-zero" if code == 0 else "reported-exit-nonzero"
    else:
        require(state in ("skipped", "not-run", "unknown") and code is None, "invalid state/exit code combination")
        outcome = "reported-" + state
    return {"source":"local-receipt-unverified", "snapshot":"match" if pinned else "mismatch",
            "command":command, "outcome":outcome, "exit_code":code,
            "directly_observed_execution":False, "test_count":"unknown"}, bool(
                pinned and command != "mismatch" and outcome == "reported-exit-zero")


def assess_ci(obj, head, job, step):
    require(all(k in obj for k in ("headSha", "status", "conclusion", "jobs")), "expected gh run view JSON export")
    require(isinstance(obj["headSha"], str) and ID.fullmatch(obj["headSha"]) and isinstance(obj["jobs"], list),
            "invalid GitHub Actions export")

    def valid_items(items):
        require(isinstance(items, list) and all(isinstance(x, dict) and
                (x.get("name") is None or isinstance(x["name"], str)) for x in items),
                "invalid job/step list")

    def select(items, name):
        valid_items(items)
        hits = [x for x in items if x.get("name") == name]
        return hits[0] if len(hits) == 1 else None

    def outcome(item):
        if not item:
            return "unknown", False
        st, c = item.get("status"), item.get("conclusion")
        require((st is None or isinstance(st, str)) and (c is None or isinstance(c, str)),
                "invalid status/conclusion fields")
        active = {"queued": "not-started", "waiting": "not-started", "pending": "not-started",
                  "requested": "not-started", "in_progress": "in-progress"}
        if st in active:
            # An incomplete export may mix attempts or stale metadata. Do
            # not turn an attached terminal conclusion into execution proof.
            return ("unknown", True) if c not in (None, "") else (active[st], False)
        if st != "completed":
            return "unknown", False
        allowed = ("success","failure","skipped","cancelled","neutral","timed_out",
                   "action_required","stale","startup_failure")
        return (c if c in allowed else "unknown"), False

    valid_items(obj["jobs"])
    j = select(obj["jobs"], job) if job else None
    steps = j.get("steps") if j else None
    # Missing/null steps are unavailable evidence (e.g. cancelled before start),
    # never infer that every requested step was skipped.
    s = select(steps, step) if steps is not None and step else None
    wf_result, wf_conflict = outcome(obj)
    j_result, j_conflict = outcome(j)
    s_result, s_conflict = outcome(s)
    conflicts = [name for name, conflict in (("workflow", wf_conflict), ("job", j_conflict),
                                            ("step", s_conflict)) if conflict]
    return {"source":"local-gh-export-unverified", "run_head":"match" if obj["headSha"] == head else "mismatch",
            "workflow":wf_result, "job":j_result, "step":s_result, "state_conflicts":conflicts,
            "tested_checkout":"unknown", "command":"unknown", "exit_code":"unknown",
            "directly_observed_execution":False}, False


def main():
    p = QuietArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("repo","base","head"):
        p.add_argument("--"+flag, required=True)
    p.add_argument("--evidence", help="one previously exported, explicit local JSON; never opened via URL")
    p.add_argument("--expect-argv", help='exact JSON argv, e.g. ["pytest","-q"]; never executed')
    p.add_argument("--job", help="exact gh run job name"); p.add_argument("--step", help="exact step name")
    a = p.parse_args()
    try:
        require(os.name == "posix", "requires POSIX (Linux/macOS); Windows: use WSL")
        expected = argv(parse(a.expect_argv)) if a.expect_argv is not None else None
        require(not a.step or a.job, "--step requires --job")
        require(a.evidence or not (a.job or a.step or expected), "selectors require evidence")
        tree, changes = compare(a.repo, a.base, a.head)
        ev = {"source":"none", "outcome":"unknown", "directly_observed_execution":False}
        consistent = False
        if a.evidence:
            obj, digest = read_evidence(a.evidence)
            if "format" in obj:
                require(not a.job and not a.step, "--job/--step require a gh export")
                ev, consistent = assess_receipt(obj, a.head, tree, expected)
            else:
                require(expected is None, "gh run metadata has no argv; use a test receipt to check a command")
                ev, consistent = assess_ci(obj, a.head, a.job, a.step)
            ev["evidence_sha256"] = digest
        print(json.dumps({"base":a.base,"head":a.head,"head_tree":tree,"working_tree":"not-inspected",
                          "counts":dict(sorted(Counter(x["category"] for x in changes).items())),
                          "changes":changes,"evidence":ev,"assessment":"consistent-record-only" if consistent else "review-needed",
                          "test_success_proven":False}, indent=2, ensure_ascii=True))
        return 0 if consistent else 1
    except (InputError, OSError, ValueError, RecursionError, subprocess.TimeoutExpired) as e:
        print("Input error: " + (str(e) if isinstance(e,InputError) else type(e).__name__), file=sys.stderr)
        return 2

if __name__ == "__main__":
    sys.exit(main())
