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
    def test_utf8_output_and_private_failures(self):
        with TemporaryDirectory() as work:
            parent = Path(work).resolve() / "private-marker 课堂 (2)"
            parent.mkdir()
            blocked = parent / "not-a-folder"
            blocked.write_bytes(b"keep")
            for name, *args in (("classroom",), ("classroom", "--students"), ("classroom", "--remix"),
                                ("connect",), ("mcp",), ("examples",)):
                with self.subTest(tool=name, args=args):
                    output = parent / (args[0] if args else name)
                    cmd = [sys.executable, "-IBS", "-c", REDIRECTED,
                           ROOT / f"tools/build_{name}.py", *args]
                    first = subprocess.run([*cmd, output], capture_output=True, input=b"", timeout=20)
                    self.assertEqual(first.returncode, 0, first.stderr)
                    archives = list(output.glob("*.zip"))
                    self.assertEqual(len(archives), 2 if name == "examples" else 1)
                    if name != "examples":
                        self.assertEqual(Path(first.stdout.decode("utf-8").strip()), archives[0])
                    for archive in archives:
                        with ZipFile(archive) as bundle:
                            self.assertIsNone(bundle.testzip())
                    original = {p: p.read_bytes() for p in archives}
                    for target in (output, blocked):
                        with self.subTest(target=target.name):
                            failed = subprocess.run([*cmd, target], capture_output=True, input=b"", timeout=20)
                            self.assertEqual(failed.returncode, 2)
                            self.assertEqual(failed.stdout, b"")
                            message = failed.stderr.decode("utf-8")
                            self.assertNotIn("private-marker", message)
                            self.assertNotIn("Traceback", message)
                            if target == output:
                                self.assertIn("already exists", message)
                    self.assertEqual({p: p.read_bytes() for p in output.iterdir()}, original)
                    self.assertEqual(blocked.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
