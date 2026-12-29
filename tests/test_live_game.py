# SPDX-License-Identifier: Apache-2.0
"""End-to-end loopback tests. The fake producer never opens an LSL stream."""
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN))
import projects
from play_live import GameServer, _wire_frame, _Subscription
from signals import timeline


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "中文 课堂"
        self.folder = self.root / "sail"
        self.page = self.folder / "index.html"

    def create(self, template="lighthouse"):
        return projects.run_tool(self.root, "create_project", {
            "project_id": "sail", "template_id": template, "config": {"threshold": 0.4},
        })

    def test_cli_portability_and_no_overwrite(self):
        command = [sys.executable, "-I", "-B", "-X", "utf8", str(PLUGIN / "create.py"),
                   "sail", "--template", "racer", "--output-root", str(self.root),
                   "--threshold", "0.4", "--title", "追光", "--goal", "3"]
        result = subprocess.run(command, capture_output=True, timeout=8, check=True, cwd=self.root.parent)
        self.assertEqual(Path(result.stdout.decode("utf-8").strip()), self.page)
        original = self.page.read_bytes()
        self.assertEqual(projects.validated_page(self.folder), original)
        self.assertIn("追光".encode("utf-8"), original)
        self.assertNotIn(b"new EventSource", original)
        duplicate = subprocess.run(command, capture_output=True, timeout=8)
        self.assertNotEqual(duplicate.returncode, 0)
        self.assertEqual(original, self.page.read_bytes())

    def test_installed_templates_allow_pnpm_links_and_normalize_line_endings(self):
        cache = self.root.parent / "store.html"
        templates = self.root.parent / "templates"
        templates.mkdir()
        data = (PLUGIN / "templates/lighthouse.html").read_bytes().replace(b"\r\n", b"\n")
        cache.write_bytes(data.replace(b"\n", b"\r\n"))
        os.link(cache, templates / "lighthouse.html")
        with patch.object(projects, "_TEMPLATES", templates):
            self.create()
            normalized = self.page.read_bytes()
            self.assertNotIn(b"\r\n", normalized)
            self.page.write_bytes(normalized.replace(b"\n", b"\r\n"))
            self.assertEqual(projects.validated_page(self.folder), normalized)
            os.link(self.page, self.root / "other.html")
            with self.assertRaises(projects.ToolError) as exc:
                projects.validated_page(self.folder)
            self.assertEqual(exc.exception.code, "unsafe_file")

    def test_partial_install_verifies_remaining_game_and_reports_missing_template(self):
        import connect

        self.create()
        projects.run_tool(self.root, "create_project", {"project_id": "speed", "template_id": "racer"})
        games = {"lighthouse": self.page, "racer": self.root / "speed/index.html"}
        for present, missing in (("lighthouse", "racer"), ("racer", "lighthouse")):
            templates = self.root / present
            templates.mkdir()
            name = present + ".html"
            (templates / name).write_bytes((PLUGIN / "templates" / name).read_bytes())
            with self.subTest(present=present), patch.object(projects, "_TEMPLATES", templates):
                self.assertEqual(projects.validated_page(games[present]), games[present].read_bytes())
                with self.assertRaises(projects.ToolError) as exc:
                    projects.load_game(games[missing].parent)
                self.assertEqual(exc.exception.code, "template_unavailable")
                with self.assertRaises(connect.Notice) as notice:
                    connect.inspect_game(games[missing])
                self.assertEqual(str(notice.exception), connect.INCOMPLETE)
                changed = templates / "changed.html"
                changed.write_bytes(games[present].read_bytes() + b"<!-- changed -->")
                with self.assertRaises(projects.ToolError):
                    projects.validated_page(changed)

    def test_missing_templates_and_modified_game_are_distinct(self):
        self.create()
        with patch.object(projects, "_TEMPLATES", self.root / "missing"):
            with self.assertRaises(projects.ToolError) as exc:
                projects.validated_page(self.folder)
        self.assertEqual(exc.exception.code, "template_unavailable")
        with self.page.open("ab") as page:
            page.write(b"<!-- changed -->")
        with self.assertRaises(projects.ToolError) as exc:
            GameServer(self.folder, "demo", "CH1")
        self.assertEqual(exc.exception.code, "invalid_project")

    def test_installation_lost_after_selection_does_not_blame_the_game(self):
        import connect
        import play_live

        self.create()
        game = connect.inspect_game(self.page)
        source = {"source_id": "private-id", "channels": ["CH1"]}

        def check_failure(message):
            with self.assertRaises(connect.InvalidGame) as verify:
                game.verify()
            self.assertEqual(str(verify.exception), message)
            with self.assertRaises(connect.InvalidGame) as launch:
                with game.open(source, "CH1"):
                    self.fail("A failed check must not start the game")
            self.assertEqual(str(launch.exception), message)

        with patch.object(play_live.ThreadingHTTPServer, "__init__", side_effect=AssertionError) as bind:
            with patch.object(projects, "_TEMPLATES", self.root / "missing"):
                check_failure(connect.INCOMPLETE)
            with patch.object(play_live, "__file__", str(self.root / "play_live.py")):
                check_failure(connect.INCOMPLETE)
                with patch.object(connect, "discover") as discover, patch.object(connect, "_prompt", return_value="1"), \
                        patch("builtins.print"), self.assertRaises(connect.InvalidGame) as failure:
                    connect.text_mode(self.page)
                self.assertEqual(str(failure.exception), connect.INCOMPLETE)
                discover.assert_not_called()
                bridge = (PLUGIN / "live.js").read_bytes().replace(b"\r\n", b"\n")
                path = self.root / "live.js"
                for name in ("connect_ui.py", "requirements-live.txt"):
                    (self.root / name).write_bytes((PLUGIN / name).read_bytes())
                for broken in (b"", bridge.split(b"stream.onerror")[0],
                               bridge.replace(b"window.MyNurLive", b"window.MyNurLost")):
                    with self.subTest(length=len(broken)), patch.object(connect, "ROOT", self.root):
                        path.write_bytes(broken)
                        check_failure(connect.INCOMPLETE)
                        with patch("builtins.print"):
                            self.assertEqual(connect.main(["--check"]), 1)
                path.write_bytes(bridge.replace(b"\n", b"\r\n"))
                game.verify()
            with patch.object(Path, "read_bytes", side_effect=PermissionError("private-path")):
                check_failure(connect.INCOMPLETE)
            self.page.write_bytes(game.page + b"<!-- modified -->")
            check_failure(connect.CHANGED_GAME)
            bind.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows path normalization")
    def test_windows_aliases_are_rejected(self):
        for suffix in (" ", "."):
            with self.assertRaises(projects.ToolError) as exc:
                projects.run_tool(self.root.with_name("class" + suffix), "create_project",
                                  {"project_id": "test"})
            self.assertEqual(exc.exception.code, "unsafe_path")

    def start_game(self, producer):
        self.create()
        server = GameServer(self.folder, "test-stream", "Cz", producer=producer)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.03})
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        return server

    def connect(self, server, route="", **headers):
        c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
        self.addCleanup(c.close)
        c.request("GET", server.path + route, headers=headers)
        response = c.getresponse()
        self.addCleanup(response.close)
        return response

    def test_only_subscribe_on_play_and_expose_only_control_frames(self):
        calls = []
        def simulation(source, channel, *, stop):
            calls.append((source, channel))
            for item in timeline("mixed"):
                yield dict(item, samples=[999], channel=channel, source_id=source)
        server = self.start_game(simulation)
        response = self.connect(server)
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader("Cache-Control"), "no-store")
        page = response.read()
        self.assertIn(b"new EventSource", page)
        self.assertNotIn(b"test-stream", page)
        self.assertNotIn(b"new EventSource", self.page.read_bytes())
        self.assertEqual(self.connect(server, "frames").status, 404)
        self.assertEqual(self.connect(server, "index.html").status, 404)
        self.assertEqual(self.connect(server, Origin="https://example.com").status, 403)
        self.assertEqual(calls, [])
        response = self.connect(server, "frames", Accept="text/event-stream")
        self.assertEqual(response.status, 200)
        frames = [json.loads(line[6:]) for line in response.read().splitlines()
                  if line.startswith(b"data: ")]
        self.assertEqual(frames, timeline("mixed"))
        self.assertEqual(calls, [("test-stream", "Cz")])

    def test_new_game_stops_previous_stream_and_pause_releases_inlet(self):
        stopped = [threading.Event(), threading.Event()]
        running = []
        def simulation(source, channel, *, stop):
            index = len(running)
            running.append(stop)
            yield timeline("steady")[0]
            if stop.wait(4):
                stopped[index].set()
        server = self.start_game(simulation)
        for index in range(2):
            response = self.connect(server, "frames", Accept="text/event-stream")
            self.assertTrue(response.readline().startswith(b":"))
            self.assertEqual(response.readline().strip(), b"")
            self.assertTrue(response.readline().startswith(b"data:"))
        self.assertTrue(stopped[0].wait(1))
        response.close()
        self.assertTrue(stopped[1].wait(1))

    def test_peer_can_pause_during_discovery(self):
        first, second = socket.socketpair()
        with first, second:
            stop = _Subscription(first)
            self.assertFalse(stop.is_set())
            second.close()
            self.assertTrue(stop.is_set())

    def test_late_or_broken_requests_cannot_replace_a_live_subscription(self):
        import play_live

        self.create()
        producer = Mock(return_value=[])
        with patch.object(play_live.ThreadingHTTPServer, "__init__",
                          lambda server, *_: setattr(server, "server_port", 12345)), \
                patch.object(play_live.ThreadingHTTPServer, "server_close"), \
                patch.object(play_live.select, "select") as poll:
            server = GameServer(self.folder, "demo", "CH1", producer=producer)
            request = play_live._GameHandler.__new__(play_live._GameHandler)
            request.server, request.connection = server, object()
            request.path = server.path + "frames"
            request.headers = {"Host": server.authority, "Accept": "text/event-stream"}
            request.wfile = Mock()
            request._headers = Mock()
            # A delayed handler for an already disconnected browser must not
            # cancel the new game, even if its buffered writes still succeed.
            poll.side_effect = lambda peers, *_: (peers if request.connection in peers else [], [], [])
            active = server.subscribe(object())
            request.do_GET()
            self.assertFalse(active.is_set())
            request._headers.side_effect = BrokenPipeError()
            request.do_GET()
            self.assertFalse(active.is_set())
            producer.assert_not_called()

            # Close between accepting the request and registering its subscription.
            poll.side_effect = None
            poll.return_value = ([], [], [])
            request._headers.side_effect = lambda *_: server.server_close()
            request.do_GET()
            self.assertTrue(active.is_set())
            self.assertIsNone(server.subscribe(object()))
            producer.assert_not_called()

    def test_wire_rejects_invalid_or_stale_levels(self):
        ready = dict(tick=5, state="ready", valid=5, score=0.95)
        for bad in (dict(tick=4), dict(valid=3), dict(score=1.1), dict(score=True),
                    dict(score=float("nan")), dict(state="poor_quality", valid=0)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                _wire_frame(dict(ready, **bad), 5)


class LauncherTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js needed for live game scripts")
    def test_live_games_recover_from_gaps_but_pause_on_connection_loss(self):
        from play_live import read_bridge

        games = [projects._render("demo", name, projects._config(name, {})).decode()
                 for name in ("lighthouse", "racer")]
        data = dict(bridge=read_bridge().decode(), games=games, frames=timeline("dropout"))
        script = r"""
const assert = require('node:assert/strict'), vm = require('node:vm')
const {bridge, games, frames} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'))
for (const html of games) {
  const nodes = new Map(), streams = [], timers = new Map()
  const noop = () => {}, paint = () => ({addColorStop: noop, setTransform: noop})
  function element() {
    const handlers = {}
    return {
      dataset: {}, style: {setProperty: noop}, classList: {add: noop, toggle: noop},
      value: 'mixed', parentElement: {}, clientWidth: 900, clientHeight: 610,
      getBoundingClientRect: () => ({width: 900, height: 610, top: 480}),
      getContext() { return new Proxy({canvas: this}, {get: (o,k) => o[k] ?? paint}) },
      appendChild: noop, prepend: noop, setAttribute: noop, showModal: noop, querySelector: get,
      addEventListener(k, fn, capture) { (handlers[k] ??= [])[capture ? 'unshift' : 'push'](fn) },
      emit(k) { for (const fn of handlers[k] || []) fn() },
      click() { this.emit('click') }
    }
  }
  function get(id) {
    if (!nodes.has(id)) nodes.set(id, element())
    return nodes.get(id)
  }
  const button = get(html.includes('id="launch"') ? 'launch' : 'go')
  get('mynur-data').textContent = html.match(/id="mynur-data">([^<]+)/)[1]
  const document = Object.assign(element(), {
    body: element(), documentElement: element(), createElement: element, createElementNS: element,
    getElementById: id => html.includes('id="' + id + '"') ? get(id) : null,
    querySelector(s) {
      if (s.includes('[data-testid="pause"]')) return button.dataset.testid === 'pause' ? button : null
      return get(s)
    }
  })
  class EventSource {
    constructor() { streams.push(this) }
    close() { this.closed = true }
    send(frame) { this.onmessage({data: JSON.stringify(frame)}) }
  }
  const ctx = Object.assign(element(), {
    document, EventSource, Path2D: class {}, matchMedia: element, performance: {now: () => 0},
    requestAnimationFrame: () => 1, cancelAnimationFrame: noop, clearInterval: noop,
    setTimeout(fn, ms) { timers.set(fn, ms); return fn }, clearTimeout: fn => timers.delete(fn)
  })
  ctx.window = ctx
  vm.runInNewContext(bridge + '\n;' + html.match(/<script>([\s\S]+?)<\/script>/)[1], ctx)
  document.emit('DOMContentLoaded')
  const state = document.body.dataset
  button.click()
  const first = streams[0]
  frames.slice(0, 8).forEach(f => first.send(f))
  assert.equal(state.state, 'dropout')
  frames.slice(8, 14).forEach(f => first.send(f))
  assert.equal(state.state, 'ready')
  assert.equal(+state.stars, 3)
  const timeout = [...timers.keys()].find(fn => timers.get(fn) === 2200)
  timeout()
  assert.ok(first.closed)
  assert.equal(state.state, 'paused')
  assert.match(get('status').textContent, /断开.*继续/)
  button.click()
  const second = streams[1]
  first.send({...frames[15], tick: 15})
  frames.slice(0, 4).forEach(f => second.send(f))
  assert.equal(+state.stars, 3)
  second.send(frames[4])
  assert.equal(+state.stars, 4)
  second.send({...frames[7], tick: 6})
  second.onerror()
  assert.equal(state.state, 'paused')
  assert.equal(get('score').textContent, '—')
  if (document.getElementById('help')) {
    button.click()
    get('help').click()
    get('manual').emit('close')
    assert.equal(streams.length, 3)
    assert.equal(state.state, 'paused')
  }
}
"""
        subprocess.run(["node", "-e", script], input=json.dumps(data).encode(), timeout=15, check=True)

    def test_cli_diagnostics_hide_paths_and_ids_and_keep_game_errors(self):
        from io import StringIO
        import play_live

        args = ["play_live.py", "private-file.html", "--source-id", "private-id", "--channel", "CH1"]
        for error, hint in (
            (FileNotFoundError(2, "private-error", args[1]), "找不到作品"),
            (PermissionError("private-error"), play_live.UNREADABLE_GAME),
            (projects.ToolError("invalid_project", "请核对作品和插件版本。"), "请核对作品和插件版本。"),
            (None, "Quote"),
        ):
            argv = args if error else args + ["private-fragment"]
            err = StringIO()
            with self.subTest(error=error), patch.multiple(sys, argv=argv, stderr=err), \
                    patch.object(play_live, "validated_page", side_effect=error) as read, \
                    patch.object(play_live.ThreadingHTTPServer, "__init__") as bind, \
                    self.assertRaises(SystemExit) as stopped:
                play_live.main()
            self.assertEqual(stopped.exception.code, 2)
            self.assertIn(hint, err.getvalue())
            self.assertNotIn("private-", err.getvalue())
            bind.assert_not_called()
            if error is None:
                read.assert_not_called()

    def test_cli_bind_failure_is_private_and_distinct_from_a_locked_game(self):
        from io import StringIO
        import play_live

        args = ["play_live.py", "private-file.html", "--source-id", "private-id", "--channel", "CH1"]
        err = StringIO()
        with patch.multiple(sys, argv=args, stderr=err), \
                patch.object(play_live, "validated_page", return_value=b"</head>"), \
                patch.object(play_live.ThreadingHTTPServer, "__init__", side_effect=PermissionError("private-bind")), \
                self.assertRaises(SystemExit) as stopped:
            play_live.main()
        self.assertEqual(stopped.exception.code, 2)
        self.assertIn("回环", err.getvalue())
        self.assertNotIn("private-", err.getvalue())

    def test_incomplete_launcher_has_utf8_diagnostic_without_traceback_or_install_path(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "private-package.py"
            shutil.copyfile(PLUGIN / "play_live.py", script)
            launch = ("import runpy, sys; sys.stderr.reconfigure(encoding='cp1252', errors='backslashreplace'); "
                      "sys.argv.pop(0); runpy.run_path(sys.argv[0], run_name='__main__')")
            result = subprocess.run([sys.executable, "-IBS", "-c", launch, str(script), "--help"],
                                    capture_output=True, encoding="utf8", timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertIn("重新解压", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertNotIn("private-package", result.stderr)

    def test_browser_failure_keeps_the_local_url_available_until_ctrl_c(self):
        from io import StringIO
        import play_live

        args = ["play_live.py", "demo", "--source-id", "private-id", "--channel", "private-label"]
        for result in (False, OSError("private-error"), play_live.webbrowser.Error("private-error"),
                       True, None):
            argv = args + (["--no-browser"] if result is None else [])
            out, err = StringIO(), StringIO()
            with self.subTest(result=result), patch.multiple(sys, argv=argv, stdout=out, stderr=err), \
                    patch.object(play_live, "GameServer") as server, \
                    patch.object(play_live.webbrowser, "open", side_effect=[result]) as browser:
                game = server.return_value.__enter__.return_value
                game.url = "http://127.0.0.1:12345/demo/"
                game.serve_forever.side_effect = KeyboardInterrupt
                play_live.main()
                game.serve_forever.assert_called_once()
                server.return_value.__exit__.assert_called_once()
                if result is None:
                    browser.assert_not_called()
                else:
                    browser.assert_called_once_with(game.url)
                self.assertEqual("manually" in err.getvalue(), result is not None and result is not True)
                self.assertIn(game.url, out.getvalue())
                self.assertNotIn(game.url, err.getvalue())
                self.assertNotIn("private-", out.getvalue() + err.getvalue())


if __name__ == "__main__":
    unittest.main()
