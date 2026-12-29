# SPDX-License-Identifier: Apache-2.0
"""Play a verified MyNur project from a selected LSL channel on this computer.

This optional command is separate from the AI tools. Opening the page does
not subscribe. Press Start in the game to begin a new five-second window.
"""

import argparse
import errno
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import secrets
import select
import sys
import threading
from time import monotonic
import webbrowser

if __name__ == "__main__":
    if sys.stderr is not None:
        sys.stderr.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from mynur_signal import frames
    from projects import ToolError, validated_page
except (ImportError, SyntaxError, OSError):
    if __name__ != "__main__":
        raise
    raise SystemExit("本机游戏组件不完整，请重新解压完整的连接包或插件。") from None


UNREADABLE_GAME = "暂时无法读取作品。请关闭占用文件的程序，检查读取权限后重试。"


def read_blocked(exc):
    return (isinstance(exc, PermissionError) or exc.errno == errno.EBUSY
            or getattr(exc, "winerror", None) in (32, 33))


def _wire_frame(frame, expected):
    """Construct the complete allowlist of data available to the game."""
    state, valid, score = frame["state"], frame["valid"], frame["score"]
    if (type(frame["tick"]) is not int or frame["tick"] != expected
            or type(valid) is not int or not 0 <= valid <= 5):
        raise ValueError("Invalid frame sequence")
    if state == "ready":
        if (valid != 5 or type(score) not in (float, int)
                or not math.isfinite(score) or not 0 <= score <= 1):
            raise ValueError("Invalid game level")
    elif not ((state == "warming" and 1 <= valid < 5)
              or (state in ("dropout", "poor_quality") and valid == 0)):
        raise ValueError("Invalid signal state")
    elif score is not None:
        raise ValueError("Unexpected game level")
    return json.dumps(dict(tick=expected, state=state, valid=valid, score=score), allow_nan=False)


class _Subscription(threading.Event):
    """Wake the inlet on browser disconnect, even between one-second frames."""

    def __init__(self, peer):
        super().__init__()
        self._peer = peer

    def is_set(self):
        # Discovery and clock sync can take several round trips before the
        # first wait(). Do not open the inlet after a user has paused.
        if not super().is_set() and select.select([self._peer], [], [], 0)[0]:
            self.set()
        return super().is_set()

    def wait(self, timeout=None):
        deadline = None if timeout is None else monotonic() + timeout
        while not self.is_set():
            delay = 0.1 if deadline is None else min(0.1, deadline - monotonic())
            if delay <= 0:
                break
            # A one-way SSE consumer never sends another request on this
            # HTTP/1.0 connection. Readability means it has closed or is done.
            if select.select([self._peer], [], [], delay)[0]:
                self.set()
        return self.is_set()


# A partially copied bridge can leave an offline game running in simulated
# mode. Pin the complete receiver and accept Windows checkout line endings.
_BRIDGE_SHA256 = "09e1e9eb2b6fa4d53c0ae9f3a5043cb09d2cfb2408e2c25511f7274d27b4b002"


def read_bridge(root=None):
    """Check the packaged receiver before discovery and again before binding."""
    if root is None:
        root = Path(__file__).parent
    try:
        bridge = (root / "live.js").read_bytes().replace(b"\r\n", b"\n")
        if sha256(bridge).hexdigest() == _BRIDGE_SHA256:
            return bridge
    except OSError:
        pass
    raise ToolError("bridge_unavailable", "游戏接收器缺失或与当前版本不符，请重新解压完整的连接包。")


