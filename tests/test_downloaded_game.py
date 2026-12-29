# SPDX-License-Identifier: Apache-2.0
"""Offline downloads and the local live bridge. No sockets or LSL needed."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import play_live
import projects
import server


class DownloadedGameTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "创客 课堂"
        self.root.mkdir()
        self.file = self.root / "我的作品 (2).html"
        self.config = {"title": "星港</script>&🚗", "threshold": 0.07, "goal": 4, "palette": "sunset"}

    def download(self, template="lighthouse"):
        # test_lab also compares these bytes with the editor's JS export.
        return projects._render("mynur-" + template, template, self.config)

    def reject(self, path, code="invalid_project"):
        with self.assertRaises(projects.ToolError) as exc:
            projects.validated_page(path)
        self.assertEqual(exc.exception.code, code)

    def test_renamed_downloads_preserve_identity_and_rebuild_from_installed_code(self):
        for template in ("lighthouse", "racer"):
            expected = self.download(template)
            identity = ("mynur-" + template, template, self.config)
            for suffix, newline in ((".html", b"\n"), (".HTML", b"\r\n")):
                with self.subTest(template=template, suffix=suffix):
                    path = self.file.with_suffix(suffix)
                    original = expected.replace(b"\n", newline)
                    path.write_bytes(original)
                    self.assertEqual(projects.load_game(path), identity)
                    with patch.object(projects, "_render", wraps=projects._render) as render:
                        self.assertEqual(projects.validated_page(path), expected)
                        render.assert_called_once_with(*identity)
                    self.assertEqual(path.read_bytes(), original)

    def test_live_bridge_accepts_the_download_without_exposing_or_starting_the_source(self):
        html = self.download("racer")
        self.file.write_bytes(html)
        producer = Mock()

        def without_socket(instance, *args):
            instance.server_port = 12345

        with patch.object(play_live.ThreadingHTTPServer, "__init__", without_socket):
            game = play_live.GameServer(self.file, "synthetic-id", "CH1", producer=producer)
        bridge = (ROOT / "live.js").read_bytes().replace(b"\r\n", b"\n")
        expected = html.replace(b"</head>", b"<script>" + bridge + b"</script></head>", 1)
        self.assertEqual(game.page, expected)
        producer.assert_not_called()

    def test_reject_modified_wrapper_identity_config_and_frames(self):
        html = self.download()
        for before, after in (
            (b"</head>", b"<script>unexpected()</script></head>"),
            (b'"mynur-lighthouse"', b'"../outside"'),
            (b'"mynur-lighthouse"', b'"con"'),
            (b'"project_id":', b'"project_id":"extra","project_id":'),
            (b'"template_id":"lighthouse"', b'"template_id":"racer"'),
            (b'"goal":4', b'"goal":0'),
            (b'"threshold":0.07', b'"threshold":true'),
            (b'"tick":1,', b'"tick":2,'),
            (b'"palette":', b'"unknown":1,"palette":'),
        ):
            with self.subTest(change=after):
                self.assertIn(before, html)
                self.file.write_bytes(html.replace(before, after, 1))
                self.reject(self.file)
        self.file.write_bytes(html)
        with patch.object(projects, "_TEMPLATES", self.root / "missing"):
            self.reject(self.file, "template_unavailable")

    def test_only_standalone_bounded_html_files(self):
        self.file.write_bytes(self.download())
        other = self.file.with_suffix(".txt")
        other.write_bytes(self.file.read_bytes())
        self.reject(other, "invalid_id")
        self.file.write_bytes(b"x" * (projects._MAX_TEMPLATE + projects._MAX_DATA + 1))
        self.reject(self.file, "unsafe_file")
        self.file.write_bytes(self.download())
        os.link(self.file, self.root / "alias.html")
        self.reject(self.file, "unsafe_file")

    def test_directory_still_checks_its_name_and_mcp_never_accepts_local_paths(self):
        args = {"project_id": "sail", "template_id": "racer", "config": self.config}
        created = projects.run_tool(self.root, "create_project", args)
        directory = self.root / "sail"
        entry = self.root / created["entry"]
        self.assertEqual(projects.load_game(directory), ("sail", "racer", self.config))
        self.assertEqual(projects.validated_page(directory), entry.read_bytes())
        self.file.write_bytes(self.download())
        for name in ("create_project", "validate_project", "simulate_project"):
            for request, code in (({"project_id": str(self.file)}, "invalid_id"),
                                  ({"project_id": "sail", "path": str(self.file)}, "invalid_arguments")):
                with self.subTest(tool=name, code=code):
                    result = server.call_tool(self.root, name, request)
                    self.assertTrue(result["isError"])
                    self.assertEqual(result["structuredContent"]["error"]["code"], code)
        entry.write_bytes(self.file.read_bytes())
        self.reject(directory)


if __name__ == "__main__":
    unittest.main()
