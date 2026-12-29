# SPDX-License-Identifier: Apache-2.0
"""Exercise archive and standalone output paths with redirected Windows-style streams on any OS."""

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
    def test_output_directory_requires_explicit_dot_for_cwd(self):
        for tool, filename in (("build_lab", "Lab.html"), ("replay_frames", "replay.json")):
            with self.subTest(tool=tool), TemporaryDirectory() as work:
                cmd = [sys.executable, "-IBS", ROOT / f"tools/{tool}.py"]
                for args in (["--output-dir="], ["--output-dir", ""], ["--output-dir", " \t　"]):
                    failed = subprocess.run([*cmd, *args], cwd=work, capture_output=True, timeout=20)
                    self.assertEqual(failed.returncode, 2)
                    self.assertEqual(failed.stdout, b"")
                    self.assertIn(b"--output-dir", failed.stderr)
                    self.assertEqual(list(Path(work).iterdir()), [])
                result = subprocess.check_output([*cmd, "--output-dir", "."], cwd=work, timeout=20)
                target = Path(work).resolve() / filename
                self.assertEqual(Path(result.decode("utf-8").strip()), target)
                self.assertTrue(target.is_file())

    def test_single_file_output_matches_stdout(self):
        cases = (("build_lab", "Lab.html"), ("replay_frames", "replay.json"),
                 ("replay_frames", "replay.json", "--portable"),
                 ("replay_frames", "Replay.html", "--html"),
                 ("replay_frames", "Replay.html", "--html", "--portable"))
        with TemporaryDirectory() as work:
            parent = Path(work).resolve() / "private-marker 课堂 (2)"
            for tool, filename, *args in cases:
                with self.subTest(tool=tool, args=args):
                    folder = parent / ("portable" if "--portable" in args else "普通")
                    target = folder / filename
                    cmd = [sys.executable, "-IBS", "-c", REDIRECTED, ROOT / f"tools/{tool}.py", *args]
                    raw = subprocess.check_output(cmd, input=b"", timeout=20)
                    self.assertTrue(raw.decode("utf-8").strip())
                    save = [*cmd, "--output-dir", folder]
                    path = subprocess.check_output(save, input=b"", timeout=20)
                    self.assertEqual(Path(path.decode("utf-8").strip()), target)
                    self.assertEqual(target.read_bytes(), raw)

                    # A deterministic rebuild could overwrite an identical file unnoticed.
                    target.write_bytes(b"keep")
                    failed = subprocess.run(save, capture_output=True, input=b"", timeout=20)
                    self.assertEqual(failed.returncode, 2)
                    self.assertEqual(failed.stdout, b"")
                    message = failed.stderr.decode("utf-8")
                    self.assertIn("already exists", message)
                    self.assertNotIn("private-marker", message)
                    self.assertNotIn("Traceback", message)
                    self.assertEqual(target.read_bytes(), b"keep")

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
