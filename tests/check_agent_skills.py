"""Validate this repository's skill metadata and run standalone-folder tests.

The metadata reader deliberately supports this repository's simple, single-line
YAML properties, not arbitrary YAML. Full Agent Skills validation should also
be performed with gh skill publish --dry-run before a release.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ("document-revision-diff", "reconcile-receipts", "redact-support-logs",
          "verify-source-citations", "validate-ai-json", "check-git-test-evidence")
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}


def require(predicate, message):
    if not predicate:
        raise ValueError(message)


def validate(folder):
    text = (folder / "SKILL.md").read_text(encoding="utf-8")
    match = re.match(r"\A---\n(.*?)\n---\n(.+)\Z", text, flags=re.S)
    require(match is not None, "missing frontmatter or body: " + folder.name)
    header, body = match.groups()
    data = {}
    for line in header.splitlines():
        key, sep, value = line.partition(":")
        value = value.strip()
        require(sep and key in {"name", "description", "license", "compatibility"}
                and key not in data and value, "bad/duplicate metadata key: " + key)
        if value.startswith('"'):
            value = json.loads(value)
        elif value.startswith("'"):
            require(value.endswith("'"), "bad quoted metadata")
            value = value[1:-1].replace("''", "'")
        require(isinstance(value, str) and value.strip(), "metadata must be nonempty strings")
        data[key] = value
    require(data.get("name") == folder.name and NAME.fullmatch(folder.name)
            and len(folder.name) <= 64, "skill name must match folder")
    require(0 < len(data.get("description", "")) <= 1024, "description length")
    require(len(data.get("compatibility", "")) <= 500, "compatibility length")
    license_text = (folder/"LICENSE").read_text(encoding="utf-8")
    standard = (ROOT/"LICENSE").read_text(encoding="utf-8").split("Permission is hereby granted,", 1)[1].strip()
    require(data.get("license") == "MIT" and license_text.startswith("MIT License")
            and "Copyright (c)" in license_text
            and "Permission is hereby granted," in license_text
            and license_text.split("Permission is hereby granted,", 1)[1].strip() == standard,
            "standalone MIT terms or copyright notice missing")
    require(body.strip() and "[TODO" not in body, "unfinished skill")
    for rel in re.findall(r"\[[^\]]+\]\(([^) ]+)\)", body):
        if rel.startswith(("https://", "http://", "#")):
            continue
        target = (folder / rel.split("#", 1)[0]).resolve()
        require(target.is_relative_to(folder.resolve()) and target.is_file(),
                "missing or external resource: " + rel)
    for f in folder.rglob("*"):
        require(not f.is_symlink(), "symlink not allowed: " + str(f))
    require(list((folder / "tests").glob("test_*.py")), "no tests found")
    return data


def main():
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    dirs = {p.name for p in (ROOT/"skills").iterdir() if p.is_dir()}
    require(dirs == set(SKILLS), "registered skill list out of sync")
    for name in SKILLS:
        folder = ROOT/"skills"/name
        validate(folder)
        with TemporaryDirectory() as path:
            # Copy only this folder, just as a normal project-level install.
            installed = Path(path)/".agents"/"skills"/name
            shutil.copytree(folder, installed, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            validate(installed)
            if name == "check-git-test-evidence" and os.name != "posix":
                print("SKIP execution: check-git-test-evidence is POSIX only; metadata and installed copy validated", flush=True)
                continue
            print("CHECK " + name, flush=True)
            result = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                                    cwd=installed, env=ENV, capture_output=True, timeout=180)
            output = (result.stdout + result.stderr).decode("utf-8")
            print(output, flush=True)
            require(result.returncode == 0 and "Ran 0 tests" not in output,
                    "skill regression failed: " + name)
    print("PASS: agent skill metadata, standalone copies and component regression suites")


if __name__ == "__main__":
    main()
