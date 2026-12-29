# SPDX-License-Identifier: Apache-2.0
"""Local onboarding must be read-only until a user requests a project."""

from copy import deepcopy
import errno
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unicodedata
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server
import projects


class Setup(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = self.base / "信号 作品"
        self.cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "server.py")]

    def run_cli(self, *options, success=True):
        proc = subprocess.run([*self.cmd, *options], input=b"", cwd=self.base,
                              capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, 0 if success else 2, proc.stderr)
        if success:
            self.assertEqual(proc.stderr, b"")
        else:
            self.assertNotIn(b"Traceback", proc.stderr)
        self.assertFalse(self.root.exists())
        return proc.stdout.decode()

    def test_incomplete_install_reports_how_to_recover_without_local_paths(self):
        folder = self.base / "private-install"
        folder.mkdir()
        for name in ("server.py", "projects.py"):
            (folder / name).write_bytes((ROOT / name).read_bytes())
        for contents in (None, b"invalid python source!"):
            with self.subTest(missing=contents is None):
                if contents is not None:
                    (folder / "signals.py").write_bytes(contents)
                proc = subprocess.run([sys.executable, "-IBS", "-X", "utf8=0",
                                       str(folder / "server.py"), "--check"],
                                      cwd=self.base, input=b"", capture_output=True, timeout=10)
                self.assertNotEqual(proc.returncode, 0)
                self.assertEqual(proc.stdout, b"")
                message = proc.stderr.decode("utf-8")
                self.assertIn("完整解压", message)
                self.assertNotIn("Traceback", message)
                self.assertNotIn("private-install", message)
                self.assertNotIn(str(self.base), message)

    def test_check_uses_temporary_projects_only(self):
        status = self.run_cli("--check")
        self.assertIn("8 tools", status)
        self.assertIn("3 prompts", status)
        self.assertIn("安装自检通过", status)
        self.assertIn("只读试算（preview）", status)
        self.assertNotIn("试算（preview）通过", status)
        detail = self.run_cli("--check", "--report", "text")
        self.assertTrue(detail.startswith(status))
        body = detail[len(status):]
        self.assertIn("试算提高了门槛", body)
        for line in body.splitlines():
            columns = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in line)
            self.assertLessEqual(columns, 60, line)
        self.assertIn("仅试算组的游戏未通关", detail)
        saved, preview = body.split("试算 · 灯塔门槛")
        self.assertIn("依次选中、断流恢复　上一页 → 下一页", saved)
        self.assertIn("空闲、双目标　无命令", saved)
        self.assertIn("全部 4 个场景　无命令", preview)
        self.assertNotIn("上一页", preview)
        self.assertIn("动作自检和按轮验证未通过", detail)
        self.assertIn("符合预期", detail)
        self.assertIn("临时示例", detail)
        self.assertIn("2/4 项通过，未通过的场景为依次选中、断流恢复", detail)
        self.run_cli("--check", "--output-root", str(self.root), success=False)
        self.run_cli("--print-config", "json", "--output-root", "relative", success=False)
        self.assertEqual(list(self.base.iterdir()), [])

    def test_check_rejects_inconsistent_synthetic_results(self):
        # Record one real run, then replay it with one damaged result at a time.
        original = server.call_tool
        replies = {}

        def record(root, name, args):
            reply = original(root, name, args)
            replies[name, args.get("project_id")] = reply
            return reply

        with patch.object(server, "call_tool", record):
            server._check_install()
        game = ("simulate_project", "lighthouse")
        actions = ("simulate_ssvep_project", "reader")
        experiment = ("rehearse_experiment", "reader")
        for case, key, damage in (
            ("missing game scenario", game, lambda r: r["preview"]["results"].pop("dropout")),
            ("missing action scenario", actions, lambda r: r["assessment"]["scenarios"].pop("idle")),
            ("bad scenarios", actions, lambda r: r["assessment"].update(scenarios=[])),
            ("reader command", actions,
             lambda r: r["assessment"]["scenarios"]["sequence"].update(commands=["other", "next"])),
            ("model saved", experiment, lambda r: r["preview"].update(model_saved=True)),
            ("device checked", experiment, lambda r: r.update(device_checked=True)),
            ("all rejected", experiment, lambda r: r["validation"].update(abstentions=r["trials"], accuracy=0)),
        ):
            with self.subTest(case=case):
                def replay(root, name, args):
                    current = (name, args.get("project_id"))
                    reply = deepcopy(replies[current])
                    if current == key:
                        damage(reply["structuredContent"])
                    return reply

                with patch.object(server, "call_tool", replay):
                    with self.assertRaisesRegex(ValueError, "整包.*新目录"):
                        server._check_install()

    def test_only_require_streams_used_by_each_mode(self):
        # Simulate a windowless interpreter without starting a GUI process.
        def missing(stream, *args):
            probe = ("import runpy, sys; setattr(sys, sys.argv.pop(1), None); "
                     "runpy.run_path(sys.argv.pop(1), run_name='__main__')")
            return subprocess.run([sys.executable, "-IBS", "-c", probe, stream, str(ROOT / "server.py"), *args],
                                  cwd=self.base, input=b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n',
                                  capture_output=True, timeout=30)

        serve = ("--output-root", str(self.root))
        for stream, args in (("stdout", ("--check",)), ("stdout", ("--print-config", "json", *serve)),
                             ("stdout", serve), ("stdin", serve)):
            with self.subTest(stream=stream, mode=args[0]):
                proc = missing(stream, *args)
                self.assertEqual((proc.returncode, proc.stdout), (2, b""))
                self.assertIn(b"python.exe", proc.stderr)
                for private in (b"Traceback", str(ROOT).encode(), str(self.base).encode()):
                    self.assertNotIn(private, proc.stderr)

        check = missing("stdin", "--check")
        self.assertEqual(check.returncode, 0, check.stderr)
        self.assertIn(b"8 tools", check.stdout)
        ping = missing("stderr", *serve)
        self.assertEqual(ping.returncode, 0, ping.stderr)
        self.assertEqual(json.loads(ping.stdout), {"jsonrpc": "2.0", "id": 1, "result": {}})
        self.assertFalse(self.root.exists())

    def copy_install(self):
        from tools.build_mcp import FILES

        folder = self.base / "private-install"
        for name in FILES:
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ROOT / name).read_bytes())
        return folder

    def check_repair_hint(self, folder):
        proc = subprocess.run([sys.executable, "-IBS", str(folder / "server.py"), "--check"],
                              cwd=self.base, input=b"", capture_output=True, timeout=30)
        self.assertEqual((proc.returncode, proc.stdout), (2, b""), proc.stderr)
        message = proc.stderr.decode("utf-8")
        for hint in ("整包", "新目录"):
            self.assertIn(hint, message)
        for private in ("Traceback", "private-install", str(self.base)):
            self.assertNotIn(private, message)

    def test_check_rejects_mixed_game_modules_without_local_paths(self):
        folder = self.copy_install()
        # Keep real templates and calculations, varying only the old interface or reply.
        source = (folder / "signals.py").read_text(encoding="utf-8")
        for case, signature, change in (
            ("old signature", "scenario, threshold, goal", "pass"),
            ("no preview", "*args, **kwargs", 'del result["preview"]'),
            ("missing time", "*args, **kwargs", 'del result["preview"]["results"]["mixed"]["completed_at"]'),
        ):
            with self.subTest(case=case):
                override = f"""
original = simulate
def simulate({signature}):
    result = original({signature})
    {change}
    return result
"""
                (folder / "signals.py").write_text(source + override, encoding="utf-8")
                self.check_repair_hint(folder)

    def test_broken_rehearsal_modules_fail_check_and_keep_stdio_alive(self):
        wire = self.tool_requests(("create_ssvep_project", dict(project_id="book", preset="reader")),
                                  ("rehearse_experiment", dict(project_id="book")), ("list_templates", {}))
        for module, change in (("training.py", "def fit_validated("), ("training.py", "del fit_validated"),
                               ("paradigm.py", "def make_plan(config): pass")):
            with self.subTest(change=change):
                folder = self.copy_install()
                with (folder / "ssvep" / module).open("a", encoding="utf-8") as stream:
                    stream.write("\n" + change + "\n")
                self.check_repair_hint(folder)
                with TemporaryDirectory(dir=self.base) as root:
                    proc = subprocess.run([sys.executable, "-IBS", str(folder / "server.py"), "--output-root", root],
                                          cwd=self.base, input=wire, capture_output=True, timeout=10, check=True)
                self.assertEqual(proc.stderr, b"")
                self.assertNotIn(b"private-install", proc.stdout)
                _, created, failed, listing = [json.loads(line)["result"] for line in proc.stdout.splitlines()]
                self.assertFalse(created["isError"])
                self.assertTrue(failed["isError"])
                self.assertEqual(failed["structuredContent"]["error"]["code"], "simulation_unavailable")
                self.assertNotIn(str(self.base), str(failed))
                self.assertFalse(listing["isError"])
                self.assertTrue(listing["structuredContent"]["templates"])

    def test_legacy_ssvep_runner_cannot_report_an_ignored_preview_as_success(self):
        saved = {"ok": True, "assessment": {"passed": True}}
        with patch.object(server, "run_ssvep_tool", return_value=saved):
            args = {"project_id": "reader", "scenario": "all", "preview": {"min_score": 1}}
            reply = server.call_tool(self.root, "simulate_ssvep_project", args)
            self.assertTrue(reply["isError"])
            self.assertEqual(reply["structuredContent"]["error"]["code"], "simulation_unavailable")
            args["preview"] = {}
            self.assertEqual(server.call_tool(self.root, "simulate_ssvep_project", args)["structuredContent"], saved)

    def test_split_paths_and_unknown_options_do_not_echo_arguments(self):
        for args in (["--output-root", str(self.root), "private-fragment"],
                     ["--print-config", "json", "--private-option"], ["--print-config", "private-value"]):
            with self.subTest(args=args):
                proc = subprocess.run([*self.cmd, *args], cwd=self.base, input=b"", capture_output=True, timeout=10)
                self.assertEqual((proc.returncode, proc.stdout), (2, b""))
                self.assertIn(b"--output-root", proc.stderr)
                self.assertNotIn(b"private", proc.stderr)
        self.assertEqual(list(self.base.iterdir()), [])

    @staticmethod
    def tool_requests(*calls):
        requests = [
            dict(id=1, method="initialize", params=dict(protocolVersion=server.PROTOCOL, capabilities={},
                                                       clientInfo=dict(name="test", version="1"))),
            dict(method="notifications/initialized"),
        ]
        for index, (name, arguments) in enumerate(calls, 2):
            requests.append(dict(id=index, method="tools/call", params=dict(name=name, arguments=arguments)))
        return "".join(json.dumps(dict(jsonrpc="2.0", **r)) + "\n" for r in requests).encode()

    def test_unavailable_root_keeps_stdio_discovery_and_project_errors(self):
        blocked = self.base / "private-file"
        blocked.write_bytes(b"original")
        wire = self.tool_requests(("list_templates", {}), ("create_project", dict(project_id="book")))
        for root in ("private-relative", ".", str(blocked), str(self.root / ".." / "private")):
            with self.subTest(root=root):
                self.run_cli("--print-config", "json", "--output-root", root, success=False)
                proc = subprocess.run([*self.cmd, "--output-root", root], cwd=self.base, input=wire,
                                      capture_output=True, timeout=10, check=True)
                self.assertEqual(proc.stderr, b"")
                self.assertNotIn(b"private", proc.stdout)
                hello, listing, create = [json.loads(line)["result"] for line in proc.stdout.splitlines()]
                self.assertIn("tools", hello["capabilities"])
                self.assertFalse(listing["isError"])
                data = listing["structuredContent"]
                self.assertEqual(json.loads(listing["content"][0]["text"]), data)
                self.assertTrue(data["templates"])
                self.assertEqual(data["output_root_error"]["code"], "unsafe_path")
                self.assertIn("Projects/harbor/index.html", data["output_root_error"]["message"])
                self.assertTrue(create["isError"])
                self.assertEqual(create["structuredContent"]["error"]["code"], "unsafe_path")
        self.assertEqual(blocked.read_bytes(), b"original")
        self.assertEqual(list(self.base.iterdir()), [blocked])
        blocked.unlink()
        result = server.call_tool(blocked, "list_templates", {})["structuredContent"]
        self.assertNotIn("output_root_error", result)
        self.assertFalse(blocked.exists())

    @unittest.skipUnless(sys.platform == "win32", "Windows output paths")
    def test_invalid_components_are_rejected_before_access(self):
        names = ("NUL", "prn.txt", "Aux .log", "CON", "CONIN$", "conout$.txt", "COM1",
                 "lpt9.dat", "CoM¹", "LPT²", "COM³.log", "end.", "space ", "bad\x01name",
                 "x" * 256, "🎮" * 128)
        paths = [self.root / name / "child" for name in names]
        paths.extend(self.root / ("bad" + ch + "name") for ch in '<>:"|?*')
        paths.append(Path(r"\\example.invalid\share\folder"))
        with patch.object(projects, "_check_directory", side_effect=AssertionError("unexpected access")):
            for path in paths:
                with self.subTest(path=path):
                    with self.assertRaises(projects.ToolError) as caught:
                        server._configuration("json", path)
                    self.assertEqual(caught.exception.code, "unsafe_path")
                    data = server.call_tool(path, "list_templates", {})["structuredContent"]
                    self.assertEqual(data["output_root_error"]["code"], "unsafe_path")

    @unittest.skipUnless(sys.platform == "win32", "Windows output paths")
    def test_missing_drive_is_not_a_creatable_folder(self):
        drive = Path(self.root.anchor)
        check_directory = projects._check_directory

        def missing_drive(directory):
            if directory == drive:
                raise FileNotFoundError
            check_directory(directory)

        with patch.object(projects, "_check_directory", side_effect=missing_drive) as check, \
                patch.object(Path, "mkdir") as mkdir:
            for flavor in ("codex", "json"):
                with self.assertRaises(projects.ToolError) as caught:
                    server._configuration(flavor, self.root)
                self.assertEqual(caught.exception.code, "unsafe_path")
                check.assert_called_with(drive)
            data = server.call_tool(self.root, "create_project", {"project_id": "test"})["structuredContent"]
            self.assertEqual(data["error"]["code"], "unsafe_path")
            mkdir.assert_not_called()

        # A missing child on a present drive is created only on the first write.
        server._configuration("json", self.root)
        self.assertFalse(self.root.exists())
        data = server.call_tool(self.root, "create_project", {"project_id": "test"})["structuredContent"]
        self.assertTrue(data["ok"], data)
        self.assertTrue((self.root / "test" / "index.html").is_file())

    @unittest.skipUnless(sys.platform == "win32", "Windows output paths")
    def test_bad_leaf_cannot_print_config_or_create_parent(self):
        for parent in (self.base, self.root):
            bad = parent / "private?name"
            for flavor in ("codex", "json"):
                result = subprocess.run([*self.cmd, "--print-config", flavor, "--output-root", str(bad)],
                                        cwd=self.base, capture_output=True, timeout=10)
                self.assertEqual((result.returncode, result.stdout), (2, b""))
                self.assertNotIn(b"private", result.stderr)
                self.assertNotIn(b"Traceback", result.stderr)
            for tool in ("validate_project", "create_project", "validate_ssvep_project", "create_ssvep_project"):
                data = server.call_tool(bad, tool, {"project_id": "test"})["structuredContent"]
                self.assertEqual(data["error"]["code"], "unsafe_path")
                self.assertNotIn("private", data["error"]["message"])
        self.assertFalse(self.root.exists())

    def test_valid_output_names_remain_available(self):
        path = self.root / "com0" / "LPT10" / "auxiliary" / "研究.数据"
        if sys.platform != "win32":
            path /= "aux:trial?"
        self.run_cli("--print-config", "json", "--output-root", str(path))
        for tool in ("create_project", "validate_project"):
            data = server.call_tool(path, tool, {"project_id": "test"})["structuredContent"]
            self.assertTrue(data["ok"], data)

    def test_project_access_advice_distinguishes_reads_and_writes(self):
        for name in ("create_project", "create_ssvep_project", "validate_project",
                     "validate_ssvep_project", "simulate_project", "simulate_ssvep_project", "rehearse_experiment"):
            runner = "run_ssvep_tool" if name in server.SSVEP_NAMES else "run_tool"
            denied = PermissionError(errno.EACCES, "private", str(self.root))
            with self.subTest(name=name), patch.object(server, runner, side_effect=denied):
                reply = server.call_tool(self.root, name, {"project_id": "book"})
                error = reply["structuredContent"]["error"]
                self.assertEqual(error["code"], "io_error")
                self.assertNotIn("private", str(reply))
                if name.startswith("create_"):
                    self.assertIn("写入权限", error["message"])
                    self.assertIn("write access", error["message"])
                else:
                    self.assertIn("读取权限", error["message"])
                    self.assertIn("read access", error["message"])
                    self.assertNotIn("输出目录", error["message"])
        locked = PermissionError(errno.EACCES, "private")
        locked.winerror = 32
        with patch.object(server, "run_tool", side_effect=locked):
            result = server.call_tool(self.root, "validate_project", {"project_id": "book"})
            self.assertIn("占用", result["structuredContent"]["error"]["message"])
        self.assertFalse(self.root.exists())

    def test_configuration_does_not_report_os_paths(self):
        with patch.object(projects, "_check_root", side_effect=PermissionError("private-path")):
            with self.assertRaises(projects.ToolError) as caught:
                server._configuration("codex", self.root)
            data = server.call_tool(self.root, "list_templates", {})["structuredContent"]
            self.assertEqual(data["output_root_error"]["code"], "io_error")
            self.assertNotIn("private-path", str(data))
        self.assertEqual(caught.exception.code, "io_error")
        self.assertNotIn("private-path", str(caught.exception))

    def test_generated_client_configs_match_and_launch(self):
        args = ("--output-root", str(self.root))
        cfg = self.run_cli("--print-config", "json", *args)
        entry = json.loads(cfg)["mcpServers"]["mynur"]
        self.assertEqual([entry["command"], *entry["args"]], [*self.cmd, *args])
        toml = self.run_cli("--print-config", "codex", *args)
        if sys.version_info >= (3, 11):
            import tomllib

            self.assertEqual(tomllib.loads(toml)["mcp_servers"]["mynur"], entry)
        else:
            self.assertTrue(toml.startswith("[mcp_servers.mynur]\n"))
        proc = subprocess.run([entry["command"], *entry["args"]], cwd=self.base,
                              input=b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n',
                              capture_output=True, timeout=10, check=True)
        self.assertEqual(json.loads(proc.stdout), {"jsonrpc": "2.0", "id": 1, "result": {}})
        self.assertEqual(list(self.base.iterdir()), [])

    def test_mixed_six_star_guidance_matches_one_read_only_preview(self):
        def call(name, **options):
            result = server.call_tool(self.root, name, {"project_id": "harbor", **options})
            self.assertFalse(result["isError"])
            return result["structuredContent"]

        game = call("create_project", template_id="lighthouse", config={"threshold": 0.6, "goal": 5})
        entry = self.root / game["entry"]
        saved = entry.read_bytes()
        call("validate_project")
        trial = call("simulate_project", scenario="mixed", preview={"goal": 6, "threshold": 0.83})
        scores = sorted(f["score"] for f in trial["frames"] if f["score"] is not None)
        self.assertEqual(scores[-6], 0.834)
        self.assertEqual(sum(score >= 0.84 for score in scores), 5)
        self.assertEqual((trial["stars"], trial["completed_at"]), (5, 22))
        self.assertEqual((trial["preview"]["stars"], trial["preview"]["completed_at"]), (6, 26))
        self.assertEqual(entry.read_bytes(), saved)

    def test_prompt_catalogue_requires_ready_session_and_never_writes(self):
        session = server.Session(self.root)

        def send(method, **params):
            return session.handle(dict(id=1, jsonrpc="2.0", method=method, params=params))

        self.assertEqual(send("prompts/list")["error"]["code"], -32002)
        hello = send("initialize", clientInfo=dict(name="check", version="1"),
                     protocolVersion=server.PROTOCOL, capabilities={})["result"]
        self.assertEqual(hello["capabilities"]["prompts"], {"listChanged": False})
        self.assertIn("scenario=all", hello["instructions"][:512])
        self.assertIn("synthetic", hello["instructions"][:512])
        self.assertIn("original settings", hello["instructions"])
        self.assertIn("confirm the project", hello["instructions"])
        for hint in ("writes files", "project_id", "confirm one with the user", "config.title", "skip creation"):
            self.assertIn(hint, hello["instructions"])
        self.assertIsNone(session.handle(dict(jsonrpc="2.0", method="notifications/initialized")))
        descriptions = {tool["name"]: tool["description"] for tool in send("tools/list")["result"]["tools"]}
        for hint in ("无需设备", "local_prerequisites", "另行"):
            self.assertIn(hint, descriptions["rehearse_experiment"])
        actual = send("prompts/list")["result"]["prompts"]
        self.assertEqual([p["name"] for p in actual], ["mynur_reader", "mynur_game", "mynur_experiment"])
        for prompt in actual:
            self.assertEqual(prompt["arguments"], [])
            response = send("prompts/get", name=prompt["name"])["result"]
            self.assertEqual(response, send("prompts/get", name=prompt["name"], arguments={})["result"])
            self.assertEqual(response["description"], prompt["description"])
            short = prompt["description"][:24].lower()
            self.assertIn("新建", short)
            labels = {"mynur_reader": "page turner", "mynur_game": "game", "mynur_experiment": "experiment"}
            self.assertIn(labels[prompt["name"]], short)
            message, = response["messages"]
            self.assertEqual(message["role"], "user")
            self.assertEqual(message["content"]["type"], "text")
            text = message["content"]["text"]
            for hint in ("新建", "核对", "合成", "原作", "只读试算", "scenario=all", "preview"):
                self.assertIn(hint, text)
            if prompt["name"] == "mynur_reader":
                for hint in ("断流", "恢复后", "不要运行控制端", "python selftest.py"):
                    self.assertIn(hint, text)
            elif prompt["name"] == "mynur_game":
                for hint in ("60%", "85%", "还差几星", "index.html"):
                    self.assertIn(hint, text)
            else:
                for hint in ("自检", "带标记", "按轮验证", "拒判", "最终模型"):
                    self.assertIn(hint, text)
        for invalid in [{"name": []}, {}, {"name": ""}, {"name": "unknown"}, {"name": "mynur_reader", "arguments": None},
                        {"name": "mynur_reader", "arguments": {"project_id": "unexpected"}}]:
            self.assertEqual(send("prompts/get", **invalid)["error"]["code"], -32602)
        self.assertEqual(send("prompts/list", cursor="other")["error"]["code"], -32602)
        self.assertEqual(list(self.base.iterdir()), [])

    def test_call_success_is_distinct_from_assessment_success(self):
        def call(tool, **arguments):
            result = server.call_tool(self.root, tool, {"project_id": "book", **arguments})
            self.assertFalse(result["isError"])
            return result["structuredContent"]

        call("create_ssvep_project", preset="reader",
             config={"channels": ["local_channel_only"], "min_score": 1})
        folder = self.root / "book"
        (folder / "controls.py").write_text("raise SystemExit('never run this')\n", encoding="utf-8")
        self.assertTrue(call("validate_ssvep_project")["valid"])
        report = call("simulate_ssvep_project", scenario="all")
        self.assertNotIn("local_channel_only", json.dumps(report))
        self.assertTrue(report["ok"])
        self.assertFalse(report["controller_executed"])
        self.assertFalse(report["device_checked"])
        self.assertEqual(report["controller"], "custom")
        assessment = report["assessment"]
        self.assertTrue(assessment["synthetic"])
        self.assertFalse(assessment["passed"])
        sequence = assessment["scenarios"]["sequence"]
        self.assertEqual(sequence["expected"], ["previous", "next"])
        self.assertEqual(sequence["commands"], [])
        self.assertTrue(sequence["issues"])


if __name__ == "__main__":
    unittest.main()
