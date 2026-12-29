# SPDX-License-Identifier: Apache-2.0
"""Check that a failed build never publishes a partial archive."""

import errno
from io import BytesIO
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import build_examples, build_mcp


class BundleWriteTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.target = self.folder / "课堂 作品.zip"

    @unittest.skipUnless(sys.platform == "win32", "Windows filename rules")
    def test_invalid_output_components_fail_before_creating_parents(self):
        for index, name in enumerate(("end.", "end ", "bad?name", "AUX.zip", "COM¹", "星" * 256)):
            parent = self.folder / f"new-{index}"
            with self.subTest(name=name):
                with self.assertRaises(build_mcp.BundleError):
                    build_mcp._output_directory(parent / name)
                self.assertFalse(parent.exists())

    def test_partial_write_never_publishes(self):
        def faulty_file(*args, **kwargs):
            stream = NamedTemporaryFile(*args, **kwargs)
            write = stream.write

            def partial(data):
                self.assertFalse(self.target.exists())
                written = write(data[:2])
                if fail:
                    raise OSError("interrupted write")
                return written

            stream.write = partial
            return stream

        for fail in (True, False):
            with self.subTest(raises=fail), patch.object(build_mcp.tempfile, "NamedTemporaryFile", faulty_file):
                with self.assertRaises(OSError):
                    build_mcp._publish_file(self.target, memoryview(b"archive"))
                self.assertEqual(list(self.folder.iterdir()), [])

    def test_sync_failure_leaves_name_available_for_retry(self):
        with patch.object(build_mcp.os, "fsync", side_effect=OSError("sync failed")):
            with self.assertRaisesRegex(OSError, "sync failed"):
                build_mcp._publish_file(self.target, b"first")
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertEqual(build_mcp._publish_file(self.target, b"retry"), self.target)
        self.assertEqual(self.target.read_bytes(), b"retry")
        self.assertEqual(list(self.folder.iterdir()), [self.target])

    def test_cleanup_failure_does_not_hide_disk_full(self):
        full = OSError(errno.ENOSPC, "disk full")
        with patch.object(build_mcp.os, "fsync", side_effect=full), \
                patch.object(Path, "unlink", side_effect=PermissionError("locked")):
            with self.assertRaises(OSError) as raised:
                build_mcp._publish_file(self.target, b"test")
        self.assertIs(raised.exception, full)
        self.assertFalse(self.target.exists())

    def test_link_failure_never_falls_back_to_replacing_a_file(self):
        with patch.object(build_mcp, "os", wraps=os) as platform:
            platform.name = "posix"
            platform.link.side_effect = OSError(errno.EXDEV, "private")
            with self.assertRaisesRegex(build_mcp.BundleError, "hard links"):
                build_mcp._publish_file(self.target, b"test")
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_link_success_with_cleanup_failure_does_not_lose_archive(self):
        with patch.object(build_mcp, "os", wraps=os) as platform, \
                patch.object(Path, "unlink", side_effect=PermissionError("private")):
            platform.name = "posix"
            # Exercise the success path on Windows without requiring hard links.
            platform.link.side_effect = lambda src, dst: dst.write_bytes(src.read_bytes())
            with self.assertRaisesRegex(build_mcp.BundleError, "Output created"):
                build_mcp._publish_file(self.target, b"complete")
        self.assertEqual(self.target.read_bytes(), b"complete")

    def test_example_members_use_portable_relative_names(self):
        for name in ("LICENSE", "book/NOTICE", "book/config.json", "book.txt"):
            path = self.folder / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"test")
        with ZipFile(BytesIO(build_examples.archive(self.folder, "demo"))) as bundle:
            self.assertEqual(bundle.namelist(), [
                "README.txt", "book.txt", "book/config.json", "book/NOTICE", "LICENSE",
            ])

    def test_examples_refuse_even_an_empty_existing_directory(self):
        with self.assertRaises(FileExistsError):
            build_examples.build(self.folder)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_concurrently_created_parent_is_rechecked(self):
        parent = self.folder / "shared"
        output = parent / "examples"
        plain = build_mcp._plain
        checks = []

        def race(path, kind):
            if path == parent:
                checks.append(path.exists())
                if not checks[-1]:
                    parent.mkdir()  # Another builder won after our missing-directory lookup.
                    raise FileNotFoundError
                self.assertFalse(output.exists())
            return plain(path, kind)

        with patch.object(build_mcp, "_plain", race):
            self.assertEqual(build_mcp._output_directory(output, fresh=True), output)
        self.assertEqual(checks, [False, True])
        self.assertTrue(output.is_dir())

    def test_second_example_sync_failure_preserves_only_complete_first_zip(self):
        output = self.folder / "示例"
        full = OSError(errno.ENOSPC, "private-marker")
        with patch.object(build_mcp.os, "fsync", side_effect=[None, full]):
            with self.assertRaises(build_mcp.BundleError) as caught:
                build_examples.build(output)
        message = str(caught.exception)
        self.assertIn("请勿交付本批文件", message)
        self.assertIn("新目录", message)
        self.assertNotIn("private-marker", message)
        first = output / f"MyNur-Games-{build_mcp._version()}.zip"
        self.assertEqual(list(output.iterdir()), [first])
        with ZipFile(first) as bundle:
            self.assertIsNone(bundle.testzip())
            self.assertTrue({"harbor/index.html", "speed/index.html"} <= set(bundle.namelist()))

    def test_existing_or_concurrently_created_archive_survives(self):
        def claim_name(fd):
            # A second builder wins the name while the first is still syncing.
            with self.target.open("xb") as stream:
                stream.write(b"winner")

        with patch.object(build_mcp.os, "fsync", side_effect=claim_name) as sync:
            with self.assertRaises(FileExistsError):
                build_mcp._publish_file(self.target, b"late")
            sync.assert_called_once()
        self.assertEqual(self.target.read_bytes(), b"winner")
        self.assertEqual(list(self.folder.iterdir()), [self.target])
        with self.assertRaises(FileExistsError):
            build_mcp._publish_file(self.target, b"again")
        self.assertEqual(self.target.read_bytes(), b"winner")
        self.assertEqual(list(self.folder.iterdir()), [self.target])


if __name__ == "__main__":
    unittest.main()