class GameServer(ThreadingHTTPServer):
    """One loopback page, one player and no directory or device API."""

    def __init__(self, directory, source_id, channel, *, producer=frames, expected_page=None):
        # A locked read may have no filename, just like a denied socket bind.
        try:
            html = validated_page(Path(directory))
        except (FileNotFoundError, NotADirectoryError):
            raise ToolError("not_found", "找不到作品，请核对游戏 HTML 或项目目录的位置。") from None
        except OSError as exc:
            if read_blocked(exc):
                raise ToolError("game_busy", UNREADABLE_GAME) from None
            raise ToolError("read_failed", "读取作品失败，请检查游戏文件后重试。") from None
        if expected_page is not None and html != expected_page:
            raise ToolError("game_changed", "确认后游戏内容已改变，请重新选择作品。")
        if html.count(b"</head>") != 1:
            raise ValueError("The installed game has no unique header.")
        bridge = read_bridge()
        self.page = html.replace(b"</head>", b"<script>" + bridge + b"</script></head>", 1)
        self.producer = producer
        self.source_id = source_id
        self.channel = channel
        self.path = "/" + secrets.token_urlsafe(24) + "/"
        self._lock = threading.Lock()
        self._closed = False
        self._stop = threading.Event()
        super().__init__(("127.0.0.1", 0), _GameHandler)
        self.authority = "127.0.0.1:" + str(self.server_port)
        self.url = "http://" + self.authority + self.path

    def subscribe(self, peer) -> _Subscription | None:
        candidate = _Subscription(peer)
        with self._lock:
            # A previously accepted request can arrive after shutdown or a
            # newer play action. Probe the peer without waiting before replacing it.
            if self._closed or candidate.is_set():
                return None
            self._stop.set()
            self._stop = candidate
        return candidate

    def server_close(self):
        with self._lock:
            self._closed = True
            self._stop.set()
        super().server_close()


class _GameHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # The per-launch URL and the selected source stay out of access logs.
        pass

    def _headers(self, kind, length=None):
        self.send_response(200)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                         "img-src data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.end_headers()

    def do_GET(self):
        host = self.server
        if (self.headers.get("Host") != host.authority
                or self.headers.get("Origin", "http://" + host.authority) != "http://" + host.authority):
            return self.send_error(403)
        if self.path == host.path:
            self._headers("text/html", len(host.page))
            self.wfile.write(host.page)
            return
        if self.path != host.path + "frames" or self.headers.get("Accept") != "text/event-stream":
            return self.send_error(404)

        try:
            self._headers("text/event-stream")
            self.wfile.write(b": waiting for a new window\n\n")
            stop = host.subscribe(self.connection)
        except (OSError, ValueError):
            return  # The browser closed during setup, before any source was used.
        if stop is None:
            return
        try:
            feed = host.producer(host.source_id, host.channel, stop=stop)
            for tick, frame in enumerate(feed, 1):
                if stop.is_set():
                    break
                text = _wire_frame(frame, tick)
                self.wfile.write(b"data: " + text.encode("ascii") + b"\n\n")
        except (ConnectionError, TimeoutError):
            pass  # A pause, restart or closed tab ends this subscription.
        except (ValueError, RuntimeError, KeyError, TypeError, OSError) as exc:
            print("Input stopped. Check pylsl and the selected source and channel.",
                  type(exc).__name__, file=sys.stderr, flush=True)
        finally:
            stop.set()


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Unknown arguments can contain parts of a path or source ID.
        super().error("Check the project, --source-id and --channel. Quote values containing spaces.")

    def fail(self, safe_message):
        super().error(safe_message)


def main():
    parser = _Parser(prog="play_live.py", description=__doc__)
    parser.add_argument("project", type=Path, help="MyNur game HTML or project directory")
    parser.add_argument("--source-id", required=True, help="exact ID from mynur_signal.py --list")
    parser.add_argument("--channel", required=True, help="exact EEG label, e.g. CH1")
    parser.add_argument("--no-browser", action="store_true", help="print the local URL only")
    args = parser.parse_args()
    if not args.source_id.strip() or not args.channel.strip():
        parser.fail("A nonempty source ID and EEG channel are required.")
    try:
        with GameServer(args.project, args.source_id, args.channel) as game:
            print("Open on this computer. Press Ctrl+C here to quit.", flush=True)
            print("Stop before impedance tests. Test waves can trigger actions.", file=sys.stderr, flush=True)
            print(game.url, flush=True)
            if not args.no_browser:
                try:
                    opened = webbrowser.open(game.url)
                except (webbrowser.Error, OSError):
                    opened = False
                if not opened:
                    print("Open the URL above manually in a browser on this computer.",
                          file=sys.stderr, flush=True)
            game.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    except ToolError as exc:
        parser.fail(str(exc))
    except (OSError, ValueError):
        parser.fail("无法运行本机游戏，请检查回环连接后重试。")


if __name__ == "__main__":
    main()
