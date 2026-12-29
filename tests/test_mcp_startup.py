# SPDX-License-Identifier: Apache-2.0
"""Local onboarding must be read-only until a user requests a project."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server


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

    def test_check_uses_temporary_projects_only(self):
        status = self.run_cli("--check")
        self.assertIn("8 tools", status)
        self.assertIn("3 prompts", status)
        self.run_cli("--check", "--output-root", str(self.root), success=False)
        self.run_cli("--print-config", "json", "--output-root", "relative", success=False)
        self.assertEqual(list(self.base.iterdir()), [])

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
        self.assertIsNone(session.handle(dict(jsonrpc="2.0", method="notifications/initialized")))
        actual = send("prompts/list")["result"]["prompts"]
        self.assertEqual([p["name"] for p in actual], ["mynur_reader", "mynur_game", "mynur_experiment"])
        for prompt in actual:
            self.assertEqual(prompt["arguments"], [])
            response = send("prompts/get", name=prompt["name"])["result"]
            message, = response["messages"]
            self.assertEqual(message["role"], "user")
            self.assertEqual(message["content"]["type"], "text")
            self.assertTrue(message["content"]["text"].strip())
        for invalid in [{"name": []}, {}, {"name": "unknown"}, {"name": "mynur_reader", "arguments": None},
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
