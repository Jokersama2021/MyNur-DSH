# SPDX-License-Identifier: Apache-2.0
"""Compare every replay frame with the standalone CLI in a clean directory."""

import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.replay_frames import _portable_scores


class ReplayFramesTests(unittest.TestCase):
    def launch(self, cwd, *args):
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-S", *args], cwd=cwd,
            capture_output=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        return result.stdout

    def test_html_contains_the_exact_payload_and_needs_no_server(self):
        with tempfile.TemporaryDirectory() as temp:
            tool = ROOT / "tools" / "replay_frames.py"
            html = self.launch(temp, tool, "--html")
            match = re.search(r'<script id="replay" type="application/json">([^<]+)</script>', html)
            self.assertIsNotNone(match)
            self.assertEqual(json.loads(match[1]), json.loads(self.launch(temp, tool)))
            self.assertIn("default-src 'none'", html)
            self.assertNotIn("__MYNUR_REPLAY__", html)
            self.assertNotIn(" src=", html)

    def test_replay_matches_generated_jsonl(self):
        version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
        with tempfile.TemporaryDirectory() as temp:
            cwd = Path(temp).resolve()
            replay = json.loads(self.launch(cwd, ROOT / "tools" / "replay_frames.py"))
            self.assertEqual(replay["schema"], 1)
            self.assertEqual(replay["version"], version)
            self.assertEqual(replay["origin"], "synthetic")
            self.assertEqual(set(replay["templates"]), {"grid", "reader"})
            for preset, template in replay["templates"].items():
                self.launch(cwd, ROOT / "create_ssvep.py", preset, "--preset", preset,
                            "--output-root", cwd / "projects")
                project = cwd / "projects" / preset
                config = json.loads((project / "config.json").read_text(encoding="utf-8"))
                self.assertEqual(template["config"], config)
                self.assertEqual(set(template["scenarios"]), {"sequence", "dropout", "ambiguous", "idle"})
                for scenario, frames in template["scenarios"].items():
                    with self.subTest(preset=preset, scenario=scenario):
                        raw = self.launch(cwd, project / "main.py", "--scenario", scenario, "--jsonl")
                        self.assertTrue(frames)
                        self.assertEqual(frames, [json.loads(line) for line in raw.splitlines()])

    def test_classroom_replay_preserves_decisions_and_visible_numbers(self):
        tool = ROOT / "tools" / "replay_frames.py"
        with tempfile.TemporaryDirectory() as temp:
            raw = json.loads(self.launch(temp, tool))
            html = self.launch(temp, tool, "--html", "--portable")
            payload, = re.findall(r'<script id="replay" type="application/json">([^<]+)</script>', html)
            portable = json.loads(payload)
            self.assertEqual(portable, json.loads(self.launch(temp, tool, "--portable")))
        for name, template in raw["templates"].items():
            for scenario, frames in template["scenarios"].items():
                copy = portable["templates"][name]["scenarios"][scenario]
                self.assertEqual(len(copy), len(frames))
                for frame, shown in zip(frames, copy):
                    if not frame["scores"]:
                        self.assertEqual(frame, shown)
                        continue
                    self.assertEqual(shown["scores"], [round(v, 10) for v in frame["scores"]])
                    self.assertEqual(shown["score"], max(shown["scores"]))
                    self.assertAlmostEqual(shown["margin"], frame["margin"], delta=1e-10)
                    displayed = [*frame["scores"], frame["score"], frame["margin"]]
                    adjusted = [*shown["scores"], shown["score"], shown["margin"]]
                    self.assertEqual([f"{v:.3f}" for v in displayed], [f"{v:.3f}" for v in adjusted])
                    for key in ("score", "scores", "margin"):
                        frame[key] = shown[key]
        self.assertEqual(raw, portable)

    def test_classroom_rounding_cannot_create_a_pass_or_an_extra_winner(self):
        config = {"min_score": 0.55, "min_margin": 0.1}
        for scores in ([0.55 - 1e-14, 0.2], [0.8, 0.7 + 1e-14], [0.5, 0.5 - 1e-14]):
            with self.subTest(scores=scores), self.assertRaises(ValueError):
                _portable_scores({"scores": scores, "score": max(scores), "candidate": None}, config)


if __name__ == "__main__":
    unittest.main()
