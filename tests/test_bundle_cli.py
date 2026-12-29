# SPDX-License-Identifier: Apache-2.0
"""Exercise archive paths with redirected Windows-style streams on any OS."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
# Isolated Python ignores PYTHONIOENCODING, so set the pipe encoding in the process.
REDIRECTED = """
import runpy, sys
for stream in (sys.stdin, sys.stdout, sys.stderr):
    stream.reconfigure(encoding="cp1252")
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


class BundleCliTest(unittest.TestCase):
    def test_prints_the_zip_path_as_utf8_and_refuses_to_overwrite(self):
        with TemporaryDirectory() as work:
            output = Path(work).resolve() / "课堂 练习 (2)"
            for name, args in (("classroom", []), ("classroom", ["--students"]),
                               ("connect", []), ("mcp", [])):
                with self.subTest(tool=name, args=args):
                    cmd = [sys.executable, "-IBS", "-c", REDIRECTED,
                           ROOT / f"tools/build_{name}.py", *args, output]
                    first = subprocess.run(cmd, capture_output=True, input=b"", timeout=20)
                    self.assertEqual(first.returncode, 0, first.stderr)
                    archive = Path(first.stdout.decode("utf-8").strip())
                    self.assertEqual(archive.parent, output)
                    with ZipFile(archive) as bundle:
                        self.assertIsNone(bundle.testzip())
                    original = archive.read_bytes()
                    again = subprocess.run(cmd, capture_output=True, input=b"", timeout=20)
                    self.assertEqual(again.returncode, 2)
                    self.assertIn(output.name, again.stderr.decode("utf-8"))
                    self.assertNotIn(b"Traceback", again.stderr)
                    self.assertEqual(archive.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
