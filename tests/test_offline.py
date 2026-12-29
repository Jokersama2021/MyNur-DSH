# SPDX-License-Identifier: Apache-2.0
"""Check the handoff between the offline launcher, classroom and standalone releases."""
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from projects import ID_PATTERN, RESERVED_ID_PATTERN, run_tool
from tools import build_classroom, build_connect, build_examples, build_mcp, build_offline
from tools.build_lab import script_hash
from tools.offline_home import render_home

VERSION = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
ARCHIVE = f"MyNur-Offline-{VERSION}.zip"
HOME = "从这里开始.html"
SUMS = "SHA256SUMS.txt"


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.targets = []
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag == "a":
            self.targets.append(attrs.get("href", ""))


class OfflineTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.output = self.root / "private-marker 课堂 (2)"

    def test_release_contents(self):
        # Build independent references outside the destination, including both example ZIPs.
        ref = self.root / "reference"
        build_classroom.build(ref)
        build_classroom.build(ref, students=True)
        build_classroom.build_remix(ref)
        build_connect.build(ref)
        build_mcp.build(ref)
        build_examples.build(ref / "examples")
        editions = ("Classroom", "Students", "Remix", "Games", "SSVEP", "MCP", "Connect")
        expected = {f"MyNur-{name}-{VERSION}.zip" for name in editions}
        files = {p.name: p.read_bytes() for p in ref.rglob("*.zip")}
        self.assertEqual(set(files), expected)
        with ZipFile(ref / f"MyNur-Classroom-{VERSION}.zip") as classroom:
            for name in ("00-Start.html", "Replay.html", "Lab.html", "Teacher.txt", "LICENSE", "NOTICE"):
                files["Classroom/" + name] = classroom.read(name)

        self.output.mkdir()
        decoy = self.output / "unrelated.zip"
        decoy.write_bytes(b"keep")
        target = build_offline.build(self.output)
        self.assertEqual(target, self.output / ARCHIVE)
        self.assertEqual(set(self.output.iterdir()), {target, decoy})
        self.assertEqual(decoy.read_bytes(), b"keep")
        with ZipFile(target) as bundle:
            self.assertCountEqual(bundle.namelist(), [*files, HOME, SUMS])
            for name, data in files.items():
                self.assertEqual(bundle.read(name), data, name)
            files[HOME] = bundle.read(HOME)
            lines = bundle.read(SUMS).decode("utf-8").splitlines()
            self.assertEqual(lines, [f"{hashlib.sha256(files[k]).hexdigest()}  {k}" for k in sorted(files)])

        links = Links()
        page = files[HOME].decode("utf-8")
        self.assertIn("script-src " + script_hash(page), page)
        self.assertNotIn("script-src 'unsafe-inline'", page)
        self.assertNotIn("__VERSION__", page)
        links.feed(page)
        self.assertIn("Classroom/00-Start.html", links.targets)
        for href in links.targets:
            url = urlsplit(href)
            self.assertFalse(url.scheme or url.netloc, href)
            if href.startswith("#"):
                self.assertIn(unquote(url.fragment), links.ids, href)
            else:
                self.assertIn(unquote(url.path), [*files, SUMS], href)

    def test_home_rejects_missing_art_and_mismatched_lesson_samples(self):
        lesson = build_classroom.lesson().decode("utf-8")
        for broken in (lesson.replace('class="harbour"', 'class="missing"'),
                       lesson.replace('"score":0.834,', '"score":null,'),
                       lesson.replace('"score":0.834,', '"score":"0.834",')):
            self.assertNotEqual(broken, lesson)
            with self.assertRaises(build_mcp.BundleError):
                render_home(broken, VERSION)

    def test_tutorial_uses_a_distinct_project_and_previews_the_saved_goal(self):
        page = render_home(build_classroom.lesson().decode("utf-8"), VERSION)
        name = "harbor6"
        self.assertIn(f'create.py {name} --output-root ".\\我的 作品" --threshold 0.83 --goal 6', page)
        self.assertIn(f"我的 作品\\{name}\\index.html", page)
        self.assertIn(f"核对已有的 {name} 项目", page)
        self.assertIn('connect.py --inspect ".\\我的游戏.html" --show-settings', page)
        self.assertIn(json.dumps([ID_PATTERN, RESERVED_ID_PATTERN]), page)
        self.assertNotIn("__NAME_RULES__", page)
        root = self.root / "我的 作品"
        command = [sys.executable, "-IBS", ROOT / "create.py", name, "--output-root", root,
                   "--threshold", "0.83", "--goal", "6"]
        subprocess.run(command, cwd=self.root, timeout=10, capture_output=True, check=True)
        project = {"project_id": name}
        original = run_tool(root, "validate_project", project)
        self.assertEqual(original["template_id"], "lighthouse")
        self.assertIn(f'标题「{original["config"]["title"]}」', page)
        self.assertIn(f'配色极光（{original["config"]["palette"]}）', page)
        path = root / original["entry"]
        data = path.read_bytes()
        result = run_tool(root, "simulate_project", {
            **project, "scenario": "mixed", "preview": {"threshold": 0.84},
        })
        self.assertEqual(result["config"], original["config"])
        self.assertEqual((result["stars"], result["completed_at"]), (6, 26))
        self.assertEqual((result["preview"]["stars"], result["preview"]["completed_at"]), (5, None))
        self.assertEqual(subprocess.run(command, cwd=self.root, capture_output=True, timeout=10).returncode, 2)
        self.assertEqual(path.read_bytes(), data)

    def test_cli_utf8_and_existing_archive(self):
        redirected = ("import runpy,sys;sys.stdout.reconfigure(encoding='cp1252');"
                      "sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')")
        cmd = [sys.executable, "-IBS", "-c", redirected, ROOT / "tools/build_offline.py", self.output]
        target = self.output / ARCHIVE
        path = subprocess.check_output(cmd, cwd=self.root, timeout=30)
        self.assertEqual(Path(path.decode("utf-8").strip()), target)
        with ZipFile(target) as bundle:
            self.assertIsNone(bundle.testzip())
        target.write_bytes(b"keep")
        result = subprocess.run(cmd, cwd=self.root, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"already exists", result.stderr)
        self.assertNotIn(b"private-marker", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertEqual(target.read_bytes(), b"keep")
        self.assertEqual(list(self.output.iterdir()), [target])

    def test_short_final_write_leaves_no_release(self):
        self.output.mkdir()

        def short_write(*args, **kwargs):
            stream = NamedTemporaryFile(*args, **kwargs)
            if Path(stream.name).parent == self.output:
                write = stream.write
                stream.write = lambda data: write(data[:2])
            return stream

        with patch.object(build_mcp.tempfile, "NamedTemporaryFile", short_write):
            with self.assertRaises((OSError, build_mcp.BundleError)):
                build_offline.build(self.output)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_linked_output_parent(self):
        actual = self.root / "actual"
        actual.mkdir()
        if sys.platform == "win32":
            try:
                from _winapi import CreateJunction
            except ImportError:
                self.skipTest("Windows junction API unavailable")
            CreateJunction(str(actual), str(self.output))
            self.addCleanup(self.output.rmdir)
        else:
            self.output.symlink_to(actual, target_is_directory=True)
        self.assertTrue(self.output.samefile(actual))
        with self.assertRaises((OSError, build_mcp.BundleError)):
            build_offline.build(self.output / "nested")
        self.assertEqual(list(actual.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
