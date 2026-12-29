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
from signals import simulate
from tools.build_classroom import lesson
from tools.replay_frames import render_replay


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
            plain, preview = game["previewHint"]
            original = b"".join(parts).decode("utf-8")
            self.assertEqual(original.count(plain), 1)
            programs.append(original.replace(plain, preview))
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
            {"title": "🏎️ ❤️ 7️⃣", "threshold": 0.85, "goal": 1},
        ]
        invalid = [" ", "光" * 33, "a\n", "\u200b", "\ud800", "\u2800", " \u2800\u3000", "\ufe0f",
                   "\U000e0100", "\u3164\uffa0", "\u115f\u1160", "\u034f\u0301", "\u2800\ufe0f"]
        data = {"games": self.games, "configs": configs, "invalid": invalid}
        lines = subprocess.check_output(["node", "-e", script], input=json.dumps(data).encode(), timeout=20)
        expected = [_render("mynur-" + name, name, _config(name, config))
                    for name in self.games for config in configs]
        self.assertEqual([b64decode(line) for line in lines.splitlines()], expected)

    @unittest.skipUnless(shutil.which("node"), "Node.js needed for JavaScript import checks")
    def test_reopen_only_canonical_lab_exports(self):
        logic = re.findall(r"^  function (?:compose|validTitle|readWork)\(.*?^  }", self.page, re.M | re.S)
        self.assertEqual(len(logic), 3)
        script = "\n".join(logic) + r"""
const assert = require("node:assert/strict");
const {games, editor, examples, lesson, replay} = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
for (const game of Object.values(games)) {
  game.parts = game.parts.map(s => Buffer.from(s, "base64").toString("utf8"));
}
assert.deepEqual(readWork(games, editor), {editor:true});
assert.deepEqual(readWork(games, lesson), {lesson:true});
assert.deepEqual(readWork(games, replay), {replay:true});
assert.equal(readWork(games, "<title>第五颗星 · MyNur 体验课</title>"), null);
for (const [key, game] of Object.entries(games)) {
  const {config, page} = examples[key];
  assert.deepEqual(readWork(games, page), {key, config});
  assert.deepEqual(readWork(games, page.replaceAll("\n", "\r\n")), {key, config});
  const legacy = {...config, title:"\u2800\ufe0f"};
  assert.deepEqual(readWork(games, compose(game, legacy)), {key, config:legacy});
  assert.equal(validTitle(legacy.title), false);
  for (let i=0; i<=100; ++i) {
    const draft = {...config, threshold:i/100, goal:1+i%20};
    assert.deepEqual(readWork(games, compose(game, draft)), {key, config:draft});
  }
  for (const patch of [{title:" "}, {title:"a".repeat(33)}, {title:"x\u200b"}, {title:[]},
      {threshold:"0.6"}, {threshold:0.765}, {threshold:-1}, {threshold:1.1}, {goal:0},
      {goal:21}, {goal:1.5}, {goal:true}, {palette:"other"}, {extra:true}]) {
    assert.equal(readWork(games, compose(game, {...config, ...patch})), null);
  }
  const [head, tail] = game.parts;
  for (const bad of [
      head + "{}" + tail, head + "{" + tail, head + " ".repeat(32769) + tail,
      page + "<p>extra</p>", page.replace("<body", "<body hidden"),
      page.replace('"goal":', '"goal":1,"goal":'), page.replace('"tick":1', '"tick":2'),
      page.replace('"score":null', '"score":0'), page.replace('"project_id":"mynur-', '"project_id":"other-'),
      page.replace('"template_id":"', '"template_id":"other-'), page.replace("<script>", "<script>/* edit */")
  ]) assert.equal(readWork(games, bad), null);
}
"""
        examples = {}
        for key in self.games:
            config = _config(key, {"title": "海</script><b>&港$&", "palette": "sunset", "threshold": 0.29})
            page = _render("mynur-" + key, key, config).decode("utf-8")
            examples[key] = {"config": config, "page": page}
        data = {"games": self.games, "editor": self.page, "examples": examples,
                "lesson": lesson().decode(), "replay": render_replay(html=True).decode()}
        subprocess.run(["node", "-e", script], input=json.dumps(data).encode(), timeout=20, check=True)

    @unittest.skipUnless(shutil.which("node"), "Node.js needed for classroom download checks")
    def test_download_names_use_fresh_local_randomness_only(self):
        helper, = re.findall(r"^  function downloadName\(.*?^  }", self.page, re.M | re.S)
        script = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const code = require("node:fs").readFileSync(0, "utf8") + "\ndownloadName";
