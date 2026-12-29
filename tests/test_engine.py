"""Run with python -I -B -X utf8 -m unittest discover -s tests -p test_engine.py."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from signals import SCENARIOS, simulate, timeline

INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-11-25", "capabilities": {},
    "clientInfo": {"name": "offline-test", "version": "1"}}}
INITIALIZED = {"jsonrpc": "2.0", "method": "notifications/initialized"}
LIST = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
SCRIPTS = ("server.py", "projects.py", "signals.py", "ssvep_projects.py")


def call(name, **arguments):
    return {"jsonrpc": "2.0", "method": "tools/call", "id": 3,
            "params": {"name": name, "arguments": arguments}}


def wire(request):
    if isinstance(request, bytes):
        return request + b"\n"
    return (json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8")


class SignalTests(unittest.TestCase):
    def test_every_second_and_first_rolling_average(self):
        frames = timeline("steady")
        self.assertEqual([f["tick"] for f in frames], list(range(1, 37)))
        self.assertEqual([f["valid"] for f in frames], [1, 2, 3, 4] + [5] * 32)
        self.assertEqual(frames[4]["score"], (78 + 84 + 79 + 82 + 88) / 500)
        self.assertEqual(frames[5]["score"], (84 + 79 + 82 + 88 + 92) / 500)

    def test_invalid_packets_clear_the_window_and_recovery_needs_five(self):
        for scenario in SCENARIOS:
            frames = timeline(scenario)
            fresh = 0
            faults = set()
            for f in frames:
                self.assertEqual(set(f), {"tick", "state", "score", "valid"})
                if f["state"] in ("poor_quality", "dropout"):
                    fresh = 0
                    faults.add(f["state"])
                else:
                    fresh = min(5, fresh + 1)
                    self.assertEqual(f["state"], "ready" if fresh == 5 else "warming")
                self.assertEqual(f["valid"], fresh)
                if fresh < 5:
                    self.assertIsNone(f["score"])
                else:
                    self.assertTrue(0 <= f["score"] <= 1)
            expected = {"mixed": {"poor_quality", "dropout"}, "steady": set()}
            self.assertEqual(faults, expected.get(scenario, {scenario}))
        mixed = timeline("mixed")
        self.assertEqual([f["valid"] for f in mixed[7:14]], [0, 0, 1, 2, 3, 4, 5])
        self.assertEqual([f["valid"] for f in mixed[14:21]], [0, 0, 1, 2, 3, 4, 5])
        self.assertEqual(mixed[20]["score"], (90 + 86 + 78 + 84 + 79) / 500)

    def test_stars_are_cumulative_threshold_is_inclusive(self):
        for name in SCENARIOS:
            self.assertTrue(simulate(name, 0.6, 5)["completed"])
        result = simulate("mixed", 0.6, 5)
        self.assertEqual((result["stars"], result["completed_at"]), (5, 22))
        self.assertEqual(simulate("steady", timeline("steady")[4]["score"], 1)["completed_at"], 5)
        self.assertEqual(simulate("mixed", 0, 5)["completed_at"], 21)
        self.assertIsNone(simulate("steady", 1, 1)["completed_at"])


class EngineTests(unittest.TestCase):
    """Isolate the server in a directory with no Studio code or real templates."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="mynur-test-")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.plugin = self.work / "插件 空格"
        self.templates = self.plugin / "templates"
        self.templates.mkdir(parents=True)
        shutil.copytree(HERE / "ssvep", self.plugin / "ssvep", ignore=shutil.ignore_patterns("__pycache__"))
        for filename in SCRIPTS:
            shutil.copyfile(HERE / filename, self.plugin / filename)
        for key in ("lighthouse", "racer"):
            (self.templates / (key + ".html")).write_text(
                f"<!doctype html><title>{key}</title><script>const data=__MYNUR_DATA__;</script>",
                encoding="utf-8")
        self.root = self.work / "输出 区"
        self.cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(self.plugin / "server.py"),
                    "--output-root", str(self.root)]

    def exchange(self, *requests):
        p = subprocess.run(self.cmd, cwd=self.work, capture_output=True, timeout=12,
                           input=b"".join(map(wire, requests)))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, b"")
        return [json.loads(line) for line in p.stdout.splitlines()]

    def tools(self, *requests):
        numbered = [dict(r, id=i) for i, r in enumerate(requests, 2)]
        responses = self.exchange(INIT, INITIALIZED, *numbered)
        self.assertEqual([r["id"] for r in responses], list(range(1, len(numbered) + 2)))
        data = []
        for r in responses[1:]:
            result = r["result"]
            body = result["structuredContent"]
            self.assertEqual(result["content"][0]["type"], "text")
            self.assertEqual(json.loads(result["content"][0]["text"]), body)
            self.assertEqual(result["isError"], not body["ok"])
            self.assertNotIn(str(self.work), json.dumps(body, ensure_ascii=False).replace("\\\\", "\\"))
            data.append(body)
        return data

    def create(self, **options):
        reply, = self.tools(call("create_project", project_id="harbor", **options))
        self.assertTrue(reply["ok"], reply)
        return self.root / reply["entry"]

    def test_probe_restart_interactive_flush_and_eof(self):
        newer = dict(INIT, params=dict(INIT["params"], protocolVersion="2026-07-28"))
        self.assertEqual(self.exchange(newer)[0]["result"]["protocolVersion"], "2025-11-25")
        with subprocess.Popen(self.cmd, cwd=self.work, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
            timer = threading.Timer(10, p.kill)
            timer.start()
            try:
                for request in (INIT, INIT, INITIALIZED, LIST):
                    p.stdin.write(wire(request))
                    p.stdin.flush()
                    if "id" in request:
                        response = json.loads(p.stdout.readline())
                        self.assertEqual(response["id"], request["id"])
                tools = response["result"]["tools"]
                self.assertEqual([t["name"] for t in tools], [
                    "list_templates", "create_project", "validate_project", "simulate_project",
                    "create_ssvep_project", "validate_ssvep_project",
                    "simulate_ssvep_project", "rehearse_experiment"])
                self.assertEqual([t["annotations"]["readOnlyHint"] for t in tools],
                                 [True, False, True, True, False, True, True, True])
                self.assertTrue(all(not t["inputSchema"]["additionalProperties"] for t in tools))
                self.assertEqual(p.communicate(timeout=6), (b"", b""))
                self.assertEqual(p.returncode, 0)
            finally:
                timer.cancel()
        self.assertFalse(self.root.exists())
        self.assertFalse((self.plugin / "__pycache__").exists())

    def test_initialize_requires_complete_nonblank_client_and_protocol_fields(self):
        fields = INIT["params"]
        invalid = [{}, None, [], *({k: v for k, v in fields.items() if k != key}
                                    for key in fields)]
        invalid.extend(dict(fields, protocolVersion=value) for value in ("", "  ", None, 7))
        invalid.extend(dict(fields, capabilities=value) for value in (False, None, []))
        invalid.extend(dict(fields, clientInfo=value) for value in (
            None, {}, [], {"name": "x"}, {"version": "1"}, {"name": " ", "version": "1"},
            {"name": "x", "version": 0}, {"name": "x", "version": ""}))
        requests = []
        for params in invalid:
            requests.extend([dict(INIT, params=params), INITIALIZED,
                             call("create_project", project_id="blocked")])
        replies = self.exchange(*requests)
        self.assertEqual([r["error"]["code"] for r in replies], [-32602, -32002] * len(invalid))
        self.assertFalse(self.root.exists())

    def test_initialized_is_an_ordered_notification_not_a_request(self):
        create = call("create_project", project_id="blocked")
        ping = dict(LIST, method="ping")
        replies = self.exchange(
            INITIALIZED, INIT, ping, LIST, create, dict(INITIALIZED, id="not-a-notification"),
            dict(INITIALIZED, params=[]), create, INITIALIZED, INITIALIZED, LIST,
            INIT, create, INITIALIZED, call("list_templates"), dict(INIT, params={}),
            INITIALIZED, create, INIT, dict(INITIALIZED, params={"_meta": {}}), LIST)
        self.assertEqual([r.get("error", {}).get("code") for r in replies], [
            None, None, -32002, -32002, -32601, -32002, None,
            None, -32002, None, -32602, -32002, None, None])
        self.assertEqual(len(replies[-1]["result"]["tools"]), 8)
        self.assertFalse(self.root.exists())

    def test_client_closing_stdout_exits_cleanly_and_stops_processing(self):
        for extra in ([], ["-u"]):
            cmd = self.cmd[:1] + extra + self.cmd[1:]
            with self.subTest(extra=extra), subprocess.Popen(
                cmd, cwd=self.work, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            ) as p:
                p.stdout.close()
                # The initialization response loses its reader. Processing must
                # end there even if another call is already buffered on stdin.
                p.stdin.write(b"".join(map(wire, [
                    INIT, INITIALIZED, call("create_project", project_id="blocked")])))
                p.stdin.close()
                self.assertEqual(p.wait(timeout=10), 0)
                self.assertEqual(p.stderr.read(), b"")
                self.assertFalse(self.root.exists())

    def test_bad_requests_cannot_create_projects_or_break_the_next_call(self):
        bad = call("create_project", project_id="not-made")
        del bad["id"]
        response = self.exchange(
            LIST, INIT, INITIALIZED, bad, b"\x80", b"{", b"[]" + b" " * 65536,
            b'{"id":1,"id":2}', b'{"value":NaN}', [LIST],
            dict(LIST, method="server/discover"), dict(LIST, id="ping", method="ping"),
            call("unknown"), LIST)
        self.assertEqual([r.get("error", {}).get("code") for r in response],
                         [-32002, None, -32700, -32700, -32600, -32700, -32700,
                          -32600, -32601, None, -32602, None])
        self.assertFalse(self.root.exists())

    def test_export_then_validate_and_simulate_from_another_process(self):
        description, = self.tools(call("list_templates"))
        self.assertEqual([t["template_id"] for t in description["templates"]], ["lighthouse", "racer"])
        self.assertFalse(self.root.exists())
        for item in description["templates"]:
            key = item["template_id"]
            created, = self.tools(call("create_project", project_id=key, template_id=key))
            self.assertEqual(created["entry"], key + "/index.html")
            self.assertEqual(created["config"], item["config"])
            target = self.root / created["entry"]
            self.assertEqual(list(target.parent.iterdir()), [target])
            before = target.read_bytes()
            self.assertNotIn(b"__MYNUR_DATA__", before)
            data = json.loads(before.split(b"const data=", 1)[1].split(b";</script>", 1)[0])
            self.assertEqual(data["template_id"], key)
            self.assertEqual(data["project_id"], key)
            result, *runs = self.tools(
                call("validate_project", project_id=key),
                *(call("simulate_project", project_id=key, scenario=s) for s in SCENARIOS))
            self.assertTrue(result["valid"])
            for scenario, run in zip(SCENARIOS, runs):
                self.assertEqual(run["frames"], data["scenarios"][scenario])
                self.assertEqual(run["source"], "synthetic")
                self.assertTrue(run["completed"])
            self.assertEqual(target.read_bytes(), before)

    def test_unicode_script_boundaries_and_custom_parameters(self):
        title = "海</script><b>&\u2028\u2029港"
        config = {"title": title, "threshold": 0, "goal": 2, "palette": "sunset"}
        html = self.create(config=config).read_text("utf-8")
        self.assertEqual(html.count("</script>"), 1)
        payload = html.split("const data=")[1].split(";</script>")[0]
        for c in "<>&\u2028\u2029":
            self.assertNotIn(c, payload)
        self.assertEqual(json.loads(payload)["config"], config)
        reply, = self.tools(call("simulate_project", project_id="harbor"))
        self.assertEqual((reply["scenario"], reply["completed_at"]), ("mixed", 6))

    def test_bad_ids_and_extra_fields_never_reach_the_filesystem(self):
        bad_ids = ["", "..", ".", "../out", "/tmp", "a/b", "a\\b", "D:part", "a.", "ab c",
                   "lpt1", "com1", "aux", "con", "nul", "prn", "ab\n", "a" * 41, 3, [], None]
        requests = [call(n, project_id=i) for i in bad_ids
                    for n in ("create_project", "validate_project", "simulate_project")]
        requests += [call("list_templates", path="extra"), call("create_project"),
                     call("create_project", project_id="demo", command="not allowed"),
                     call("create_project", project_id="demo", template_id="../unknown")]
        for reply in self.tools(*requests):
            self.assertFalse(reply["ok"])
        self.assertFalse(self.root.exists())

    def test_bad_config_rejected_before_writing(self):
        configs = [None, [], {"unknown": True}, {"title": "  "}, {"title": "a" * 33},
                   {"title": "abc\n"}, {"title": False}, {"goal": True}, {"goal": 0},
                   {"goal": 21}, {"goal": 1.2}, {"threshold": None}, {"threshold": 1.1},
                   {"threshold": False}, {"threshold": -0.1}, {"palette": "unsupported"}]
        for reply in self.tools(*(call("create_project", project_id="demo", config=c) for c in configs)):
            self.assertEqual(reply["error"]["code"], "invalid_config")
        self.assertFalse(self.root.exists())

    def test_read_only_calls_and_unknown_scenario(self):
        for r in self.tools(call("validate_project", project_id="missing"),
                            call("simulate_project", project_id="missing")):
            self.assertEqual(r["error"]["code"], "not_found")
        self.assertFalse(self.root.exists())
        self.create()
        error, = self.tools(call("simulate_project", project_id="harbor", scenario="raw"))
        self.assertEqual(error["error"]["code"], "invalid_scenario")

    def test_no_replacement_even_if_existing_directory_is_empty(self):
        original = self.create()
        before = original.read_bytes()
        (self.root / "empty").mkdir()
        (self.root / "file").write_bytes(b"keep")
        for reply in self.tools(*(call("create_project", project_id=v, template_id="racer")
                                  for v in ("harbor", "empty", "file"))):
            self.assertFalse(reply["ok"])
        self.assertEqual(original.read_bytes(), before)
        self.assertEqual(list((self.root / "empty").iterdir()), [])
        self.assertEqual((self.root / "file").read_bytes(), b"keep")

    def test_reject_modified_wrappers_frames_identity_and_wrong_config(self):
        path = self.create()
        before = path.read_bytes()
        for changed in [before + b"<p>extra</p>", before.replace(b'"tick":1,', b'"tick":2,', 1),
                        before.replace(b"harbor", b"another"), before.replace(b'"goal":5', b'"goal":55'),
                        before[:35], b"\xff"]:
            self.assertNotEqual(changed, before)
            path.write_bytes(changed)
            for reply in self.tools(call("validate_project", project_id="harbor"),
                                    call("simulate_project", project_id="harbor")):
                self.assertEqual(reply["error"]["code"], "invalid_project")
            self.assertEqual(path.read_bytes(), changed)

    def test_invalid_or_missing_template_never_creates_output(self):
        template = self.templates / "lighthouse.html"
        for value in (b"", b"\xff", b"__MYNUR_DATA__" * 2, None):
            if value is None:
                template.unlink()
            else:
                template.write_bytes(value)
            result, = self.tools(call("create_project", project_id="harbor"))
            self.assertEqual(result["error"]["code"], "template_unavailable")
            self.assertFalse(self.root.exists())

    def test_hardlinked_project_is_not_accepted(self):
        path = self.create()
        outside = self.work / "outside.html"
        os.link(path, outside)
        result, = self.tools(call("validate_project", project_id="harbor"))
        self.assertEqual(result["error"]["code"], "unsafe_file")

    def test_linked_directory_never_escapes_the_output_boundary(self):
        def link_directory(link, target):
            if os.name == "nt":
                # Directory junctions need no symlink privilege on stock Windows.
                import _winapi
                _winapi.CreateJunction(str(target), str(link))
            else:
                link.symlink_to(target, target_is_directory=True)

        outside = self.work / "outside"
        outside.mkdir()
        link_directory(self.root, outside)
        result, = self.tools(call("create_project", project_id="harbor"))
        self.assertEqual(result["error"]["code"], "unsafe_path")
        self.assertEqual(list(outside.iterdir()), [])
        if os.name == "nt":
            self.root.rmdir()
        else:
            self.root.unlink()
        self.root.mkdir()
        directory = self.root / "harbor"
        link_directory(directory, outside)
        for result in self.tools(call("validate_project", project_id="harbor"),
                                 call("simulate_project", project_id="harbor")):
            self.assertEqual(result["error"]["code"], "unsafe_path")
        self.assertEqual(list(outside.iterdir()), [])

    def test_non_regular_or_oversized_entries_rejected(self):
        path = self.create()
        path.write_bytes(b"x" * (3 * 1024 * 1024))
        result, = self.tools(call("validate_project", project_id="harbor"))
        self.assertEqual(result["error"]["code"], "unsafe_file")
        path.unlink()
        if os.name == "nt":
            path.mkdir()
        else:
            path.symlink_to(self.plugin / "server.py")
        result, = self.tools(call("simulate_project", project_id="harbor"))
        self.assertEqual(result["error"]["code"], "unsafe_file")


if __name__ == "__main__":
    unittest.main()
