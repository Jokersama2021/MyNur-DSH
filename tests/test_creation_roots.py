# SPDX-License-Identifier: Apache-2.0
"""Check both standalone creators in a synthetic home and working directory."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
CREATORS = (("create.py", "index.html"), ("create_ssvep.py", "main.py"))


class CreationRootTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.cwd = self.base / "private-cwd"
        self.home = self.base / "private-home"
        self.cwd.mkdir()
        self.home.mkdir()

    def launch(self, script, *args, output=""):
        env = {"HOME": str(self.home), "USERPROFILE": str(self.home),
               "MYNUR_HARNESS_OUTPUT": output}
        if os.name == "nt":
            env["SystemRoot"] = os.environ["SystemRoot"]
        return subprocess.run([sys.executable, "-IBS", ROOT / script, Path(script).stem, *args],
                              cwd=self.cwd, env=env, capture_output=True, input=b"", timeout=20)

    def rejected(self, *args, output=""):
        for script, _ in CREATORS:
            with self.subTest(script=script, args=args, output=output):
                result = self.launch(script, *args, output=output)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertNotIn(b"private-", result.stderr)
                self.assertNotIn(b"Traceback", result.stderr)
                self.assertEqual(set(self.base.rglob("*")), {self.home, self.cwd})

    def test_blank_argument_and_relative_environment(self):
        self.rejected("--output-root=")
        self.rejected("--output-root", "")
        self.rejected("--output-root", " \t\u3000")
        self.rejected(output="private-games")
        self.rejected(output="   ")

    @unittest.skipUnless(os.name == "nt", "Windows drive-relative and rooted paths")
    def test_incomplete_windows_roots(self):
        # Even an old creator resolving these against cwd stays inside this fixture.
        drive = self.cwd.drive
        if len(drive) != 2:
            self.skipTest("requires a local drive")
        rooted = str(self.cwd / "private-games")[len(drive):]
        for path in (drive + "private-games", rooted, rooted.replace("\\", "/")):
            self.rejected("--output-root", path)

    def test_relative_cli_overrides_environment_and_empty_env_uses_home(self):
        for script, entry in CREATORS:
            for args, output, root in (
                (("--output-root", "."), "private-invalid", self.cwd),
                (("--output-root", "games"), str(self.home), self.cwd / "games"),
                ((), "", self.home / "MyNur" / "Projects"),
                ((), str(self.base / "项目 (2)"), self.base / "项目 (2)"),
            ):
                with self.subTest(script=script, args=args):
                    result = self.launch(script, *args, output=output)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    expected = root / Path(script).stem / entry
                    self.assertEqual(Path(result.stdout.decode("utf-8").strip()), expected)
                    self.assertTrue(expected.is_file())


if __name__ == "__main__":
    unittest.main()