const words = [0, 0x000001ab, 0xffffffff];
const crypto = {getRandomValues(array) {
  assert.equal(array.byteLength, 4);
  array[0] = words.shift();
  return array;
}};
const name = vm.runInNewContext(code, {crypto});
assert.equal(name("mynur-racer"), "mynur-racer-00000000.html");
assert.equal(name("mynur-racer"), "mynur-racer-000001ab.html");
assert.equal(name("mynur-lighthouse"), "mynur-lighthouse-ffffffff.html");
for (const crypto of [undefined, {getRandomValues() {throw Error("offline viewer")}}]) {
  const offline = vm.runInNewContext(code, {crypto, Math:{floor:Math.floor, random:()=>0.5}});
  assert.equal(offline("mynur-racer"), "mynur-racer-80000000.html");
}
"""
        subprocess.run(["node", "-e", script], input=helper.encode(), timeout=20, check=True)

    @unittest.skipUnless(shutil.which("node"), "Node.js needed for project import checks")
    def test_index_files_from_python_can_lend_only_verified_settings(self):
        logic = re.findall(r"^  function (?:compose|validTitle|readWork)\(.*?^  }", self.page, re.M | re.S)
        script = "\n".join(logic) + r"""
const assert = require("node:assert/strict");
const {games, cases} = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
for (const game of Object.values(games)) {
  game.parts = game.parts.map(part => Buffer.from(part, "base64").toString("utf8"));
}
for (const {key, config, page} of cases) {
  assert.equal(readWork(games, page, "renamed.html"), null);
  for (const file of ["index.html","INDEX.HTML","index (2).html"]) {
    const imported = readWork(games, page.replaceAll("\n","\r\n"), file);
    assert.deepEqual(imported, {key, config, project:true});
    assert(!compose(games[key], imported.config).includes('"project_id":"group-5"'));
  }
  for (const invalid of [
    ...(page.includes("maximumSignificantDigits:17")
        ? [page.replace("maximumSignificantDigits:17", "maximumSignificantDigits:15")] : []),
    page + " ", page.replace("<script>", "<script>/* changed */"),
    page.replace('"tick":1', '"tick":2'), page.replace('"goal":', '"goal":1,"goal":'),
    page.replace('"score":null', '"score":0'), page.replace('"config":', '"extra":0,"config":'),
    ...["con","lpt8","aux","COM1","ab/c","private folder","a".repeat(41)].map(id =>
      page.replace('"group-5"', JSON.stringify(id)))
  ]) assert.equal(readWork(games, invalid, "index.html"), null);
}
"""
        cases = []
        for key in self.games:
            head, tail = _template(key)
            for level in (0, 0.0, -0.0, 0.00001, 1e-9, 5e-324, 0.07, 0.29, 0.765, 0.818,
                          0.8400001, 0.8400000000000001, 0.85, 0.85201, 0.852000001, 1, 1.0):
                config = _config(key, {"title": "海</script>港&", "palette": "sunset",
                                       "goal": 6, "threshold": level})
                previous = head + _payload("group-5", key, config) + tail
                for page in dict.fromkeys([previous, _render("group-5", key, config)]):
                    cases.append({"key": key, "config": config, "page": page.decode("utf-8")})
        proc = subprocess.run(["node", "-e", script], input=json.dumps({"games": self.games, "cases": cases}).encode(),
                              capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode(errors="replace")[-900:])

    @unittest.skipUnless(shutil.which("node"), "Node.js needed for draft checks")
    def test_keep_draft_explains_when_the_title_needs_repair(self):
        logic = re.findall(r"^  function (?:validTitle|nearestPercent|gameName|describe|openDialog|replaceDraft)\(.*?^  }", self.page, re.M | re.S)
        self.assertEqual(len(logic), 6)
        script = "\n".join(logic) + r"""
