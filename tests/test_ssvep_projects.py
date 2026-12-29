# SPDX-License-Identifier: Apache-2.0
"""Public generator integration, including the Windows redirected-output case."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN))
import server
import ssvep_projects


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "我的 作品"
        self.folder = self.root / "book"

    def call(self, name, *, error=None, **kwargs):
        result = server.call_tool(self.root, name, {"project_id": "book", **kwargs})
        content = result["structuredContent"]
        self.assertEqual(result["isError"], error is not None, content)
        self.assertEqual(json.loads(result["content"][0]["text"]), content)
        if error:
            self.assertEqual(content["error"]["code"], error, content)
        return content

    def test_presets_emit_standalone_sources_only(self):
        found = server.call_tool(self.root, "list_templates", {})["structuredContent"]
        self.assertEqual(found["ssvep"]["presets"], ["grid", "reader"])
        self.assertFalse(self.root.exists())
        result = self.call("create_ssvep_project", config={"sample_rate_hz": 500})
        self.assertEqual(result["entry"], "book/main.py")
        self.assertEqual(result["parameters"]["sample_rate_hz"], 500)
        self.assertEqual({p.name for p in self.folder.iterdir()}, {
            "README.md", "LICENSE", "NOTICE", "requirements-live.txt", "config.json",
            "controls.py", "main.py", "experiment.py", "selftest.py", "mynur_signal.py", "ssvep",
        })
        old = {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}
        self.call("create_ssvep_project", error="already_exists", preset="reader")
        self.assertEqual(old, {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()})
        self.assertTrue(self.call("validate_ssvep_project")["valid"])
        self.assertEqual([v["command"] for v in self.call("simulate_ssvep_project")["actions"]],
                         ["left", "right", "up", "down"])

    def test_workflow_with_and_without_labels_is_read_only(self):
        self.call("create_ssvep_project", preset="reader")
        old = {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}
        for scenario, commands in (("sequence", ["previous", "next"]), ("idle", []),
                                   ("dropout", ["previous", "next"]), ("ambiguous", [])):
            demo = self.call("simulate_ssvep_project", scenario=scenario)
            self.assertFalse(demo["device_checked"])
            self.assertEqual(demo["origin"], "synthetic")
            self.assertEqual([step["command"] for step in demo["actions"]], commands)
            self.assertEqual(demo["steps"], sum(demo["states"].values()))
        result = self.call("rehearse_experiment")
        self.assertEqual((result["runs"], result["trials"]), (3, 6))
        self.assertEqual(result["mapping_diagnostic"],
                         dict(matches=6, total=6, abstentions=0, agreement=1.0))
        self.assertTrue(result["validation"]["passed"] and result["fit"])
        self.assertFalse(result["model_saved"] or result["device_checked"])
        plain = self.call("rehearse_experiment", markers=False)
        self.assertFalse(plain["fit"])
        self.assertIsNone(plain["validation"])
        self.assertNotIn("mapping_diagnostic", plain)
        self.assertEqual(old, {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()})

    def test_preview_recovers_low_margin_without_changing_reader(self):
        self.call("create_ssvep_project", preset="reader", config={"min_score": 0.5, "min_margin": 0.0001})
        (self.folder / "controls.py").write_bytes(
            b"from pathlib import Path\nPath(__file__).with_name('ran').touch()\n"
        )

        def snapshot():
            return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.root.rglob("*") if p.is_file()}

        before = snapshot()
        for scenario in ("all", "ambiguous"):
            with self.subTest(scenario=scenario):
                base = self.call("simulate_ssvep_project", scenario=scenario)
                self.assertNotIn("preview", base)
                self.assertEqual(self.call("simulate_ssvep_project", scenario=scenario, preview={}), base)
                result = self.call("simulate_ssvep_project", scenario=scenario, preview={"min_margin": 0.1})
                trial = result.pop("preview")
                self.assertEqual(result, base)
                self.assertEqual(result["controller"], "custom")
                self.assertFalse(result["controller_executed"])
                self.assertEqual((trial["min_score"], trial["min_margin"]), (0.5, 0.1))
                for key in ("origin", "scenario", "device_checked"):
                    self.assertEqual(trial[key], base[key])
                if scenario == "all":
                    self.assertFalse(base["assessment"]["passed"])
                    self.assertEqual(base["assessment"]["scenarios"]["ambiguous"]["commands"], ["next"])
                    self.assertTrue(trial["assessment"]["passed"])
                else:
                    self.assertEqual(base["actions"], [{"step": 6, "command": "next"}])
                    self.assertEqual(trial["actions"], [])
                    self.assertEqual(trial["steps"], base["steps"])
                    self.assertEqual(trial["states"], {"warming": 3, "uncertain": 3})
        self.assertEqual(snapshot(), before)

    def test_preview_only_accepts_two_numeric_thresholds(self):
        self.call("create_ssvep_project", config={"min_margin": 0.2})
        for change in (None, [], {"min_score": 1, "confirm_windows": 1}, {"min_margin": "0.1"},
                       {"min_score": True}, {"min_margin": False}, {"min_score": 0}, {"min_margin": 0},
                       {"min_score": 1.01}, {"min_margin": -0.01}):
            with self.subTest(change=change):
                self.call("simulate_ssvep_project", preview=change, error="invalid_preview")
        result = self.call("simulate_ssvep_project", preview={"min_score": 1})
        self.assertEqual(result["preview"]["min_margin"], 0.2)
        self.assertEqual(result["preview"]["actions"], [])
        self.assertEqual(len(result["actions"]), 4)
        both = self.call("simulate_ssvep_project", preview={"min_score": 0.5, "min_margin": 1})["preview"]
        self.assertEqual((both["min_score"], both["min_margin"], both["actions"]), (0.5, 1, []))

    def test_reader_accepts_explicit_commands_without_overriding_the_adapter(self):
        schema = next(t["inputSchema"] for t in server.SSVEP_TOOLS if t["name"] == "create_ssvep_project")
        self.assertIn("adapter", schema["properties"]["config"]["if"]["required"])
        options = {"commands": ["previous", "next"], "frequencies_hz": [12, 10]}
        data = self.call("create_ssvep_project", preset="reader", config=options)
        self.assertEqual(data["parameters"]["adapter"], "console")
        self.assertEqual(data["parameters"]["frequencies_hz"], [12, 10])

    def test_only_installed_entry_points_omit_the_starter_hint(self):
        self.call("create_ssvep_project")
        for filename in ("main.py", "experiment.py", "selftest.py"):
            with self.subTest(filename=filename):
                path = self.folder / filename
                original = path.read_bytes()
                template = (PLUGIN / "starter" / filename).read_bytes().replace(b"\r\n", b"\n")
                self.assertIn(b"python create_ssvep.py compass", template)
                self.assertNotIn(b"# BEGIN starter only", original)
                path.write_bytes(template)
                self.call("validate_ssvep_project", error="core_changed")
                self.call("simulate_ssvep_project", error="core_changed")
                self.assertEqual(path.read_bytes(), template)
                path.write_bytes(original)
        self.assertTrue(self.call("validate_ssvep_project")["valid"])

    def test_malformed_starter_block_fails_before_creation(self):
        read = ssvep_projects._read_regular
        main = PLUGIN / "starter" / "main.py"
        source = main.read_bytes().replace(b"\r\n", b"\n")
        start, end = b"    # BEGIN starter only\n", b"    # END starter only\n"
        for broken in (source.replace(start, b""), source.replace(end, b""),
                       source + start, end + source, end + start + b"pass\n"):
            def damaged(path, *args, **kwargs):
                return broken if path == main else read(path, *args, **kwargs)

            with patch.object(ssvep_projects, "_read_regular", damaged):
                self.call("create_ssvep_project", error="template_unavailable")
                self.assertFalse(self.root.exists())

    def test_interim_project_guidance_and_copy_leave_a_custom_controller_alone(self):
        self.call("create_ssvep_project", preset="reader", config={"sample_rate_hz": 500})
        (self.folder / "controls.py").write_bytes(b"raise RuntimeError('never run the local controller')\n")
        entry = self.folder / "main.py"
        entry.write_bytes(entry.read_bytes() + b"# earlier entry\n")
        original = {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}
        core = {name: original[self.folder / name] for name in ssvep_projects._CORE}
        fingerprint = ssvep_projects._fingerprint(core)
        with patch.dict(ssvep_projects._PRIOR_CORES, {fingerprint: ssvep_projects._INTERIM_TEMPLATE}):
            checked = self.call("validate_ssvep_project")
            self.assertEqual(checked["controller"], "custom")
            self.assertIn("过渡版项目", checked["notice"])
            self.assertIn("另建副本", checked["notice"])
        self.call("validate_ssvep_project", error="core_changed")
        subprocess.run([sys.executable, "-IBS", PLUGIN / "create_ssvep.py", "book_copy", "--preset", "reader",
                        "--config", self.folder / "config.json", "--output-root", self.root],
                       cwd=self.base, capture_output=True, timeout=15, check=True)
        copy = self.root / "book_copy"
        self.assertEqual((copy / "config.json").read_bytes(), original[self.folder / "config.json"])
        self.assertEqual((copy / "controls.py").read_bytes(),
                         (PLUGIN / "examples/reader/controls.py").read_bytes().replace(b"\r\n", b"\n"))
        self.assertEqual(original, {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()})

    def test_cli_config_errors_are_private_and_repairable(self):
        source = self.base / "private-config.json"
        cmd = [sys.executable, "-IBS", PLUGIN / "create_ssvep.py", "book", "--preset", "reader",
               "--config", source, "--output-root", self.root]
        # Python versions differ in how they locate a trailing comma.
        broken = b'{\r\n  "channels":["private-value"],\r\n}'
        with self.assertRaises(json.JSONDecodeError) as caught:
            json.loads(broken)
        pos = caught.exception
        deep = b'[' * 4000 + b']' * 4000
        try:
            json.loads(deep)
        except RecursionError:
            depth_hint = "嵌套过深"
        else:
            depth_hint = "JSON 对象"
        for data, hint in [
            (broken, f"第 {pos.lineno} 行第 {pos.colno} 列"),
            (b'{"channels":["private-value"],"channels":[]}', "channels 重复"),
            (b'{"private-key":1,"private-key":2}', "配置字段 重复"),
            (b'{"min_score":NaN}', "数字必须有限"),
            (deep, depth_hint),
            (b'\xff\xfe{\x00}\x00', "另存为 UTF-8"),
            (b'\xef\xbb\xbf' * 2 + b'{}', "第 1 行第 1 列"),
        ]:
            with self.subTest(hint=hint):
                source.write_bytes(data)
                run = subprocess.run(cmd, cwd=self.base, capture_output=True, encoding="utf-8", timeout=15)
                self.assertEqual((run.returncode, run.stdout), (2, ""))
                self.assertIn(hint, run.stderr)
                for detail in ("private-", str(self.base), "Traceback"):
                    self.assertNotIn(detail, run.stderr)
                self.assertFalse(self.root.exists())

        source.write_bytes('{"channels":["测试甲","测试乙"]}\r\n'.encode("utf-8-sig"))
        subprocess.run(cmd, cwd=self.base, capture_output=True, timeout=15, check=True)
        config = json.loads((self.folder / "config.json").read_bytes())
        self.assertEqual(config["channels"], ["测试甲", "测试乙"])
        self.assertEqual(config["commands"], ["previous", "next"])
        self.assertEqual(config["adapter"], "console")

    def test_grid_copy_preserves_implicit_commands_for_custom_two_target_project(self):
        self.call("create_ssvep_project", preset="reader")
        config = self.folder / "config.json"
        config.write_bytes(b'{"adapter":"console","frequencies_hz":[8,12]}')
        controls = self.folder / "controls.py"
        controls.write_bytes(b"from pathlib import Path\nPath(__file__).with_name('ran').touch()\n")
        original = {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}
        source = self.call("validate_ssvep_project")
        self.assertEqual(source["controller"], "custom")
        self.assertEqual(source["parameters"]["commands"], ["left", "right"])

        # The reader preset supplies previous/next when commands are omitted.
        copy = self.root / "book_copy"
        cmd = [sys.executable, "-IBS", PLUGIN / "create_ssvep.py", copy.name, "--preset", "grid",
               "--config", config, "--output-root", self.root]
        subprocess.run(cmd, cwd=self.base, capture_output=True, timeout=15, check=True)
        fresh = self.call("validate_ssvep_project", project_id=copy.name)
        self.assertEqual(fresh["controller"], "grid")
        self.assertEqual(fresh["parameters"], source["parameters"])

        shutil.copyfile(controls, copy / "controls.py")
        migrated = self.call("validate_ssvep_project", project_id=copy.name)
        self.assertEqual(migrated["controller"], "custom")
        self.assertEqual(migrated["parameters"], source["parameters"])
        self.assertFalse(migrated["controller_executed"])
        subprocess.run([sys.executable, "-IBS", "selftest.py"], cwd=copy,
                       capture_output=True, timeout=15, check=True)
        retry = subprocess.run(cmd, cwd=self.base, capture_output=True, timeout=15)
        self.assertEqual(retry.returncode, 2)
        self.assertEqual((copy / "controls.py").read_bytes(), original[controls])
        self.assertFalse((copy / "ran").exists())
        self.assertEqual(original, {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()})

    def test_legacy_templates_must_match_as_a_whole_and_never_run(self):
        created = self.call("create_ssvep_project")
        self.assertEqual(created["template_version"], ssvep_projects.VERSION)
        core = {name: (self.folder / name).read_bytes() for name in ssvep_projects._CORE}
        main = self.folder / "main.py"
        core["main.py"] = b"raise RuntimeError('never run')\n"
        core["experiment.py"] += b"# prior template\n"
        prior = {ssvep_projects._fingerprint(core): "0.0.1"}
        main.write_bytes(core["main.py"].replace(b"\n", b"\r\n"))
        with patch.dict(ssvep_projects._PRIOR_CORES, prior, clear=True):
            self.call("simulate_ssvep_project", error="core_changed")
            (self.folder / "experiment.py").write_bytes(core["experiment.py"])
            (self.folder / "controls.py").write_bytes(b"raise RuntimeError('custom')\n")
            for name in ("validate_ssvep_project", "simulate_ssvep_project", "rehearse_experiment"):
                result = self.call(name)
                self.assertEqual(result["template_version"], "0.0.1")
                self.assertEqual(result["controller"], "custom")
                self.assertIn("controls.py", result["notice"])
                self.assertIn("0.0.1", result["notice"])
                if name != "validate_ssvep_project":
                    self.assertEqual(result["simulation_version"], ssvep_projects.VERSION)
                    self.assertIn(ssvep_projects.VERSION, result["notice"])
                else:
                    self.assertNotIn("simulation_version", result)
            self.assertEqual(main.read_bytes(), core["main.py"].replace(b"\n", b"\r\n"))
        self.call("validate_ssvep_project", error="core_changed")

    def test_failed_validation_never_fits(self):
        self.call("create_ssvep_project", config={"min_score": 1})
        with patch("ssvep.training.fit_validated", side_effect=AssertionError("must not fit")):
            result = self.call("rehearse_experiment")
        self.assertFalse(result["validation"]["passed"] or result["fit"])
        self.assertEqual(result["validation"]["abstentions"], result["trials"])

    def test_rehearsal_preview_validates_separate_plans_and_only_fits_the_original(self):
        from ssvep import paradigm, training

        validate_runs = training.validate_runs

        def record(data, config):
            report = validate_runs(data, config)
            validations.append((data, config, report))
            return report

        # 9/12 correct clears the accuracy threshold, but one target has only 1/3 recall.
        for name, saved, trial in (("fail", 0.9885, 0.988), ("pass", 0.988, 0.9885)):
            self.call("create_ssvep_project", project_id=name, config={"min_score": saved, "min_margin": 0.09})
            (self.root / name / "controls.py").write_bytes(b"raise AssertionError('do not execute')\n")
            base = self.call("rehearse_experiment", project_id=name)
            validations = []
            with self.subTest(saved=saved), \
                    patch.object(paradigm, "synthetic_dataset", wraps=paradigm.synthetic_dataset) as make_data, \
                    patch.object(training, "mapping_diagnostic", wraps=training.mapping_diagnostic) as mapping, \
                    patch.object(training, "validate_runs", record), \
                    patch.object(training, "fit_validated", wraps=training.fit_validated) as fit:
                result = self.call("rehearse_experiment", project_id=name, preview={"min_score": trial})
                preview = result.pop("preview")
                self.assertEqual(result, base)
                self.assertFalse(result["controller_executed"])
                self.assertEqual((preview["min_score"], preview["min_margin"]), (trial, 0.09))
                for key in ("origin", "markers", "runs", "trials", "device_checked"):
                    self.assertEqual(preview[key], base[key])
                self.assertFalse(preview["fit"] or preview["model_saved"])
                self.assertEqual((make_data.call_count, mapping.call_count, len(validations)), (2, 2, 2))
                first, second = (item[0] for item in validations)
                self.assertIsNot(first, second)
                self.assertEqual(first["trials"], second["trials"])
                for i, (level, output) in enumerate(((saved, result), (trial, preview))):
                    plan, cfg = make_data.call_args_list[i].args
                    data, checked, report = validations[i]
                    self.assertEqual(cfg["min_score"], level)
                    self.assertEqual(data["plan"], plan)
                    self.assertEqual(plan["config"], cfg)
                    self.assertEqual(checked, cfg)
                    self.assertIs(mapping.call_args_list[i].args[0], data)
                    self.assertEqual(output["mapping_diagnostic"]["matches"], 11 if level == 0.988 else 9)
                    self.assertEqual(output["validation"]["passed"], level == 0.988)
                    self.assertEqual(output["validation"], {k: report[k] for k in output["validation"]})
                if saved == 0.988:
                    fit.assert_called_once_with(*validations[0])
                    self.assertIs(fit.call_args.args[0], first)
                else:
                    fit.assert_not_called()

    def test_rehearsal_rejects_invalid_preview_before_fitting(self):
        self.call("create_ssvep_project", preset="reader")
        for markers in (True, False):
            self.assertEqual(self.call("rehearse_experiment", markers=markers, preview={}),
                             self.call("rehearse_experiment", markers=markers))
        with patch("ssvep.training.fit_validated") as fit:
            for change in (None, [], {"min_margin": 0}, {"min_score": True}, {"confirm_windows": 2}):
                self.call("rehearse_experiment", preview=change, error="invalid_preview")
            for markers, code in ((False, "invalid_preview"), (0, "invalid_markers")):
                self.call("rehearse_experiment", markers=markers, preview={"min_margin": 0.2}, error=code)
            fit.assert_not_called()

    def test_empty_controller_warns_without_changing_synthetic_results(self):
        self.call("create_ssvep_project")
        expected = self.call("simulate_ssvep_project", scenario="all")["assessment"]
        controls = self.folder / "controls.py"
        custom = (b"# coding: latin-1\n# caf\xe9\nfrom pathlib import Path\n"
                  b"Path(__file__).with_name('ran').touch()\nclass Control: pass\n")
        for source in (b"", b" \t\r\n", b"\xef\xbb\xbf\n", custom):
            with self.subTest(source=source):
                controls.write_bytes(source)
                checked = self.call("validate_ssvep_project")
                self.assertTrue(checked["valid"])
                self.assertEqual(checked["scope"], "core_and_config")
                demo = self.call("simulate_ssvep_project", scenario="all")
                self.assertEqual(demo["assessment"], expected)
                for reply in (checked, demo):
                    self.assertEqual(reply["controller"], "custom")
                    self.assertFalse(reply["controller_executed"])
                    self.assertIn("controls.py", reply["notice"])
                    if source == custom:
                        self.assertNotIn("为空", reply["notice"])
                        self.assertIn("未执行或验证", reply["notice"])
                    else:
                        for word in ("为空", "Control", "恢复"):
                            self.assertIn(word, reply["notice"])
                self.assertEqual(controls.read_bytes(), source)
                self.assertFalse((self.folder / "ran").exists())

    def test_validation_does_not_load_controller_or_include_private_identifiers(self):
        self.call("create_ssvep_project")
        (self.folder / "controls.py").write_text('raise RuntimeError("custom-private")\n', encoding="utf-8")
        (self.folder / "config.json").write_text(
            '\ufeff{"channels":["local-private"],"sample_rate_hz":500}', encoding="utf-8")
        (self.folder / "personal-data.txt").write_text("private-data", encoding="utf-8")
        engine = self.folder / "ssvep" / "engine.py"
        engine.write_bytes(engine.read_bytes().replace(b"\n", b"\r\n"))
        for name in ("validate_ssvep_project", "simulate_ssvep_project", "rehearse_experiment"):
            data = self.call(name)
            self.assertEqual(data["controller"], "custom")
            self.assertFalse(data["controller_executed"])
            self.assertEqual(data["channel_count"], 1)
            self.assertNotIn("private", str(data))
            self.assertNotIn(str(self.root), str(data))
            self.assertIn("controls.py", data["notice"])
        engine.write_bytes(engine.read_bytes() + b"\n# custom core\n")
        for name in ("validate_ssvep_project", "simulate_ssvep_project", "rehearse_experiment"):
            self.call(name, error="core_changed")

    def test_bad_input_fails_before_writing(self):
        for kw in ({"config": {"channels": []}}, {"config": {"source_id": "private-value"}},
                   {"config": {"sample_rate_hz": False}}, {"config": {"frequencies_hz": [10, 20]}},
                   {"preset": "reader", "config": {"commands": ["a", "b"]}}):
            error = self.call("create_ssvep_project", error="invalid_config", **kw)
            self.assertNotIn("private-value", str(error))
        self.call("create_ssvep_project", error="invalid_id", project_id="../other")
        self.call("create_ssvep_project", error="invalid_preset", preset="other")
        self.call("create_ssvep_project", error="invalid_arguments", path="data")
        with patch.object(ssvep_projects, "_ROOT", self.base):
            self.call("create_ssvep_project", error="template_unavailable")
        self.assertFalse(self.root.exists())

    def test_missing_root_or_short_name_preserves_not_found_and_does_not_create(self):
        for existing_root in (False, True):
            if existing_root:
                self.root.mkdir()
            result = self.call("validate_ssvep_project", project_id="missing_book", error="not_found")
            message = result["error"]["message"]
            self.assertIn("输出根目录", message)
            self.assertIn("作品短名", message)
            self.assertNotIn("missing_book", message)
            self.assertNotIn(str(self.root), message)
            self.assertEqual(self.root.exists(), existing_root)
            self.assertFalse((self.root / "missing_book").exists())

    def test_web_game_hint_does_not_read_or_modify_the_page(self):
        self.call("create_project", project_id="harbor", config={"title": "private-marker"})
        page = self.root / "harbor" / "index.html"
        original = page.read_bytes()
        with patch.object(ssvep_projects, "_read_regular") as read:
            result = self.call("validate_ssvep_project", project_id="harbor", error="incomplete_project")
            read.assert_not_called()
        message = result["error"]["message"]
        for hint in ("输出根目录", "作品短名", "index.html", "validate_project"):
            self.assertIn(hint, message)
        for private in (str(self.root), "harbor", "private-marker"):
            self.assertNotIn(private, message)
        self.assertTrue(self.call("validate_project", project_id="harbor")["valid"])
        self.assertEqual(page.read_bytes(), original)

    def test_invalid_stored_configuration_and_missing_core(self):
        self.call("create_ssvep_project")
        self.call("simulate_ssvep_project", scenario="live", error="invalid_scenario")
        self.call("rehearse_experiment", markers=1, error="invalid_markers")
        cfg = self.folder / "config.json"
        for raw in (b'{"step_s":1,"step_s":1}', b'{"min_margin":NaN}', b'\xff',
                    b'\xef\xbb\xbf\xef\xbb\xbf{}'):
            cfg.write_bytes(raw)
            self.call("validate_ssvep_project", error="invalid_config")
        cfg.write_bytes(b"{}")
        (self.folder / "main.py").unlink()
        self.call("validate_ssvep_project", error="incomplete_project")

    def test_standalone_copy_and_redirected_utf8(self):
        env = dict(os.environ, PYTHONIOENCODING="cp1252", PYTHONUTF8="0")
        for script, name, entry in (("create.py", "game", "index.html"),
                                    ("create_ssvep.py", "book", "main.py")):
            cmd = [sys.executable, "-B", str(PLUGIN / script), name, "--output-root", str(self.root)]
            proc = subprocess.run(cmd, cwd=self.base, env=env, capture_output=True, timeout=10)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.decode("utf-8").strip(), str(self.root / name / entry))
            again = subprocess.run(cmd, cwd=self.base, env=env, capture_output=True, timeout=10)
            self.assertEqual(again.returncode, 2)
            self.assertIn("已存在", again.stderr.decode("utf-8"))
        moved = self.base / "移动 之后"
        shutil.move(str(self.folder), moved)
        cmd = [sys.executable, "-I", "-S", "-B", str(moved / "main.py"), "--jsonl"]
        proc = subprocess.run(cmd, cwd=self.base, capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        frames = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([f["command"] for f in frames if f["state"] == "active"],
                         ["left", "right", "up", "down"])

    def test_linked_controller_rejected(self):
        self.call("create_ssvep_project")
        target = self.folder / "controls.py"
        target.rename(self.base / "keep.py")
        try:
            os.link(self.base / "keep.py", target)
        except OSError as exc:
            self.skipTest(str(exc))
        self.call("validate_ssvep_project", error="unsafe_file")


if __name__ == "__main__":
    unittest.main()
