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

    def test_unknown_plugin_is_never_distributed(self):
        with TemporaryDirectory() as tmp:
            parent = Path(tmp).resolve()
            plugin = parent / build.PLUGIN
            plugin.write_bytes(b"unverified")
            output = parent / "out"
            with self.assertRaises(build.BundleError):
                build.build(output, plugin)
            self.assertFalse(output.exists())