const assert = require("node:assert/strict");
const configs = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const nodes = {}, byId = id => nodes[id] ??= {};
const innerWidth = 320;
const gutter = new Map();
const document = {documentElement: {
  clientWidth: innerWidth, style: {setProperty: (key, value) => gutter.set(key, value)},
}};
const form = {}, confirm = {showModal() { this.open = true; }, querySelector: () => form};
const openRequest = 1, key = "racer";
const games = {};
for (const [name, config] of Object.entries(configs)) {
  games[name] = {data:{config}, original:config, draft:{...config, threshold:0.71}};
}
for (const next of ["racer", "lighthouse"]) {
  for (const [title, valid] of [["  ", false], ["星".repeat(33), false], ["海边练习", true]]) {
    games[next].draft.title = title;
    const before = JSON.stringify(games);
    const scrollbar = next === key ? 15 : 0;
    document.documentElement.clientWidth = innerWidth - scrollbar;
    confirm.open = false;
    replaceDraft(next, configs[next]);
    assert(confirm.open);
    assert.equal(gutter.get("--modal-gutter"), scrollbar ? "stable" : "auto");
    const [draft, incoming, hint=""] = byId("draft-summary").textContent.split("\n");
    if (valid) assert(draft.includes(title));
    else assert.match(draft, /标题.*修改/);
    assert(incoming.includes(configs[next].title));
    assert.equal(hint.includes("切回"), next !== key);
    if (next !== key) assert(hint.includes(configs[next].title));
    if (!valid) assert.match(hint, /修改标题.*下载/);
    else {
      assert.doesNotMatch(hint, /修改标题/);
      assert.equal(hint.includes("下载"), next !== key);
    }
    form.onsubmit({submitter:byId("cancel")});
    assert.equal(JSON.stringify(games), before);
  }
}
"""
        configs = {name: game["data"]["config"] for name, game in self.games.items()}
        subprocess.run(["node", "-e", script], input=json.dumps(configs).encode(), timeout=20, check=True)

    @unittest.skipUnless(shutil.which("node"), "Node.js needed for threshold comparison checks")
    def test_conversion_compares_both_results_with_the_python_game(self):
        logic = re.findall(r"^  function (?:forecast|nearestPercent)\(.*?^  }", self.page, re.M | re.S)
        self.assertEqual(len(logic), 2)
        script = "\n".join(logic) + r"""
const assert = require("node:assert/strict");
const {games, cases} = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
for (let n=0; n<100; ++n) {
  assert.equal(nearestPercent((10*n+5)/1000), n+1);
  assert.equal(nearestPercent((10*n+4)/1000), n);
}
for (const {data:{scenarios}} of Object.values(games)) {
  for (const [level, pct, goal, original, copy] of cases) {
    assert.equal(nearestPercent(level), pct);
    for (const [input, expected] of [[level, original], [pct/100, copy]]) {
      const {stars, at} = forecast(scenarios.mixed, input, goal);
      assert.deepEqual([stars, at], expected);
    }
  }
}
"""
        def result(level, goal):
            game = simulate("mixed", level, goal)
            return [game["stars"], game["completed_at"]]

        cases = [[level, pct, goal, result(level, goal), result(pct / 100, goal)]
                 for level, pct in [(0, 0), (0.145, 15), (0.765, 77), (0.818, 82), (0.852, 85),
                                    (0.8400001, 84), (0.8400000000000001, 84), (0.852000001, 85),
                                    (0.853, 85), (0.995, 100), (1, 100)]
                 for goal in range(1, 21)]
        subprocess.run(["node", "-e", script], input=json.dumps({"games": self.games, "cases": cases}).encode(),
                       timeout=20, check=True)

    @unittest.skipUnless(shutil.which("node"), "Node.js needed for preview checks")
    def test_preview_uses_selected_scenarios_integer_limit_without_changing_exports(self):
        parts = re.findall(r"^  function (?:compose|composePreview|sliderLimit)\(.*?^  }",
                           self.page, re.M | re.S)
        self.assertEqual(len(parts), 3)
        script = "\n".join(parts) + r"""
