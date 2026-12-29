# SPDX-License-Identifier: Apache-2.0
"""Build the two-file classroom example straight from its published instructions."""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def run(directory, *args):
    process = subprocess.run([sys.executable, "-I", "-B", "-S", *args], cwd=directory,
                             capture_output=True, encoding="utf-8", timeout=30)
    if process.returncode or process.stderr:
        raise AssertionError(process.stdout + process.stderr)
    return process.stdout


class StageTest(unittest.TestCase):
    def test_tutorial_from_a_blank_project(self):
        guide = (ROOT / "docs" / "stage.md").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            run(root, ROOT / "create_ssvep.py", "stage", "--output-root", "games")
            project = root / "games" / "stage"
            for extension, name in [("json", "config.json"), ("python", "controls.py")]:
                code, = re.findall("```" + extension + "\n(.*?)```", guide, re.S)
                (project / name).write_text(code, encoding="utf-8")
            text = run(project, "main.py")
            self.assertEqual(text.count("提词  "), 1)
            self.assertEqual(text.count("提纲  预测  *搭桥  比较  回顾"), 1)
            self.assertEqual([line.split()[1] for line in text.splitlines()
                              if line.startswith("纸桥挑战  ")], ["1/4", "2/4", "1/4"])
            text = run(project, "main.py", "--scenario", "dropout", "--jsonl")
            frames = [json.loads(line) for line in text.splitlines()]
            self.assertEqual([i for i, frame in enumerate(frames, 1) if frame["state"] == "dropout"],
                             [8, 9, 10])
            self.assertEqual([(i, frame["command"]) for i, frame in enumerate(frames, 1) if frame["command"]],
                             [(6, "cue"), (16, "forward")])


if __name__ == "__main__":
    unittest.main()
