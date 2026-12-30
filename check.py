"""Run all toolkit CLIs and their local regression tests. Python >=3.10, Node >=18."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
N, M, K = [ROOT / x for x in ("notice-diff", "math-listening-review", "uv-handoff-check")]
PY = sys.executable
ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}


def run(cwd, argv, *, code=0, quiet=False):
    proc = subprocess.run([str(x) for x in argv], cwd=cwd, env=ENV,
                          capture_output=True, text=True, encoding="utf-8")
    if not quiet or proc.returncode != code:
        print(proc.stdout + proc.stderr, flush=True)
    if proc.returncode != code:
        raise RuntimeError(f"{argv[1]}: expected exit {code}, got {proc.returncode}")
    return proc.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", action="store_true", help="Playwright and Chromium required")
    options = parser.parse_args()
    if not __debug__:
        parser.error("run without python -O (tests use assertions)")

    data = json.loads(run(N, ["node", "scripts/compare.js", "example.json"], quiet=True))
    assert (data["kind"], data["realWrites"]) == ("reschedule", 0)
    assert data["changes"] == [{"field":"when", "before":"2026-12-30 19:00", "after":"2026-12-31 19:00"}]
    engine = (N / "scripts/engine.js").read_text(encoding="utf-8").strip()
    assert engine in (N / "通知对照台.html").read_text(encoding="utf-8"), "CLI and HTML engines differ"
    run(N, ["node", "tests/run.js"])
    run(N, ["node", "tests/challenge.js"])

    run(M, [PY, "-m", "unittest", "test_review.py"])
    with TemporaryDirectory() as name:
        base = Path(name)
        fixture, result = base / "fixture", base / "render"
        run(M, [PY, "fixture.py", fixture])
        run(M, [PY, "review.py", fixture/"fixture.srt", fixture/"fixture.wav", result,
                "--side", fixture/"side.json"])
        report = json.loads((result / "review.json").read_text(encoding="utf-8"))
        assert len(report["rows"]) == 8 and report["duration_ms"] == 8000
        assert (result/"review.html").is_file()
        if options.browser:
            run(M, [PY, "browser_smoke.py", result/"review.html", fixture/"fixture.wav"])

    run(K, [PY, "-m", "unittest", "discover", "-s", "tests"])
    good = json.loads(run(K, [PY, "uvhandoff.py", "examples/good", "--json", "--fail-on", "warning"], quiet=True))
    bad = json.loads(run(K, [PY, "uvhandoff.py", "examples/bad", "--json"], code=1, quiet=True))
    assert not good["findings"] and len(bad["findings"]) == 9
    if options.browser:
        run(N, [PY, "tests/browser.py"])
    print("PASS: all three entry points and regression suites" + (" + offline UI checks" if options.browser else ""))


if __name__ == "__main__":
    # Child output is decoded as UTF-8 above. Windows CI pipes may default
    # to a legacy code page; forwarding Mandarin text must be lossless.
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    main()
