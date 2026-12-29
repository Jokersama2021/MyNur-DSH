# SPDX-License-Identifier: Apache-2.0
"""Run with python -B -m unittest discover -s teaching from the repository root."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from teaching import build, test_pages


class TestTeachingKit(test_pages.TeachingPageChecks, unittest.TestCase):
    def assert_kit_pages(self, path, prefix=""):
        # A working source tree does not guarantee a working standalone ZIP.
        with ZipFile(path) as archive:
            members = set(archive.namelist())
            for source in test_pages.PAGES:
                if not source.startswith(prefix):
                    continue
                name = source.removeprefix(prefix)
                with self.subTest(kit=path.name, page=name):
                    data = archive.read(name)
                    self.assertTrue(data == (test_pages.ROOT / source).read_bytes(), name)
                    for link in self.check_page(data):
                        self.assertIn((PurePosixPath(name).parent / link).as_posix(), members)

    def read_kit(self, data):
        with ZipFile(BytesIO(data)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(len(set(archive.namelist())), len(archive.namelist()))
            files = {name: archive.read(name) for name in archive.namelist()}
        manifest = files.pop("SHA256SUMS.txt").decode("utf-8")
        self.assertEqual(manifest.splitlines(), [
            f"{sha256(content).hexdigest()}  {name}" for name, content in sorted(files.items())
        ])
        return files

    def assert_unpacked(self, folder, path, *, exclude=()):
        actual = {f.relative_to(folder).as_posix(): f for f in folder.rglob("*")
                  if f.is_file() and f not in exclude}
        with ZipFile(path) as archive:
            self.assertCountEqual(actual, archive.namelist())
            for name, file in actual.items():
                with self.subTest(member=name):
                    self.assertEqual(file.read_bytes(), archive.read(name))

    def test_distribution_and_retry(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp).resolve() / "课堂 handouts"
            students, teachers = build.build(output)
            self.assert_kit_pages(students, "Student/")
            self.assert_kit_pages(teachers, "Teacher/")
            student_bytes = students.read_bytes()
            contents = self.read_kit(student_bytes)
            self.assertEqual(set(contents), {
                "00-Open.html", "00-Start.html", "Lab.html", "Replay.html", "NOTICE", "LICENSE",
                "Student-Worksheet.html", "Student-Worksheet.pdf", "预测记录单.pdf",
                "workshop83.html", "workshop84.html", "先读我 - Start here.txt",
            })
            staff = self.read_kit(teachers.read_bytes())
            self.assertEqual(staff[students.name], student_bytes)
            for name in ("Questions-zh.pdf", "Questions-en.pdf", "Guide.html", "Present.html"):
                self.assertIn(name.encode(), staff["Start-Teacher.html"])
                self.assertIn(name, staff)
            with self.assertRaises(FileExistsError):
                build.build(output)
            self.assertEqual(students.read_bytes(), student_bytes)

    def test_unpack_matches_each_kit_and_preserves_previous_work(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            packed = build.build(root / "archives")
            self.assertEqual(set((root / "archives").iterdir()), set(packed))
            output = root / "直接打开 (2)"
            expanded = build.build(output, unpack=True)
            self.assertEqual([p.read_bytes() for p in expanded], [p.read_bytes() for p in packed])
            self.assertEqual({p.name for p in output.iterdir()},
                             {build.STUDENT_ZIP, build.TEACHER_ZIP, "Student", "Teacher"})
            for folder, path in zip(("Student", "Teacher"), expanded):
                self.assert_unpacked(output / folder, path)
            note = output / "Student" / "notes.txt"
            note.write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                build.build(output, unpack=True)
            self.assertEqual(note.read_bytes(), b"keep")

    def test_unpack_matches_full_workspace_and_nested_classroom(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            plugin = root / build.PLUGIN
            fixture = b"\x00offline test plugin\xff"
            plugin.write_bytes(fixture)
            output = root / "完整工作台 (2)"
            # Pin only this fixture. Build the real offline kits without npm.
            with patch.object(build, "PLUGIN_SHA256", sha256(fixture).hexdigest()):
                packed = build.build(root / "archives", plugin)
                expanded = build.build(output, plugin, unpack=True)

            names = [build.STUDENT_ZIP, build.TEACHER_ZIP, build.WORKSPACE_ZIP]
            self.assertEqual(packed, [root / "archives" / name for name in names])
            self.assertCountEqual((root / "archives").iterdir(), packed)
            self.assertEqual(expanded, [output / name for name in names])
            for original, copy in zip(packed, expanded):
                self.assertEqual(original.read_bytes(), copy.read_bytes())
            self.assertEqual({p.name for p in output.iterdir()}, {
                *names, "00-Start.html", "SHA256SUMS.txt", "Student", "Teacher", "Offline",
            })
            student, teacher, workspace = expanded
            self.read_kit(workspace.read_bytes())
            self.assert_kit_pages(workspace)
            self.assert_unpacked(output, workspace, exclude=expanded)
            self.assert_unpacked(output / "Student", student)
            self.assert_unpacked(output / "Teacher", teacher)
            offline = output / "Offline"
            self.assertEqual((offline / build.PLUGIN).read_bytes(), fixture)
            self.assertTrue((offline / "本机接入.txt").is_file())
            for edition in build.build_offline.EDITIONS:
                self.assertTrue((offline / f"MyNur-{edition}-{build.VERSION}.zip").is_file())
            self.assert_unpacked(offline / "Classroom", offline / f"MyNur-Classroom-{build.VERSION}.zip")

    def test_cli_requests_a_fresh_folder_without_echoing_path_fragments(self):
        with TemporaryDirectory() as tmp:
            for args, hint in [
                (["   "], "does not exist"),
                (["dist", "private-folder-name"], "quote paths"),
                (["dist", "--plugin", "  "], "omit --plugin"),
                (["dist", "--unpa"], "Check the options"),
            ]:
                with self.subTest(args=args):
                    result = subprocess.run(
                        [sys.executable, "-IB", str(Path(build.__file__).resolve()), *args],
                        cwd=tmp, capture_output=True, encoding="utf-8", timeout=30,
                    )
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")
                    self.assertIn(hint, result.stderr)
                    self.assertNotIn("private-folder-name", result.stderr)
                    self.assertNotIn("use '.'", result.stderr)
                    self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_unknown_plugin_is_never_distributed(self):
        with TemporaryDirectory() as tmp:
            parent = Path(tmp).resolve()
            plugin = parent / build.PLUGIN
            plugin.write_bytes(b"unverified")
            output = parent / "out"
            for unpack in (False, True):
                with self.subTest(unpack=unpack):
                    with self.assertRaises(build.BundleError):
                        build.build(output, plugin, unpack=unpack)
                    self.assertFalse(output.exists())
