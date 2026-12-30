# SPDX-License-Identifier: Apache-2.0
"""Run with python -B -m unittest discover -s teaching from the repository root."""

import gzip
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile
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
                (["dist", "--pack-plugin", "--plugin", "file.tgz"], "not allowed"),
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

    def test_handouts_and_exact_packages_do_not_call_npm(self):
        with TemporaryDirectory() as tmp, patch.object(build.shutil, "which", return_value=None):
            parent = Path(tmp).resolve()
            plugin = parent / build.PLUGIN
            plugin.write_bytes(b"checked")
            with patch.object(build, "PLUGIN_SHA256", sha256(b"checked").hexdigest()):
                self.assertEqual(build._checked_plugin(plugin), b"checked")
            self.assertEqual(len(build.build(parent / "handouts")), 2)
            with self.assertRaisesRegex(build.BundleError, "requires npm"):
                build.build(parent / "unavailable", pack_plugin=True)
            self.assertFalse((parent / "unavailable").exists())

    def test_only_restricted_read_modes_can_be_repaired(self):
        def packed(mode, content=b"original", name="package/index.js"):
            stream = BytesIO()
            with tarfile.open(fileobj=stream, mode="w") as tar:
                entry = tarfile.TarInfo(name)
                entry.mode, entry.size = mode, len(content)
                tar.addfile(entry, BytesIO(content))
            return gzip.compress(stream.getvalue(), mtime=0)

        checked = packed(0o644)
        restricted = packed(0o600)
        for mode in (0o600, 0o640, 0o604):
            self.assertTrue(build._only_read_modes_differ(packed(mode), checked))
        for other in (
            checked, packed(0o755), packed(0o600, b"modified"),
            packed(0o600, name="package/other.js"), restricted[:-8],
            restricted + b"extra", restricted + restricted,
            gzip.compress(b"x" * 10240), gzip.compress(b"x" * 10241),
        ):
            self.assertFalse(build._only_read_modes_differ(other, checked))

    @unittest.skipUnless(shutil.which("npm"), "needs npm to verify the real classroom pin")
    def test_real_offline_pack_uses_private_copies_and_keeps_the_pin(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            output = root / "课堂 workspace"
            subprocess.run(
                [sys.executable, "-IB", str(Path(build.__file__).resolve()), str(output),
                 "--pack-plugin", "--unpack"],
                cwd=root, check=True, stdout=subprocess.PIPE, timeout=90,
            )
            checked = (output / "Offline" / build.PLUGIN).read_bytes()
            self.assertEqual(sha256(checked).hexdigest(), build.PLUGIN_SHA256)
            with ZipFile(output / build.WORKSPACE_ZIP) as archive:
                self.assertEqual(archive.read("Offline/" + build.PLUGIN), checked)

            # Stage only files named by the verified package, never a developer's whole checkout.
            source = root / "private source"
            with tarfile.open(fileobj=BytesIO(checked), mode="r:gz") as archive:
                for member in archive:
                    relative = member.name.removeprefix("package/")
                    path = source / relative
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes((build.ROOT / relative).read_bytes())
                    path.chmod(0o600)
            subprocess.run(
                [shutil.which("npm"), "pack", "--offline", "--ignore-scripts", "--silent",
                 "--pack-destination", str(root)], cwd=source, check=True,
                stdout=subprocess.PIPE, timeout=60,
            )
            supplied = root / build.PLUGIN
            original = supplied.read_bytes()
            with patch.object(build, "ROOT", source):
                self.assertEqual(build._checked_plugin(supplied), checked)
                self.assertEqual(supplied.read_bytes(), original)
                if os.name == "posix":
                    self.assertTrue(all(p.stat().st_mode & 0o777 == 0o600
                                        for p in source.rglob("*") if p.is_file()))
                changed = source / "index.js"
                changed.write_bytes(changed.read_bytes() + b"\n")
                with self.assertRaisesRegex(build.BundleError, "differs from the checked package"):
                    build.build(root / "altered", pack_plugin=True)
                self.assertFalse((root / "altered").exists())
