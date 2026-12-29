# SPDX-License-Identifier: Apache-2.0
"""Test the offline class against the same synthetic input used by the games."""

from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from projects import load_game, run_tool
from signals import simulate, timeline
from tools.build_classroom import build, build_remix, lesson
from tools.build_lab import build_lab
from tools.replay_frames import render_replay


class ClassroomTests(unittest.TestCase):
    def test_remix_contains_original_projects_with_distinct_copy_outcomes(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve() / "改一局 (1)"
            archive = build_remix(folder)
            with self.assertRaises(FileExistsError):
                build_remix(folder)
            with ZipFile(archive) as z:
                self.assertEqual(set(z.namelist()), {"先读我.txt", "LICENSE", "NOTICE", "Lab.html",
                                                     "tide/index.html", "sprint/index.html"})
                self.assertEqual(z.read("Lab.html").decode("utf-8"), build_lab())
                guide = z.read("先读我.txt").decode("utf-8-sig")
                z.extractall(folder)
            for name, game, level, original, rounded in (
                ("tide", "lighthouse", 0.818, (5, 22), (5, 23)),
                ("sprint", "racer", 0.8400001, (4, None), (5, 26)),
            ):
                project, template, config = load_game(folder / name)
                self.assertIn(name, guide)
                self.assertIn(config["title"], guide)
                self.assertEqual((project, template, config["threshold"]), (name, game, level))
                source = run_tool(folder, "simulate_project", {"project_id": name})
                copy = simulate("mixed", round(level, 2), config["goal"])
                for actual, expected in ((source, original), (copy, rounded)):
                    self.assertEqual((actual["stars"], actual["completed_at"]), expected)

    def test_student_zip_has_the_same_activities_without_the_teacher_guide(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve() / "备课 (A)"
            full = build(folder)
            subprocess.run([sys.executable, "-IBS", ROOT / "tools/build_classroom.py",
                            "--students", folder], check=True, capture_output=True, timeout=30)
            student, = folder.glob("MyNur-Students-*.zip")
            other = build(folder / "另一班", students=True)
            self.assertEqual(student.read_bytes(), other.read_bytes())
            with ZipFile(full) as guide, ZipFile(student) as shared:
                self.assertEqual(set(shared.namelist()), set(guide.namelist()) - {"Teacher.txt"})
                for name in shared.namelist():
                    self.assertEqual(shared.read(name), guide.read(name))
            with self.assertRaises(FileExistsError):
                build(folder, students=True)

    def test_reproducible_portable_kit(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve() / "离线课堂"
            subprocess.run([sys.executable, "-IBS", ROOT / "tools/build_classroom.py", folder],
                           check=True, capture_output=True, timeout=30)
            archive, = folder.glob("MyNur-Classroom-*.zip")
            second = build(folder / "再试")
            self.assertEqual(archive.read_bytes(), second.read_bytes())
            with self.assertRaises(FileExistsError):
                build(folder)
            with ZipFile(archive) as z:
                self.assertEqual(sorted(z.namelist()),
                                 ["00-Start.html", "LICENSE", "Lab.html", "NOTICE", "Replay.html", "Teacher.txt"])
                self.assertEqual(z.read("Lab.html"), build_lab().encode("utf-8"))
                self.assertEqual(z.read("Replay.html"), render_replay(html=True, portable=True))
                self.assertEqual(z.read("00-Start.html"), lesson())
                for page in ("Lab.html", "Replay.html"):
                    html = z.read(page).decode("utf-8")
                    self.assertIn('id="return-lesson" hidden', html)
                    self.assertNotIn("__MYNUR_LESSON_RETURN__", html)
                    self.assertEqual(html.count("function bindLessonReturn("), 1)
                guide = z.read("Teacher.txt").decode("utf-8")
                self.assertIn("00-Start.html", guide)
                self.assertIn("重名时保留两份，不要覆盖原件。", guide)
                for name in ("00-Start.html", "Lab.html", "Replay.html"):
                    html = z.read(name).decode("utf-8")
                    self.assertIn("default-src 'none'", html)
                    self.assertNotIn("__MYNUR_RANGE_TOUCH__", html)
                    self.assertEqual(html.count("function bindRangeTouch("), 1)
                    self.assertNotRegex(html, r'(?:src|href)="https?://')

    def test_lesson_resources_and_script_hash(self):
        html = lesson().decode("utf-8")
        self.assertEqual(set(re.findall(r'href="([^"]+)"', html)), {"Lab.html", "Replay.html"})
        script, = re.findall(r"<script>(.*?)</script>", html, re.S)
        digest = b64encode(sha256(script.encode("utf-8")).digest()).decode("ascii")
        self.assertIn(f"script-src 'sha256-{digest}'", html)
        self.assertNotIn("<!-- POLICY -->", html)
        self.assertNotIn("__MIXED__", html)

    def test_lesson_matches_all_integer_thresholds_and_teacher_answers(self):
        html = lesson().decode("utf-8")
        raw, = re.findall(r'<script type="application/json" id="values">([^<]+)</script>', html)
        frames = json.loads(raw)
        self.assertEqual(frames, timeline("mixed"))
        self.assertEqual(frames[13]["score"], 0.486)
        self.assertIsNone(frames[14]["score"])
        self.assertEqual(simulate("mixed", .81, 6)["completed_at"], 23)
        self.assertEqual(simulate("mixed", .84, 6)["stars"], 5)
        self.assertEqual(frames[14]["state"], "dropout")
        for cutoff in range(101):
            with self.subTest(cutoff=cutoff):
                ticks = [f["tick"] for f in frames if f["score"] is not None and f["score"] >= cutoff / 100]
                ref = simulate("mixed", cutoff / 100, 5)
                self.assertEqual(ref["stars"], min(len(ticks), 5))
                self.assertEqual(ref["completed_at"], ticks[4] if len(ticks) >= 5 else None)
                if cutoff == 85:
                    self.assertEqual(ticks, [6, 7, 24, 25])
                if cutoff == 84:
                    self.assertEqual(ticks[4], 26)
                if cutoff == 81:
                    self.assertEqual(ticks[4], 22)
                if cutoff > 81:
                    self.assertLess(len([t for t in ticks if t <= 22]), 5)
                if cutoff > 85:
                    self.assertEqual(ticks, [])
