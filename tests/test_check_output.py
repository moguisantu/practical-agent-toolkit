"""End-to-end regression: a legacy output pipe must preserve the tools' UTF-8."""
import os
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
# Change only the parent stream, as on the Windows runner. Setting the legacy
# codec in the environment would also change the child tools, a different setup.
DRIVER = """import runpy, sys
sys.stdout.reconfigure(encoding='cp1252', errors='strict')
runpy.run_path('check.py', run_name='__main__')
"""


class LegacyOutputPipe(unittest.TestCase):
    def test_full_cli_preserves_chinese(self):
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        proc = subprocess.run([sys.executable, "-c", DRIVER], cwd=ROOT, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=300)
        sys.stdout.buffer.write(proc.stdout)
        self.assertEqual(proc.returncode, 0, "CLI failed under a legacy stdout pipe")
        text = proc.stdout.decode("utf-8")  # strict; replacement characters won't pass
        self.assertIn("优先试听", text)
        self.assertIn("PASS: all three entry points and regression suites", text)


if __name__ == "__main__":
    unittest.main()
