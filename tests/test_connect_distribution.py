# SPDX-License-Identifier: Apache-2.0
"""Build the standalone Connect archive and check it offline after extraction."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZIP_STORED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
PYTHON = [sys.executable, "-IBS", "-X", "utf8"]
WELCOME = "00-先读我.txt"
EXPECTED = {
    "LICENSE", "NOTICE", "README.md", "connect.py", "connect_ui.py",
    "projects.py", "signals.py", "mynur_signal.py", "play_live.py", "live.js",
    "requirements-live.txt", "templates/lighthouse.html", "templates/racer.html",
}


class ConnectDistributionTests(unittest.TestCase):
    lab_sources = ("examples/lab.html", "examples/lesson-return.js", "examples/range-touch.js")

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.source = self.base / "公开 源码"
        self.output = self.base / "构建 输出"
        self.members = {name: "docs/connect.md" if name == "README.md" else name for name in EXPECTED}
        for name in [*self.members.values(), "package.json", *self.lab_sources,
                     "tools/build_lab.py", "tools/build_mcp.py", "tools/build_connect.py"]:
            target = self.source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        self.version = json.loads((self.source / "package.json").read_bytes())["version"]
        for name in ("README.md", "server.py", WELCOME, "templates/draft.html", f"MyNur-Lab-{self.version}.html"):
            (self.source / name).write_bytes(b"not for distribution")

    def build(self, output=None, *, fail=False):
        output = output or self.output
        proc = subprocess.run(
            [*PYTHON, str(self.source / "tools/build_connect.py"), str(output)],
            cwd=self.base, capture_output=True, timeout=15,
        )
        if fail:
            self.assertNotEqual(proc.returncode, 0)
            self.assertNotIn(b"Traceback", proc.stderr)
        else:
            self.assertEqual(proc.returncode, 0, proc.stderr)
        return output / f"MyNur-Connect-{self.version}.zip"

    def test_exact_sources_generated_lab_and_reproducible_archive(self):
        original = self.build()
        lab = f"MyNur-Lab-{self.version}.html"
        expected_lab = subprocess.check_output(
            [*PYTHON, str(self.source / "tools/build_lab.py")], cwd=self.base, timeout=15,
        )
        with ZipFile(original) as bundle:
            self.assertEqual(bundle.namelist(), sorted(EXPECTED | {lab, WELCOME}))
            raw = bundle.read(WELCOME)
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            guide = raw.decode("utf-8-sig")
            self.assertNotIn("\n", guide.replace("\r\n", ""))
            self.assertEqual(guide.count(lab), 2)
            for hint in ("无需 Python", "下载作品", "index.html", "templates", "不能直接玩", "核对后即可关闭",
                         "No Python", "Download game", "cannot be played directly", "README.md"):
                self.assertIn(hint, guide)
            self.assertEqual(bundle.read(lab), expected_lab)
            for name, relative in self.members.items():
                self.assertEqual(bundle.read(name), (ROOT / relative).read_text(encoding="utf-8").encode(), name)
            for info in bundle.infolist():
                self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(info.create_system, 3)
                self.assertEqual(info.external_attr >> 16, 0o100644)
                self.assertEqual(info.compress_type, ZIP_STORED)
        for name in [*self.members.values(), *self.lab_sources]:
            path = self.source / name
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.assertEqual(self.build(self.base / "第二次").read_bytes(), original.read_bytes())

    def test_version_and_exclusive_output(self):
        manifest = self.source / "package.json"
        self.version = "1.2.3-rc.1"
        manifest.write_text(json.dumps({"version": self.version}), encoding="utf-8")
        path = self.build()
        with ZipFile(path) as bundle:
            self.assertIn("MyNur-Lab-1.2.3-rc.1.html", bundle.namelist())
            self.assertEqual(bundle.read(WELCOME).count(b"MyNur-Lab-1.2.3-rc.1.html"), 2)
        path.write_bytes(b"keep the existing artifact")
        self.build(fail=True)
        self.assertEqual(path.read_bytes(), b"keep the existing artifact")
        manifest.write_text('{"version":"../../invalid"}', encoding="utf-8")
        self.build(fail=True)
        self.assertEqual(list(self.output.iterdir()), [path])

    def test_reject_empty_or_broken_inline_programs(self):
        for script in ("lesson-return.js", "range-touch.js"):
            path = self.source / "examples" / script
            program = path.read_bytes()
            for bad in (b"   ", b"// </ScRiPt>"):
                with self.subTest(script=script, bad=bad):
                    path.write_bytes(bad)
                    self.assertFalse(self.build(fail=True).exists())
            path.write_bytes(program)

    def test_missing_input_leaves_no_partial_archive(self):
        for name in ("connect.py", "connect_ui.py", "docs/connect.md", "templates/racer.html",
                     *self.lab_sources):
            with self.subTest(name=name):
                path = self.source / name
                saved = path.rename(self.base / "saved")
                self.assertFalse(self.build(fail=True).exists())
                saved.rename(path)
        (self.source / "templates/racer.html").write_bytes(b"missing template data placeholder")
        self.assertFalse(self.build(fail=True).exists())

    @unittest.skipUnless(sys.platform == "win32", "Windows directory junctions")
    def test_reject_junction_input_and_output_parent(self):
        try:
            from _winapi import CreateJunction
        except ImportError:
            self.skipTest("Windows junction API unavailable")

        path = self.source / "examples"
        actual = path.rename(self.base / "input")
        try:
            original = {p: p.read_bytes() for p in actual.rglob("*") if p.is_file()}
            CreateJunction(str(actual), str(path))
            try:
                self.assertTrue(path.samefile(actual))
                self.assertFalse(self.build(fail=True).exists())
                self.assertEqual({p: p.read_bytes() for p in actual.rglob("*") if p.is_file()}, original)
            finally:
                path.rmdir()  # Remove the junction, never its contents.
        finally:
            actual.rename(path)

        target = self.base / "target"
        target.mkdir()
        CreateJunction(str(target), str(self.output))
        self.addCleanup(self.output.rmdir)
        self.assertTrue(self.output.samefile(target))
        self.build(self.output / "nested", fail=True)
        self.assertEqual(list(target.iterdir()), [])

    def test_reject_linked_lab_inputs_and_destination(self):
        for name in (*self.lab_sources, "examples", "tools/build_lab.py"):
            path = self.source / name
            actual = path.rename(self.base / "real")
            try:
                path.symlink_to(actual, target_is_directory=actual.is_dir())
            except (NotImplementedError, OSError) as exc:
                self.skipTest(f"Symlink creation unavailable: {exc}")
            self.assertFalse(self.build(fail=True).exists(), name)
            path.unlink()
            actual.rename(path)
        actual = self.base / "outside"
        actual.mkdir()
        self.output.symlink_to(actual, target_is_directory=True)
        self.build(self.output / "nested", fail=True)
        self.assertEqual(list(actual.iterdir()), [])

    def test_extracted_check_without_optional_dependencies(self):
        folder = self.base / "解压 运行"
        with ZipFile(self.build()) as bundle:
            self.assertEqual(bundle.namelist(), sorted(EXPECTED | {f"MyNur-Lab-{self.version}.html", WELCOME}))
            bundle.extractall(folder)
        shutil.rmtree(self.source)
        proc = subprocess.run([*PYTHON, "connect.py", "--check"], cwd=folder, capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)

        # Even on Python builds with Tk available, simulate an installation without it.
        no_tk = """
import runpy, sys
sys.modules["tkinter"] = sys.modules["pylsl"] = None
sys.argv = [sys.argv[1], "--check"]
imports = []
sys.addaudithook(lambda event, args: imports.append(args[0]) if event == "import" else None)
try:
    runpy.run_path(sys.argv[0], run_name="__main__")
finally:
    assert "connect_ui" not in imports, "The offline check imported the optional GUI"
"""
        proc = subprocess.run(
            [*PYTHON, "-c", no_tk, str(folder / "connect.py")],
            cwd=self.base, capture_output=True, timeout=15,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
