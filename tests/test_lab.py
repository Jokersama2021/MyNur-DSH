# SPDX-License-Identifier: Apache-2.0
"""Verify the offline editor against the project's own renderer."""

from base64 import b64decode, b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from projects import _config, _payload, _render, _template


class LabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = subprocess.check_output([sys.executable, "-IBS", ROOT / "tools/build_lab.py"], timeout=20)
        cls.page = raw.decode("utf-8")
        data, = re.findall(r'<script type="application/json" id="lab-data">([^<]+)</script>', cls.page)
        cls.games = json.loads(data)

    def test_embedded_games_and_script_policy(self):
        self.assertEqual(set(self.games), {"lighthouse", "racer"})
        self.assertIn("default-src 'none'", self.page)
        self.assertIn('sandbox="allow-scripts allow-forms"', self.page)
        self.assertNotIn("allow-same-origin", self.page)
        self.assertNotIn(" src=", self.page)
        programs = [self.page]
        for name, game in self.games.items():
            parts = [b64decode(text, validate=True) for text in game["parts"]]
            self.assertEqual(parts, _template(name))
            programs.append(b"".join(parts).decode("utf-8"))
            expected = _payload("mynur-" + name, name, _config(name, {}))
            self.assertEqual(game["data"], json.loads(expected))
        for doc in programs:
            code, = re.findall(r"<script>(.*?)</script>", doc, re.S)
            digest = b64encode(sha256(code.encode()).digest()).decode()
            self.assertIn(f"'sha256-{digest}'", self.page)

    @unittest.skipUnless(shutil.which("node"), "Node.js needed for JavaScript parity checks")
    def test_editor_output_matches_python_byte_for_byte(self):
        # Run the two pure functions from the trusted editor. Inputs travel as JSON on stdin.
        logic = re.findall(r"^  function (?:compose|validTitle)\(.*?^  }", self.page, re.M | re.S)
        self.assertEqual(len(logic), 2)
        script = "\n".join(logic) + r"""
const {games, configs, invalid} = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
if (invalid.some(validTitle)) throw Error("unexpected valid title");
for (const game of Object.values(games)) {
  game.parts = game.parts.map(s => Buffer.from(s, "base64").toString("utf8"));
  for (const config of configs) {
    if (!validTitle(config.title)) throw Error("unexpected invalid title");
    console.log(Buffer.from(compose(game, {...game.data.config, ...config})).toString("base64"));
  }
}
"""
        configs = [
            {"title": "海</script><b>&\u2028\u2029港$&", "threshold": 0, "goal": 1, "palette": "sunset"},
            {"title": "🌊" * 32, "threshold": 1, "goal": 20},
            {"title": "机器人小组", "threshold": 0.07, "goal": 4},
        ]
        data = {"games": self.games, "configs": configs, "invalid": [" ", "光" * 33, "a\n", "\u200b", "\ud800"]}
        lines = subprocess.check_output(["node", "-e", script], input=json.dumps(data).encode(), timeout=20)
        expected = [_render("mynur-" + name, name, _config(name, config))
                    for name in self.games for config in configs]
        self.assertEqual([b64decode(line) for line in lines.splitlines()], expected)


if __name__ == "__main__":
    unittest.main()
