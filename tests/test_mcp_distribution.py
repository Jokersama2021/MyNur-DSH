# SPDX-License-Identifier: Apache-2.0
"""Build and run the standalone MCP archive offline in an unrelated directory."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "LICENSE", "NOTICE", "README.md", "mynur_signal.py", "projects.py", "requirements-live.txt",
    "server.py", "signals.py", "ssvep_projects.py", "create.py", "create_ssvep.py",
    "templates/lighthouse.html", "templates/racer.html",
    "examples/reader/config.json", "examples/reader/controls.py",
    "starter/README.md", "starter/controls.py", "starter/experiment.py", "starter/main.py", "starter/selftest.py",
    *(f"ssvep/{module}.py" for module in ("__init__", "collection", "decision", "engine", "live",
                                         "paradigm", "preflight", "settings", "synthetic", "training")),
}
TOOLS = {"list_templates", "create_project", "validate_project", "simulate_project",
         "create_ssvep_project", "validate_ssvep_project", "simulate_ssvep_project", "rehearse_experiment"}


class MCPDistributionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.source = self.base / "公开 源码"
        self.output = self.base / "构建 输出"
        self.members = {name: "docs/mcp.md" if name == "README.md" else name for name in EXPECTED}
        for name in [*self.members.values(), "package.json", "tools/build_mcp.py"]:
            target = self.source / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        self.version = json.loads((self.source / "package.json").read_bytes())["version"]
        self.filename = f"MyNur-MCP-{self.version}.zip"
        for name in ("README.md", ".git/HEAD", "index.js", "ssvep/local.py", "templates/draft.html",
                     "starter/history.json", "examples/reader/extra.py"):
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"not for distribution")

    def build(self, output=None, *, fail=False):
        output = output or self.output
        proc = subprocess.run(
            [sys.executable, "-I", "-B", "-S", "-X", "utf8", str(self.source / "tools/build_mcp.py"), str(output)],
            cwd=self.base, capture_output=True, timeout=15,
        )
        if fail:
            self.assertNotEqual(proc.returncode, 0)
            self.assertNotIn(b"Traceback", proc.stderr)
        else:
            self.assertEqual(proc.returncode, 0, proc.stderr)
        return output / self.filename

    def test_exact_sources_and_reproducible_archive(self):
        original = self.build()
        with ZipFile(original) as bundle:
            self.assertEqual(bundle.namelist(), sorted(EXPECTED))
            for info in bundle.infolist():
                source = ROOT / self.members[info.filename]
                self.assertEqual(bundle.read(info), source.read_bytes().replace(b"\r\n", b"\n"), info.filename)
                self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(info.external_attr >> 16, 0o100644)
        for relative in self.members.values():
            path = self.source / relative
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.assertEqual(self.build(self.base / "第二次").read_bytes(), original.read_bytes())

    def test_version_and_exclusive_output(self):
        self.output.mkdir()
        manifest = self.source / "package.json"
        manifest.write_text('{"version":"1.2.3"}', encoding="utf-8")
        self.filename = "MyNur-MCP-1.2.3.zip"
        path = self.build()
        path.write_bytes(b"keep the existing artifact")
        self.build(fail=True)
        self.assertEqual(path.read_bytes(), b"keep the existing artifact")
        manifest.write_text('{"version":"../../invalid"}', encoding="utf-8")
        self.build(fail=True)
        self.assertEqual(list(self.output.iterdir()), [path])

    def test_missing_input_leaves_no_partial_archive(self):
        (self.source / "templates/racer.html").unlink()
        self.assertFalse(self.build(fail=True).exists())

    def test_template_misclick_leads_to_runnable_offline_projects(self):
        folder = self.base / "本机 插件 (2)"
        with ZipFile(self.build()) as bundle:
            bundle.extractall(folder)
        shutil.rmtree(self.source)
        project_root = self.base / "我的 作品"

        def launch(script, *args, code=0):
            result = subprocess.run([sys.executable, "-IBS", str(script), *args], cwd=script.parent,
                                    capture_output=True, timeout=20)
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)
            return result

        template = folder / "starter"
        for script, args, code in [
            ("selftest.py", [], 1), ("selftest.py", ["--json"], 1), ("main.py", [], 2),
            ("main.py", ["--live", "private-example-id"], 2),
            ("experiment.py", ["plan", "--out", "plan.json"], 2),
        ]:
            with self.subTest(script=script, args=args):
                run = launch(template / script, *args, code=code)
                if "--json" in args:
                    data = json.loads(run.stdout)
                    self.assertIs(data["passed"], False)
                    self.assertFalse(data["scenarios"])
                    self.assertEqual(run.stderr, b"")
                    note = data["error"]
                else:
                    self.assertEqual(run.stdout, b"")
                    note = run.stderr.decode("utf-8")
                self.assertIn("config.json", note)
                self.assertIn("python create_ssvep.py compass", note)
                self.assertNotIn("private-example-id", note)
                self.assertNotIn(str(folder), note)
        self.assertFalse((template / "plan.json").exists())

        for name, args, commands in [("compass", [], ["left", "right", "up", "down"]),
                                     ("book", ["--preset", "reader"], ["previous", "next"])]:
            run = launch(folder / "create_ssvep.py", name, *args, "--output-root", project_root)
            entry = Path(run.stdout.decode("utf-8").strip())
            self.assertEqual(entry, project_root / name / "main.py")
            self.assertTrue((entry.parent / "config.json").is_file())
            self.assertTrue((entry.parent / "ssvep").is_dir())
            report = json.loads(launch(entry.with_name("selftest.py"), "--json").stdout)
            self.assertIs(report["passed"], True)
            self.assertEqual(report["scenarios"]["sequence"]["commands"], commands)
            self.assertIn(" → ".join(commands), launch(entry).stdout.decode("utf-8"))

        game = launch(folder / "create.py", "harbor", "--output-root", project_root)
        page = Path(game.stdout.decode("utf-8").strip())
        self.assertEqual(page, project_root / "harbor" / "index.html")
        original = page.read_bytes()
        self.assertIn(b'"project_id":"harbor"', original)
        launch(folder / "create.py", "harbor", "--output-root", project_root, code=2)
        self.assertEqual(page.read_bytes(), original)

    def test_extracted_check_reports_saved_and_preview_without_writing_projects(self):
        folder = self.base / "private-install"
        cwd = self.base / "private-cwd"
        cwd.mkdir()
        with ZipFile(self.build()) as bundle:
            bundle.extractall(folder)

        def report(*args, code=0):
            proc = subprocess.run([sys.executable, "-IBS", "-X", "utf8=0", folder / "server.py", *args],
                                  cwd=cwd, input=b"", capture_output=True, timeout=30)
            self.assertEqual(proc.returncode, code, proc.stderr)
            for marker in (b"private-", b"mynur-check-", self.base.name.encode()):
                self.assertNotIn(marker, proc.stdout + proc.stderr)
            self.assertNotIn(b"Traceback", proc.stderr)
            self.assertEqual(list(cwd.iterdir()), [])
            if not code:
                self.assertEqual(proc.stderr, b"")
            return proc.stdout.decode("utf-8")

        self.assertEqual(report("--report", "json", code=2), "")
        text = report("--check", "--report", "text")
        for hint in ("8 tools", "原作", "试算", "拒判"):
            self.assertIn(hint, text)
        data = json.loads(report("--check", "--report", "json"))
        self.assertIs(data["ok"], True)
        self.assertEqual(data["origin"], "synthetic")
        self.assertIs(data["device_checked"], False)
        self.assertIs(data["model_saved"], False)
        for key, names in (("tools", TOOLS), ("prompts", ["mynur_reader", "mynur_game", "mynur_experiment"])):
            self.assertIsInstance(data[key], list)
            self.assertCountEqual(data[key], names)
        for key, fields, expected in (
            ("game", ("stars", "completed_at"), [(5, 22), (4, None)]),
            ("actions", ("passed",), [(True,), (False,)]),
            ("experiment", ("accuracy", "fit", "abstentions"), [(1, True, 0), (0, False, 6)]),
        ):
            pair = data["comparisons"][key]
            actual = [tuple(pair[side][field] for field in fields) for side in ("saved", "preview")]
            self.assertEqual(actual, expected, key)

    @unittest.skipUnless(sys.platform == "win32", "Windows directory junctions")
    def test_reject_junction_input_and_output_parent(self):
        try:
            from _winapi import CreateJunction
        except ImportError:
            self.skipTest("Windows junction API unavailable")

        path = self.source / "ssvep"
        actual = path.rename(self.base / "input")
        try:
            original = {p: p.read_bytes() for p in actual.rglob("*") if p.is_file()}
            CreateJunction(str(actual), str(path))
            try:
                self.assertTrue(path.samefile(actual))
                self.assertFalse(self.build(fail=True).exists())
                self.assertEqual({p: p.read_bytes() for p in actual.rglob("*") if p.is_file()}, original)
            finally:
                path.rmdir()  # Remove the junction, never its contents.
        finally:
            actual.rename(path)

        target = self.base / "target"
        target.mkdir()
        CreateJunction(str(target), str(self.output))
        self.addCleanup(self.output.rmdir)
        self.assertTrue(self.output.samefile(target))
        self.build(self.output / "nested", fail=True)
        self.assertEqual(list(target.iterdir()), [])

    def test_reject_linked_files_directories_and_destination(self):
        def link(path, target):
            try:
                path.symlink_to(target, target_is_directory=target.is_dir())
            except (NotImplementedError, PermissionError) as exc:
                self.skipTest(f"Symlink creation unavailable: {exc}")
            except OSError as exc:
                if getattr(exc, "winerror", None) != 1314:
                    raise
                self.skipTest("Windows did not grant permission to create symbolic links")

        for name in ("server.py", "package.json", "docs/mcp.md", "ssvep", "examples/reader"):
            path = self.source / name
            actual = path.rename(self.base / "real")
            try:
                # A skip inside subTest resumes the loop with the source still moved.
                link(path, actual)
                with self.subTest(name=name):
                    self.assertFalse(self.build(fail=True).exists())
            finally:
                if path.is_symlink():
                    path.unlink()
                actual.rename(path)
        actual = self.base / "outside"
        actual.mkdir()
        link(self.output, actual)
        self.build(self.output / "nested", fail=True)
        self.assertEqual(list(actual.iterdir()), [])
        self.output.unlink()
        self.output.mkdir()
        target = actual / "keep"
        target.write_bytes(b"original")
        link(self.output / self.filename, target)
        self.build(fail=True)
        self.assertEqual(target.read_bytes(), b"original")

    def serve(self, calls):
        folder = self.base / "解压 项目"
        with ZipFile(self.build()) as bundle:
            self.assertEqual(bundle.namelist(), sorted(EXPECTED))
            bundle.extractall(folder)
        shutil.rmtree(self.source)
        (self.base / "projects.py").write_text("raise RuntimeError('wrong import')", encoding="utf-8")
        requests = [
            {"method": "initialize", "id": 1, "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                                                         "clientInfo": {"name": "distribution", "version": "1"}}},
            {"method": "notifications/initialized"},
            {"method": "tools/list", "id": 2},
        ]
        for i, (name, args) in enumerate(calls, 3):
            requests.append({"method": "tools/call", "id": i, "params": {"name": name, "arguments": args}})
        wire = "".join(json.dumps({"jsonrpc": "2.0", **request}) + "\n" for request in requests)
        proc = subprocess.run(
            [sys.executable, "-I", "-B", "-S", "-X", "utf8", str(folder / "server.py"),
             "--output-root", str(self.base / "作品")],
            cwd=self.base, capture_output=True, timeout=30, input=wire.encode(),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, b"")
        replies = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([reply["id"] for reply in replies], list(range(1, len(calls) + 3)))
        self.assertEqual(replies[0]["result"]["serverInfo"]["version"], self.version)
        self.assertCountEqual([tool["name"] for tool in replies[1]["result"]["tools"]], TOOLS)
        results = []
        for reply in replies[2:]:
            result = reply["result"]
            self.assertFalse(result["isError"], result)
            data = result["structuredContent"]
            self.assertIs(data["ok"], True)
            self.assertEqual(json.loads(result["content"][0]["text"]), data)
            results.append(data)
        return results

    def test_extracted_server_has_all_tools_and_both_pairs_of_templates(self):
        calls = [("list_templates", {})]
        for name in ("lighthouse", "racer"):
            selection = {"project_id": name}
            calls.extend([("create_project", {**selection, "template_id": name}),
                          ("validate_project", selection), ("simulate_project", selection)])
        for name in ("grid", "reader"):
            selection = {"project_id": name}
            calls.extend([("create_ssvep_project", {**selection, "preset": name}),
                          ("validate_ssvep_project", selection), ("simulate_ssvep_project", selection),
                          ("rehearse_experiment", selection)])
        for (name, args), result in zip(calls, self.serve(calls)):
            if name.startswith("create_"):
                self.assertTrue((self.base / "作品" / result["entry"]).is_file())
            if name == "create_ssvep_project":
                self.assertEqual(result["controller"], args["preset"])
            if name == "simulate_ssvep_project":
                self.assertEqual(result["scenario"], "sequence")
                self.assertFalse(result["controller_executed"])

    def test_explicit_all_assesses_both_presets(self):
        calls = []
        for name in ("grid", "reader"):
            calls.extend([("create_ssvep_project", {"project_id": name, "preset": name}),
                          ("simulate_ssvep_project", {"project_id": name, "scenario": "all"})])
        for result in self.serve(calls)[1::2]:
            self.assertIs(result["assessment"]["passed"], True)
            self.assertIs(result["controller_executed"], False)


if __name__ == "__main__":
    unittest.main()