const assert = require("node:assert/strict");
const games = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
for (const [key, game] of Object.entries(games)) {
  game.parts = game.parts.map(s => Buffer.from(s, "base64").toString("utf8"));
  // Exercise the real inline hint routine with the same select element as the preview.
  for (let goal=1; goal<=20; goal++) {
    const cfg = {...game.data.config, title:game.previewHint[0], goal, threshold:1};
    const before = compose(game, cfg);
    const preview = composePreview(game, cfg);
    assert.equal(compose(game,cfg), before);
    assert.ok(!before.includes("sliderLimits"));
    const data = JSON.parse(preview.match(/<script type="application\/json" id="mynur-data">(.+?)<\/script>/)[1]);
    assert.equal(data.config.title,cfg.title);
    assert.ok(!("sliderLimits" in cfg));
    const hint = preview.match(/  function roundAdvice\(\) \{[\s\S]*?\n  \}/)[0];
    for (const [id, frames] of Object.entries(data.scenarios)) {
      const select={value:id};
      const advice = Function("scenarios","config","threshold","goal","select","scenario","scoreOf",
          "frameScore","document",hint+"\nreturn roundAdvice();");
      const score = f => f.state === "ready" ? f.score : null;
      const message = advice(data.scenarios,data.config,1,goal,select,select,score,score,
        {getElementById: name => { assert.equal(name,"scenario"); return select; }});
      const limit = sliderLimit(frames,goal);
      assert.ok(message.includes(limit+"% 或更低"), [key,goal,id,message,limit].join("/"));
    }
  }
}
"""
        subprocess.run(["node", "-e", script], input=json.dumps(self.games).encode(), timeout=20, check=True)

    @unittest.skipUnless(shutil.which("node"), "Node.js needed for slider advice checks")
    def test_slider_advice_matches_reachable_integer_settings(self):
        logic = re.findall(r"^  function (?:sliderLimit|sliderAdvice)\(.*?^  }", self.page, re.M | re.S)
        self.assertEqual(len(logic), 2)
        script = "\n".join(logic) + r"""
const assert = require("node:assert/strict");
const games = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
assert.equal(sliderLimit([{state:"ready", score:0.29}], 1), 29);
assert.equal(sliderLimit([{state:"dropout", score:null}], 1), null);
for (const {data:{scenarios}} of Object.values(games)) {
  const labels = Object.fromEntries(Object.keys(scenarios).map(name => [name, name]));
  for (const frames of Object.values(scenarios)) {
    for (let goal=1; goal<=20; ++goal) {
      const reachable = Array.from({length:101}, (_, n) => n).filter(p =>
        frames.filter(f => f.state === "ready" && f.score >= p/100).length >= goal);
      assert.equal(sliderLimit(frames, goal), reachable.at(-1) ?? null);
    }
  }
  assert.match(sliderAdvice(scenarios, {goal:1, threshold:1}, labels), /所有情景 85% 或更低/);
  assert.equal(sliderAdvice(scenarios, {goal:1, threshold:0.85}, labels), "");
  const tips = sliderAdvice(scenarios, {goal:20, threshold:1}, labels);
  for (const text of ["mixed 47%", "steady 70%", "poor_quality、dropout 60%"]) assert(tips.includes(text));
}
"""
        subprocess.run(["node", "-e", script], input=json.dumps(self.games).encode(), timeout=20, check=True)


if __name__ == "__main__":
    unittest.main()
