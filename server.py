"""Local MyNur MCP tools over UTF-8 JSON-RPC stdio. Python 3.10+, stdlib only."""

import argparse
import errno
import json
import os
import stat
import sys
from pathlib import Path

# -I intentionally excludes the script directory. Trust only our installed
# siblings, never the host's current directory or a user-selected output path.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from projects import DEFAULTS, ID_PATTERN, PALETTES, TITLES, ToolError, parse_json, run_tool
from signals import SCENARIOS
from ssvep.settings import SETTINGS_SCHEMA
from ssvep.synthetic import SCENARIOS as SSVEP_SCENARIOS
from ssvep_projects import PRESETS, VERSION, catalogue, run_ssvep_tool

PROTOCOL = "2025-11-25"
MAX_LINE = 64 * 1024


def fields(properties, required=()):
    return {"type": "object", "properties": properties,
            "required": list(required), "additionalProperties": False}


def tool(name, description, properties, read_only=True):
    return {
        "name": name,
        "description": description,
        "inputSchema": fields(properties, ("project_id",) if properties else ()),
        "annotations": {"readOnlyHint": read_only, "destructiveHint": False,
                        "openWorldHint": False, "idempotentHint": read_only},
    }


PROJECT_ID = {"type": "string", "pattern": ID_PATTERN, "maxLength": 40,
              "description": "作品短名，如 harbor。不要提供路径或 Windows 设备名。"}
CONFIG = fields({
    "title": {"type": "string", "minLength": 1, "maxLength": 32},
    "threshold": {"type": "number", "minimum": 0, "maximum": 1, "default": DEFAULTS["threshold"]},
    "goal": {"type": "integer", "minimum": 1, "maximum": 20, "default": DEFAULTS["goal"]},
    "palette": {"type": "string", "enum": list(PALETTES), "default": DEFAULTS["palette"]},
})
TOOLS = [
    tool("list_templates", "列出本机互动模板、默认参数和合成场景。", {}),
    tool("create_project", "在指定输出根目录新建离线 HTML 作品。已有同名目录会被拒绝。", {
        "project_id": PROJECT_ID,
        "template_id": {"type": "string", "enum": list(TITLES), "default": "lighthouse"},
        "config": CONFIG,
    }, read_only=False),
    tool("validate_project", "核对本地作品与模板和合成规则是否一致，不执行 HTML。", {
        "project_id": PROJECT_ID,
    }),
    tool("simulate_project", "用 5 秒窗、1 秒步长试跑合成场景。只返回模拟帧和进度。", {
        "project_id": PROJECT_ID,
        "scenario": {"type": "string", "enum": list(SCENARIOS), "default": "mixed"},
    }),
]
SSVEP_TOOLS = [
    tool("create_ssvep_project", "创建可独立运行的 Python SSVEP 项目。默认合成输入，不启用设备。", {
        "project_id": PROJECT_ID,
        "preset": {"type": "string", "enum": list(PRESETS), "default": "grid",
                   "description": "grid 四向移动，reader 双目标翻页。"},
        "config": SETTINGS_SCHEMA,
    }, read_only=False),
    tool("validate_ssvep_project", "比对核心文件和参数。控制端允许自定义，不执行或验证用户代码。", {
        "project_id": PROJECT_ID,
    }),
    tool("simulate_ssvep_project", "用内置 CCA 试跑合成输入，返回触发的动作及各状态次数。不执行控制端。", {
        "project_id": PROJECT_ID,
        "scenario": {"type": "string", "enum": list(SSVEP_SCENARIOS), "default": "sequence"},
    }),
    tool("rehearse_experiment", "只用合成信号演练三轮采集。带标记时按轮验证，通过后仅在内存拟合。", {
        "project_id": PROJECT_ID,
        "markers": {"type": "boolean", "default": True,
                    "description": "无标记演练不训练模型。"},
    }),
]
SSVEP_NAMES = {item["name"] for item in SSVEP_TOOLS}
TOOLS.extend(SSVEP_TOOLS)
SCHEMAS = {item["name"]: item["inputSchema"] for item in TOOLS}


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def call_tool(root, name, args):
    schema = SCHEMAS[name]
    try:
        if (not isinstance(args, dict) or args.keys() - schema["properties"].keys()
                or not args.keys() >= set(schema["required"])):
            raise ToolError("invalid_arguments", "请按工具定义填写必需参数，不接受额外字段。")
        runner = run_ssvep_tool if name in SSVEP_NAMES else run_tool
        data = runner(root, name, args)
        if name == "list_templates":
            data["ssvep"] = catalogue()
    except ToolError as exc:
        data = {"ok": False, "error": {"code": exc.code, "message": str(exc)}}
    except FileNotFoundError:
        data = {"ok": False, "error": {"code": "not_found", "message": "找不到指定作品。"}}
    except OSError:
        data = {"ok": False, "error": {"code": "io_error", "message": "请检查本地输出目录和读写权限。"}}
    return {
        "content": [{"type": "text", "text": encode(data)}],
        "structuredContent": data,
        "isError": not data["ok"],
    }


