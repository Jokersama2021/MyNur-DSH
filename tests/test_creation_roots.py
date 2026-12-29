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

    def launch(self, script, *args, output="", python_args=()):
        env = {"HOME": str(self.home), "USERPROFILE": str(self.home),
               "MYNUR_HARNESS_OUTPUT": output}
        if os.name == "nt":
            env["SystemRoot"] = os.environ["SystemRoot"]
        return subprocess.run([sys.executable, "-IBS", *python_args, ROOT / script, Path(script).stem, *args],
                              cwd=self.cwd, env=env, capture_output=True, input=b"", timeout=20)

    def test_missing_or_old_projects_module_reports_recovery_before_creation(self):
        for script, _ in CREATORS:
            (self.cwd / script).write_bytes((ROOT / script).read_bytes())
        for old in (False, True):
            if old:
                (self.cwd / "signals.py").write_bytes((ROOT / "signals.py").read_bytes())
                source = (ROOT / "projects.py").read_bytes()
                (self.cwd / "projects.py").write_bytes(source + b"\ndel creation_root\n")
            before = set(self.base.rglob("*"))
            for script, _ in CREATORS:
                with self.subTest(script=script, old=old):
                    result = self.launch(self.cwd / script, python_args=("-X", "utf8=0"))
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(result.stdout, b"")
                    message = result.stderr.decode("utf-8")
                    for hint in ("整包", "新目录"):
                        self.assertIn(hint, message)
                    for private in ("Traceback", "private-", str(self.base)):
                        self.assertNotIn(private, message)
                    self.assertEqual(set(self.base.rglob("*")), before)

    def check_rejection(self, result):
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        message = result.stderr.decode("utf-8")
        self.assertTrue(message.strip())
        for private in ("Traceback", "private-", str(self.base)):
            self.assertNotIn(private, message)
        self.assertEqual(set(self.base.rglob("*")), {self.home, self.cwd})
        return message

    def rejected(self, *args, output=""):
        for script, _ in CREATORS:
            with self.subTest(script=script, args=args, output=output):
                self.check_rejection(self.launch(script, *args, output=output))

    def test_argument_errors_hide_input_and_keep_project_guidance(self):
        self.rejected("--output-root", str(self.cwd), "private-tail")
        for script, _ in CREATORS:
            with self.subTest(script=script, error="choice"):
                option = "--template" if script == "create.py" else "--preset"
                self.check_rejection(self.launch(script, option, "private-choice"))
            with self.subTest(script=script, error="empty root"):
                message = self.check_rejection(self.launch(script, "--output-root="))
                self.assertIn("不能为空", message)

    def test_missing_standard_streams(self):
        def missing(stream):
            return ("-X", "utf8=0", "-c", f"import runpy, sys; sys.{stream} = None; "
                    "sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')")

        for script, _ in CREATORS:
            with self.subTest(script=script, missing="stdout"):
                self.check_rejection(self.launch(script, python_args=missing("stdout")))
            with self.subTest(script=script, missing="stderr"):
                result = self.launch(script, "--help", python_args=missing("stderr"))
                self.assertEqual(result.returncode, 0)
                self.assertIn(b"--output-root", result.stdout)
                self.assertEqual(set(self.base.rglob("*")), {self.home, self.cwd})

    def test_blank_argument_and_relative_environment(self):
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
