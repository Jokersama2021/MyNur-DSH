"""Exercise the plugin's stdio server without importing it or requiring an MCP SDK."""

import asyncio
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path


PLUGIN = Path(__file__).resolve().parents[1]
TIMEOUT = 10
GAME_SCENARIOS = ("mixed", "steady", "poor_quality", "dropout")


class McpStdioTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.sandbox = Path(directory.name).resolve()
        self.root = self.sandbox / "MyNur 中文项目"
        self.root.mkdir()
        self.server = await asyncio.create_subprocess_exec(
            sys.executable, "-I", "-B", "-X", "utf8", "server.py",
            "--output-root", str(self.root),
            cwd=PLUGIN,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            limit=1024 * 1024,
        )
        self.addAsyncCleanup(self.close_server)
        self.request_id = 0
        hello = await self.request("initialize", {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "mynur-test", "version": "1"},
        })
        self.assertTrue(hello["protocolVersion"])
        self.assertIn("tools", hello["capabilities"])
        await self.send({"method": "notifications/initialized"})

    async def close_server(self):
        # MCP stdio clients close stdin to end the session.
        self.server.stdin.close()
        try:
            remaining, _ = await asyncio.wait_for(self.server.communicate(), TIMEOUT)
        except asyncio.TimeoutError:
            self.server.kill()
            await asyncio.wait_for(self.server.wait(), TIMEOUT)
            self.fail("server did not exit on EOF")
        self.assertEqual(self.server.returncode, 0)
        self.assertEqual(remaining, b"")

    async def send(self, message):
        line = json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False)
        self.server.stdin.write((line + "\n").encode("utf-8"))
        await asyncio.wait_for(self.server.stdin.drain(), TIMEOUT)

    async def request(self, method, params):
        self.request_id += 1
        await self.send({"id": self.request_id, "method": method, "params": params})
        line = await asyncio.wait_for(self.server.stdout.readline(), TIMEOUT)
        self.assertTrue(line.endswith(b"\n"), f"no complete reply to {method}")
        reply = json.loads(line.decode("utf-8"))
        self.assertEqual(reply["jsonrpc"], "2.0")
        self.assertEqual(reply["id"], self.request_id)
        self.assertNotIn("error", reply)
        return reply["result"]

    async def call(self, name, *, error=False, **arguments):
        result = await self.request("tools/call", {"name": name, "arguments": arguments})
        content = result["content"][0]
        self.assertEqual(content["type"], "text")
        data = json.loads(content["text"])
        failed = result.get("isError", False)
        if error is not None:
            self.assertIs(failed, error, content["text"][:300])
        if failed:
            self.assertTrue(data["error"]["code"])
        else:
            self.assertIs(data["ok"], True)
            self.assertEqual(result["structuredContent"], data)
        return data

    def snapshot(self):
        return {
            path.relative_to(self.sandbox): path.read_bytes() if path.is_file() else None
            for path in self.sandbox.rglob("*")
        }

    async def test_new_project_prompts_explain_name_conflicts_without_creating_the_root(self):
        self.root.rmdir()
        prompts = (await self.request("prompts/list", {}))["prompts"]
        self.assertEqual(len(prompts), 3)
        for prompt in prompts:
            with self.subTest(name=prompt["name"]):
                reply = await self.request("prompts/get", {"name": prompt["name"]})
                text = reply["messages"][0]["content"]["text"]
                for hint in ("输出根目录", "上一级", "没指定新短名时先问我", "重名就停下", "不自动换名"):
                    self.assertIn(hint, text)
                self.assertFalse(self.root.exists())

    async def test_discovery(self):
        before = self.snapshot()
        tools = (await self.request("tools/list", {}))["tools"]
        self.assertCountEqual([tool["name"] for tool in tools], [
            "list_templates", "create_project", "validate_project", "simulate_project",
            "create_ssvep_project", "validate_ssvep_project", "simulate_ssvep_project", "rehearse_experiment",
        ])
        for tool in tools:
            schema = tool["inputSchema"]
            self.assertEqual(schema["type"], "object")
            required = [] if tool["name"] == "list_templates" else ["project_id"]
            self.assertEqual(schema.get("required", []), required)
            if required:
                reserved = schema["properties"]["project_id"]["not"]["pattern"]
                self.assertRegex("com0", reserved)
                self.assertNotRegex("compass", reserved)
            if tool["name"] == "create_project":
                title = schema["properties"]["config"]["properties"]["title"]
                self.assertNotRegex("　 ", title["pattern"])
                self.assertRegex("星港", title["pattern"])
            if tool["name"] == "rehearse_experiment":
                markers = schema["properties"]["markers"]
                self.assertEqual(markers["type"], "boolean")
                self.assertIs(markers["default"], True)
            if tool["name"] not in ("simulate_project", "simulate_ssvep_project", "rehearse_experiment"):
                continue
            preview = schema["properties"]["preview"]
            self.assertEqual(preview["type"], "object")
            self.assertFalse(preview["additionalProperties"])
            self.assertFalse(preview.get("required"))
            self.assertNotIn("default", preview)
            self.assertTrue(tool["annotations"]["readOnlyHint"])
            if tool["name"] != "simulate_project":
                self.assertCountEqual(preview["properties"], ("min_score", "min_margin"))
                for field in preview["properties"].values():
                    self.assertNotIn("default", field)
                    self.assertEqual((field["type"], field["exclusiveMinimum"], field["maximum"]), ("number", 0, 1))
            else:
                scenario = schema["properties"]["scenario"]
                self.assertCountEqual(scenario["enum"], (*GAME_SCENARIOS, "all"))
                self.assertEqual(scenario["default"], "mixed")
                self.assertCountEqual(preview["properties"], ("threshold", "goal"))
                for key, kind, low, high in (("threshold", "number", 0, 1), ("goal", "integer", 1, 20)):
                    field = preview["properties"][key]
                    self.assertNotIn("default", field)
                    self.assertEqual((field["type"], field["minimum"], field["maximum"]), (kind, low, high))
        templates = (await self.call("list_templates"))["templates"]
        ids = [item.get("id", item.get("template_id")) for item in templates]
        self.assertCountEqual(ids, ["lighthouse", "racer"])
        self.assertEqual(self.snapshot(), before)

    async def test_ssvep_catalogue_examples_are_ready_to_submit(self):
        ssvep = (await self.call("list_templates"))["ssvep"]
        self.assertEqual(ssvep["defaults_preset"], "grid")
        examples = ssvep["create_examples"]
        self.assertCountEqual(examples, ssvep["presets"])
        for preset, args in examples.items():
            with self.subTest(preset=preset):
                self.assertEqual(set(args), {"project_id", "preset"})
                self.assertEqual(args["preset"], preset)
                await self.call("create_ssvep_project", **args)
                checked = await self.call("validate_ssvep_project", project_id=args["project_id"])
                self.assertTrue(checked["valid"])
                self.assertEqual(checked["controller"], preset)
                saved = self.root / args["project_id"] / "config.json"
                if preset == "grid":
                    self.assertEqual(json.loads(saved.read_bytes()), ssvep["defaults"])
                else:
                    self.assertEqual(checked["parameters"]["commands"], ["previous", "next"])
                    self.assertEqual(checked["parameters"]["frequencies_hz"], [10, 12])

    async def test_rehearsals_keep_the_selected_project_when_both_presets_exist(self):
        examples = (await self.call("list_templates"))["ssvep"]["create_examples"]
        for args in examples.values():
            await self.call("create_ssvep_project", **args)
        before = self.snapshot()
        for preset, args in examples.items():
            project_id = args["project_id"]
            checked = await self.call("validate_ssvep_project", project_id=project_id)
            self.assertEqual(checked["controller"], preset)
            marked = await self.call("rehearse_experiment", project_id=project_id,
                                     markers=True, preview={"min_score": 1})
            plain = await self.call("rehearse_experiment", project_id=project_id, markers=False)
            for result in (checked, marked, plain):
                self.assertEqual(result["project_id"], project_id)
                self.assertEqual(result["entry"], project_id + "/main.py")
            for side in (marked, marked["preview"]):
                self.assertEqual(side["validation"]["classes"], checked["parameters"]["commands"])
            self.assertIsNone(plain["validation"])
            self.assertNotIn("preview", plain)
        missing = await self.call("validate_ssvep_project", project_id="missing", error=True)
        self.assertEqual(missing["error"]["code"], "not_found")
        self.assertEqual(self.snapshot(), before)

    async def test_ssvep_preview_is_read_only_and_does_not_replace_saved_results(self):
        async def run(**options):
            return await self.call("simulate_ssvep_project", project_id="book", **options)

        await self.call("create_ssvep_project", project_id="book", preset="reader", config={"min_margin": 0.12})
        before = self.snapshot()
        original = await run()
        self.assertNotIn("preview", original)
        self.assertEqual(await run(preview={}), original)
        for change in (None, {"min_score": 0}, {"min_margin": 1.1}, {"min_score": True}, {"goal": 3}):
            with self.subTest(change=change):
                failed = await run(preview=change, error=True)
                self.assertEqual(failed["error"]["code"], "invalid_preview")

        # A failed call must leave the same session usable. Only the trial loses its actions.
        trial = await run(preview={"min_score": 1})
        preview = trial.pop("preview")
        self.assertEqual(trial, original)
        self.assertTrue(original["actions"])
        self.assertEqual(preview["actions"], [])
        self.assertEqual((preview["min_score"], preview["min_margin"]), (1, 0.12))
        self.assertEqual((preview["scenario"], preview["steps"]), ("sequence", original["steps"]))
        self.assertEqual(sum(preview["states"].values()), preview["steps"])
        self.assertEqual(preview["states"].get("active", 0), 0)
        self.assertFalse(preview["device_checked"])
        self.assertEqual(preview["origin"], "synthetic")
        self.assertNotIn("assessment", preview)

        summary = await run(scenario="all")
        combined = await run(scenario="all", preview={"min_margin": 1})
        strict = combined.pop("preview")
        self.assertEqual(combined, summary)
        self.assertEqual((strict["min_score"], strict["min_margin"]), (original["parameters"]["min_score"], 1))
        self.assertTrue(summary["assessment"]["passed"])
        self.assertFalse(strict["assessment"]["passed"])
        self.assertNotIn("actions", strict)
        self.assertEqual(await run(), original)
        self.assertEqual(self.snapshot(), before)

    async def test_rehearsal_preview_keeps_marked_results_separate(self):
        async def run(**options):
            return await self.call("rehearse_experiment", project_id="book", **options)

        await self.call("create_ssvep_project", project_id="book", preset="reader", config={"min_margin": 0.12})
        before = self.snapshot()
        plain = await run(markers=False)
        self.assertIsNone(plain["validation"])
        self.assertNotIn("preview", plain)
        self.assertEqual(await run(markers=False, preview={}), plain)
        for options, code in (({"markers": 1}, "invalid_markers"),
                              ({"markers": False, "preview": {"min_score": 1}}, "invalid_preview"),
                              ({"preview": {"min_margin": 0}}, "invalid_preview"),
                              ({"preview": {"runs": 4}}, "invalid_preview")):
            failed = await run(error=True, **options)
            self.assertEqual(failed["error"]["code"], code)

        result = await run(preview={"min_score": 1})
        preview = result.pop("preview")
        self.assertEqual(result, await run())
        self.assertEqual(result, await run(markers=True, preview={}))
        self.assertEqual((result["origin"], result["runs"], result["trials"]), ("synthetic", 3, 6))
        self.assertEqual((preview["min_score"], preview["min_margin"]), (1, 0.12))
        self.assertIs(result["fit"], True)
        self.assertIs(preview["fit"], False)
        for branch, passed, misses in ((result, True, 0), (preview, False, 3)):
            report = branch["validation"]
            self.assertLessEqual({"method", "accuracy", "recall", "confusion"}, report.keys())
            self.assertEqual(report["classes"], ["previous", "next"])
            self.assertEqual((report["min_accuracy"], report["min_recall"]), (0.7, 0.5))
            self.assertEqual(report["abstentions_by_class"], [misses, misses])
            self.assertEqual(report["abstentions"], 2 * misses)
            mapping = branch["mapping_diagnostic"]
            self.assertEqual((mapping["total"], mapping["matches"]), (6, 6 - 2 * misses))
            self.assertIs(report["passed"], passed)
            self.assertIs(branch["model_saved"], False)
        passing = (await run(preview={"min_margin": 0.0001}))["preview"]
        self.assertIs(passing["validation"]["passed"], True)
        self.assertIs(passing["fit"], False)
        self.assertEqual(self.snapshot(), before)

    async def test_ssvep_preset_defaults_from_tools_list(self):
        tools = (await self.request("tools/list", {}))["tools"]
        create = next(tool for tool in tools if tool["name"] == "create_ssvep_project")
        fields = create["inputSchema"]["properties"]["config"]["properties"]
        # A form may submit defaults for every field it displays.
        defaults = {key: spec["default"] for key, spec in fields.items() if "default" in spec}
        for preset, adapter, frequencies, commands in (
            ("reader", "console", [10, 12], ["previous", "next"]),
            ("grid", "grid", [8, 10, 12, 15], ["left", "right", "up", "down"]),
        ):
            with self.subTest(preset=preset):
                created = await self.call("create_ssvep_project", project_id=preset,
                                          preset=preset, config=defaults)
                checked = await self.call("validate_ssvep_project", project_id=preset)
                self.assertEqual(created["parameters"], checked["parameters"])
                self.assertEqual(checked["controller"], preset)
                self.assertEqual(checked["parameters"]["frequencies_hz"], frequencies)
                self.assertEqual(checked["parameters"]["commands"], commands)
                self.assertEqual(checked["parameters"]["adapter"], adapter)
                self.assertFalse(checked["controller_executed"])

        short_grid = await self.call("create_ssvep_project", project_id="pair",
                                     config={**defaults, "frequencies_hz": [8, 10]})
        self.assertEqual(short_grid["parameters"]["commands"], ["left", "right"])
        before = self.snapshot()
        bad = await self.call("create_ssvep_project", project_id="wrong", preset="reader",
                              config={"adapter": "grid"}, error=True)
        self.assertEqual(bad["error"]["code"], "invalid_config")
        self.assertEqual(self.snapshot(), before)

    async def test_html_matches_simulation(self):
        for project, template, title, palette, threshold, goal in (
            ("harbor", "lighthouse", "星港灯塔", "aurora", 0.6, 5),
            ("track", "racer", "落日赛道", "sunset", 0.6, 5),
            ("high", "racer", "高门槛", "sunset", 1, 3),
        ):
            with self.subTest(template=template, project=project):
                config = dict(title=title, palette=palette, threshold=threshold, goal=goal)
                created = await self.call(
                    "create_project", project_id=project, template_id=template, config=config,
                )
                self.assertIn(
                    Path(created["entry"]), (Path("index.html"), Path(project, "index.html")),
                )
                page = (self.root / project / "index.html").read_text(encoding="utf-8")
                scripts = re.findall(
                    r'<script type="application/json" id="mynur-data">(.*?)</script>',
                    page, re.S,
                )
                self.assertEqual(len(scripts), 1)
                data = json.loads(scripts[0])
                self.assertIn(title, json.dumps(data, ensure_ascii=False))
                before = self.snapshot()
                checked = await self.call("validate_project", project_id=project)
                self.assertIs(checked["valid"], True)
                summary = await self.call("simulate_project", project_id=project, scenario="all")
                self.assertEqual(summary["scenario"], "all")
                self.assertNotIn("frames", summary)
                self.assertCountEqual(summary["results"], GAME_SCENARIOS)
                self.assertEqual((summary["threshold"], summary["goal"]), (threshold, goal))
                self.assertEqual(self.snapshot(), before)
                for scenario in GAME_SCENARIOS:
                    with self.subTest(scenario=scenario):
                        run = await self.call(
                            "simulate_project", project_id=project, scenario=scenario,
                        )
                        self.assertEqual(run["frames"], data["scenarios"][scenario])
                        self.assert_frames(run["frames"])
                        for key in ("source", "window_s", "step_s", "duration_s", "threshold", "goal"):
                            self.assertEqual(summary[key], run[key], key)
                        result = summary["results"][scenario]
                        self.assertEqual(result, {k: run[k] for k in ("stars", "completed", "completed_at")})
                        if threshold == 1:
                            self.assertEqual(result["stars"], 0)
                            self.assertIs(result["completed"], False)
                            self.assertIsNone(result["completed_at"])
                        expected = "ready" if scenario in ("mixed", "steady") else scenario
                        self.assertIn(expected, {frame["state"] for frame in run["frames"]})
                self.assertEqual(self.snapshot(), before)

    async def test_same_short_name_in_different_output_folders(self):
        first = await self.call("create_project", project_id="star", template_id="lighthouse")
        self.assertEqual(first["template_id"], "lighthouse")
        # Keep the first copy beside the configured root. A short name is local to its parent.
        self.root.rename(self.sandbox / "other")
        self.root.mkdir()
        missing = await self.call("validate_project", project_id="star", error=True)
        self.assertEqual(missing["error"]["code"], "not_found")
        self.assertFalse((self.root / "star").exists())
        self.assertNotIn(self.sandbox.name, str(missing))

        await self.call("create_project", project_id="star", template_id="racer")
        before = self.snapshot()
        for tool in ("validate_project", "simulate_project"):
            result = await self.call(tool, project_id="star")
            self.assertEqual(result["entry"], first["entry"])
            self.assertEqual(result["template_id"], "racer")
            self.assertNotIn(self.sandbox.name, str(result))
        self.assertEqual(self.snapshot(), before)

    async def test_game_preview_keeps_original_results_and_files(self):
        async def run(**options):
            return await self.call("simulate_project", project_id="lesson", **options)

        await self.call("create_project", project_id="lesson", config={"threshold": 0.85, "goal": 5})
        before = self.snapshot()
        original = await run()
        summary = await run(scenario="all")
        self.assertNotIn("preview", original)
        self.assertNotIn("preview", summary)
        self.assertEqual(summary["results"]["mixed"], dict(stars=4, completed=False, completed_at=None))
        self.assertEqual(await run(preview={}), original)
        for change, level, goal, stars, tick in (
            ({"threshold": 0.84}, 0.84, 5, 5, 26),
            ({"threshold": 0.81}, 0.81, 5, 5, 22),
            ({"goal": 6}, 0.85, 6, 4, None),
            ({"threshold": 0.81, "goal": 6}, 0.81, 6, 6, 23),
        ):
            with self.subTest(change=change):
                trial = await run(preview=change)
                self.assertEqual(trial.pop("preview"), dict(threshold=level, goal=goal, stars=stars,
                                                            completed=tick is not None, completed_at=tick))
                self.assertEqual(trial, original)
        combined = await run(scenario="all", preview={"threshold": 0.84})
        results = {}
        for scenario in GAME_SCENARIOS:
            trial = await run(scenario=scenario, preview={"threshold": 0.84})
            results[scenario] = {key: trial["preview"][key] for key in ("stars", "completed", "completed_at")}
        self.assertEqual(combined.pop("preview"), dict(threshold=0.84, goal=5, results=results))
        self.assertEqual(combined, summary)
        self.assertEqual(await run(), original)
        self.assertEqual(self.snapshot(), before)

    async def test_same_star_count_can_win_only_the_original(self):
        await self.call("create_project", project_id="night", template_id="racer",
                        config={"title": "晚潮", "threshold": 0.84, "goal": 5})
        data = await self.call("simulate_project", project_id="night", scenario="all", preview={"goal": 6})
        trial = data["preview"]
        self.assertEqual((data["goal"], trial["goal"]), (5, 6))
        self.assertEqual(data["results"]["mixed"], dict(stars=5, completed=True, completed_at=26))
        self.assertEqual(trial["results"]["mixed"], dict(stars=5, completed=False, completed_at=None))
        self.assertTrue(trial["results"]["steady"]["completed"])

    async def test_game_preview_boundaries_and_invalid_changes(self):
        await self.call("create_project", project_id="track", template_id="racer", config={"goal": 6})
        before = self.snapshot()
        for change, goal in (({"threshold": 0}, 6), ({"threshold": 1, "goal": 20}, 20), ({"goal": 1}, 1)):
            reply = await self.call("simulate_project", project_id="track", preview=change)
            self.assertEqual(reply["preview"]["goal"], goal)
            self.assertEqual(reply["preview"]["threshold"], change.get("threshold", 0.6))
        for change in (None, [], "bad", {"palette": "sunset"}, {"threshold": True}, {"goal": False},
                       {"threshold": -0.01}, {"threshold": 1.01}, {"threshold": "0.84"},
                       {"goal": 0}, {"goal": 21}, {"goal": 1.5}, {"goal": None}):
            with self.subTest(change=change):
                reply = await self.call("simulate_project", project_id="track", preview=change, error=True)
                self.assertEqual(reply["error"]["code"], "invalid_preview")
        self.assertEqual(self.snapshot(), before)

    def assert_frames(self, frames):
        self.assertEqual(len(frames), 36)
        for tick, frame in enumerate(frames, 1):
            self.assertEqual(frame["tick"], tick)
            self.assertIn(frame["state"], ("warming", "ready", "poor_quality", "dropout"))
            self.assertIs(type(frame["valid"]), int)
            self.assertIn(frame["valid"], range(6))
            if frame["state"] == "ready":
                self.assertIn(type(frame["score"]), (int, float))
                self.assertTrue(0 <= frame["score"] <= 1)
            else:
                self.assertIsNone(frame.get("score"))

    async def test_rejected_arguments_leave_no_files(self):
        before = self.snapshot()
        for arguments in (
            {}, {"project_id": "../outside"}, {"project_id": "a" * 41},
            {"project_id": "harbor", "template_id": "unknown"},
            {"project_id": "harbor", "config": {"title": ""}},
            {"project_id": "harbor", "config": {"threshold": 1.1}},
            {"project_id": "harbor", "config": {"goal": 0}},
        ):
            with self.subTest(arguments=arguments):
                await self.call("create_project", error=True, **arguments)
                self.assertEqual(self.snapshot(), before)
        await self.call("validate_project", project_id="missing", error=True)
        await self.call("simulate_project", project_id="missing", error=True)
        self.assertEqual(self.snapshot(), before)

    async def test_defaults_duplicate_and_damaged_project(self):
        await self.call("create_project", project_id="demo")
        before = self.snapshot()
        run = await self.call("simulate_project", project_id="demo")
        self.assertEqual(run, await self.call("simulate_project", project_id="demo", scenario="mixed"))
        self.assertNotIn("results", run)
        self.assert_frames(run["frames"])
        await self.call("simulate_project", project_id="demo", scenario="unknown", error=True)
        await self.call("create_project", project_id="demo", config={"title": "重名"}, error=True)
        self.assertEqual(self.snapshot(), before)

        (self.root / "demo" / "index.html").write_bytes(b"<html>incomplete")
        damaged = self.snapshot()
        # A broken project may be reported as a tool error or a negative validation result.
        checked = await self.call("validate_project", project_id="demo", error=None)
        if checked.get("ok"):
            self.assertIs(checked["valid"], False)
        await self.call("simulate_project", project_id="demo", scenario="all", error=True)
        self.assertEqual(self.snapshot(), damaged)


if __name__ == "__main__":
    unittest.main()