def error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def valid_initialize(params):
    def nonempty(value):
        return isinstance(value, str) and bool(value.strip())

    client = params.get("clientInfo")
    return (nonempty(params.get("protocolVersion"))
            and isinstance(params.get("capabilities"), dict)
            and isinstance(client, dict)
            and nonempty(client.get("name")) and nonempty(client.get("version")))


class Session:
    def __init__(self, root):
        self.root = root
        self.phase = "new"

    def handle(self, request):
        if (not isinstance(request, dict) or request.get("jsonrpc") != "2.0"
                or not isinstance(request.get("method"), str)):
            return error(None, -32600, "Invalid request")
        method = request["method"]
        params = request.get("params", {})
        if "id" not in request:
            # Ignore early or malformed notifications. None can invoke a tool.
            if (method == "notifications/initialized" and self.phase == "negotiated"
                    and isinstance(params, dict)):
                self.phase = "ready"
            return None
        request_id = request["id"]
        if type(request_id) not in (int, str):
            return error(None, -32600, "Invalid request id")
        if method == "initialize":
            # A fresh probe never inherits a prior session's readiness.
            self.phase = "new"
        if not isinstance(params, dict):
            return error(request_id, -32602, "Invalid params")
        if method == "initialize":
            if not valid_initialize(params):
                return error(request_id, -32602, "Invalid protocolVersion, capabilities or clientInfo")
            # Offer the supported revision when a newer host probes us.
            self.phase = "negotiated"
            result = {
                "protocolVersion": PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "mynur", "version": VERSION},
            }
        elif method == "ping":
            result = {}
        elif method not in ("tools/list", "tools/call"):
            return error(request_id, -32601, "Method not found")
        elif self.phase != "ready":
            return error(request_id, -32002, "Complete initialize and notifications/initialized first")
        elif method == "tools/list":
            if params.get("cursor") is not None:
                return error(request_id, -32602, "Unknown cursor")
            result = {"tools": TOOLS}
        else:
            name = params.get("name")
            if not isinstance(name, str) or name not in SCHEMAS:
                return error(request_id, -32602, "Unknown tool")
            result = call_tool(self.root, name, params.get("arguments", {}))
        return {"jsonrpc": "2.0", "id": request_id, "result": result}


def serve(root, source, sink):
    session = Session(root)
    while line := source.readline(MAX_LINE + 1):
        if len(line) > MAX_LINE:
            while line and not line.endswith(b"\n"):
                line = source.readline(MAX_LINE + 1)
            response = error(None, -32600, "Message too large")
        else:
            try:
                request = parse_json(line.decode("utf-8"))
            except (ValueError, RecursionError):
                response = error(None, -32700, "Parse error")
            else:
                response = session.handle(request)
        if response is not None:
            try:
                sink.write(encode(response).encode("utf-8", errors="backslashreplace") + b"\n")
                sink.flush()
            except OSError as exc:
                # Windows CRT can report EINVAL rather than EPIPE when a probing
                # client closes its read end. Never hide a regular file error.
                if not (isinstance(exc, BrokenPipeError) or (
                    sys.platform == "win32" and exc.errno == errno.EINVAL
                    and stat.S_ISFIFO(os.fstat(sink.fileno()).st_mode)
                )):
                    raise
                if sink is sys.stdout.buffer:
                    # The interpreter flushes stdout again on exit (otherwise
                    # a buffered broken pipe can change a clean exit into 120).
                    with open(os.devnull, "wb") as null:
                        os.dup2(null.fileno(), sink.fileno())
                return


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, required=True,
                        help="Local absolute directory for new offline projects")
    options = parser.parse_args()
    serve(options.output_root, sys.stdin.buffer, sys.stdout.buffer)
