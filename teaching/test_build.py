# SPDX-License-Identifier: Apache-2.0
"""Run with python -B -m unittest discover -s teaching from the repository root."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from teaching import build


class TestTeachingKit(unittest.TestCase):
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

    def test_distribution_and_retry(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp).resolve() / "课堂 handouts"
            students, teachers = build.build(output)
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
                section = output / folder
                actual = {f.relative_to(section).as_posix(): f.read_bytes()
                          for f in section.rglob("*") if f.is_file()}
                with ZipFile(path) as archive:
                    self.assertEqual(actual, {n: archive.read(n) for n in archive.namelist()})
            note = output / "Student" / "notes.txt"
            note.write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                build.build(output, unpack=True)
            self.assertEqual(note.read_bytes(), b"keep")

    def test_unknown_plugin_is_never_distributed(self):
        with TemporaryDirectory() as tmp:
            parent = Path(tmp).resolve()
            plugin = parent / build.PLUGIN
            plugin.write_bytes(b"unverified")
            output = parent / "out"
            with self.assertRaises(build.BundleError):
                build.build(output, plugin)
            self.assertFalse(output.exists())
