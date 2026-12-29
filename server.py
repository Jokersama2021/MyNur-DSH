"""Local MyNur MCP tools over UTF-8 JSON-RPC stdio. Python 3.10+, stdlib only."""

import argparse
import errno
import json
import os
import stat
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

# -I intentionally excludes the script directory. Trust only our installed
# siblings, never the host's current directory or a user-selected output path.
if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if sys.stderr is not None:
        sys.stderr.reconfigure(encoding="utf-8")
    if sys.version_info < (3, 10):
        raise SystemExit("MyNur requires Python 3.10 or newer. Check the interpreter used by the host. "
                         "请将宿主使用的解释器切换到 Python 3.10 或更高版本，再重启宿主。")

try:
    from projects import (
        DEFAULTS, ID_PATTERN, PALETTES, RESERVED_ID_PATTERN, TITLES, ToolError, parse_json,
        project_io_message, run_tool,
    )
    from signals import SCENARIOS
    from ssvep.settings import SETTINGS_SCHEMA
    from ssvep.synthetic import SCENARIOS as SSVEP_SCENARIOS
    from ssvep_projects import PRESETS, VERSION, catalogue, run_ssvep_tool
except (ImportError, SyntaxError, OSError):
    if __name__ != "__main__":
        raise
    raise SystemExit("MyNur MCP 文件不完整或已损坏。请完整解压到新目录或重新安装插件，再运行 server.py --check。") from None

PROTOCOL = "2025-11-25"
MAX_LINE = 64 * 1024
INSTRUCTIONS = (
    "Start with list_templates. Resolve output_root_error. All trials are synthetic. "
    "Create only on request. Creation writes files. If no new project_id was given, confirm one with the user first. "
    "Use config.title for game titles. For read-only checks or previews of existing projects, skip creation. Preserve originals. "
    "For games, validate_project then simulate_project. For SSVEP, use ssvep.create_examples. "
    "Validate first. Check actions with simulate_ssvep_project scenario=all and assessment.passed. "
    "For marked rehearsals check validation.passed separately. Distinguish saved and preview results. "
    "Never run custom code or ask for recordings or device IDs. "
    "Live setup requires local consent. Reply in the user's language. "
    "Tool success alone does not mean a check passed or a game was won. "
    "Check validated settings against any project details the user gave. "
    "On not_found or mismatch, pause without recreating. Ask the user to check the folder name and parent locally. "
    "DSH uses outputRoot before MYNUR_HARNESS_OUTPUT. Direct MCP uses --output-root. "
    "Compare the project ID, entry and original settings with the validated result. "
    "If they differ, pause and confirm the project before rechecking. "
    "For a game goal of N stars, use scenario=mixed and preview on the confirmed project. "
    "The Nth highest non-null score (including ties) is the highest winning threshold. "
    "If fewer than N scores exist, no threshold can win."
)


# Discovery returns text only. Creating anything still takes an explicit tool call.
NEW_PROJECT_NOTE = (
    "\n\n新建前请提醒我在本机核对输出根目录（作品文件夹的上一级）。"
    "没指定新短名时先问我。重名就停下，保留原件，不自动换名或改用旧作。"
)
PROMPTS = {
    "mynur_reader": (
        "新建翻页器 · New page turner · 对照断流前后",
        "用 MyNur 新建默认双目标翻页器，核对通过后只用四种合成场景测试（scenario=all）。"
        "用 preview 把最低得分临时调到 1 做只读试算。先解释信号中断期间和恢复后分别会怎样。"
        "并排列出原作和试算在正常、空闲、断流、双目标四项中的命令和通过情况，解释差异。"
        "不要运行控制端。最后告诉我在哪个文件夹运行 python selftest.py。" + NEW_PROJECT_NOTE,
    ),
    "mynur_game": (
        "新建灯塔游戏 · New HTML game · 挑战五星",
        "用 MyNur 新建星港灯塔游戏「晚潮」，门槛 60%，目标 5 星。核对通过后，"
        "在同一组合成信号上用 preview 把门槛临时调到 85% 做只读试算。"
        "先说综合演示能否通关，再按四种场景（scenario=all）并排列出原作和试算的星数、通关秒数。"
        "没通关就说还差几星。最后告诉我双击哪个 index.html 试玩原作。" + NEW_PROJECT_NOTE,
    ),
    "mynur_experiment": (
        "新建四向实验 · New experiment · 比较有无标记",
        "用 MyNur 新建四向控制项目，先核对，再做四项合成动作自检（scenario=all）。都通过后才演练有标记和无标记的合成实验。"
        "先说哪组能验证结果、为什么。只在带标记组用 preview 把最低得分临时调到 1 做只读试算。"
        "并排比较原作和试算。说明按轮验证是否通过，列出每个方向的召回率和拒判次数。"
        "说明哪组在内存中拟合了最终模型，最后建议我先检查哪项结果。" + NEW_PROJECT_NOTE,
    ),
}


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


def ssvep_config_schema():
    # Form clients can submit every advertised default. These three depend on
    # the chosen preset or target count, unlike the standalone grid defaults.
    schema = deepcopy(SETTINGS_SCHEMA)
    for key in ("adapter", "commands", "frequencies_hz"):
        del schema["properties"][key]["default"]
    return schema


PROJECT_ID = {"type": "string", "pattern": ID_PATTERN, "maxLength": 40,
              "not": {"pattern": RESERVED_ID_PATTERN},
              "description": "作品短名，如 harbor。不要提供路径或 Windows 设备名。"}
CONFIG = fields({
    "title": {"type": "string", "minLength": 1, "maxLength": 32, "pattern": r"\S",
              "description": "标题需包含可见文字，省略时使用模板标题。"},
    "threshold": {"type": "number", "minimum": 0, "maximum": 1, "default": DEFAULTS["threshold"],
                  "description": "得星门槛，按 0 到 1 填写，例如 84% 填 0.84。"},
    "goal": {"type": "integer", "minimum": 1, "maximum": 20, "default": DEFAULTS["goal"],
             "description": "目标星数，填整数，如 5。"},
    "palette": {"type": "string", "enum": list(PALETTES), "default": DEFAULTS["palette"]},
})


def preview_schema(config, keys):
    # A form must not fill the optional preview with a new project's defaults.
    schema = fields({key: {k: v for k, v in config["properties"][key].items() if k != "default"}
                     for key in keys})
    schema["description"] = ("只试算，不写入。只填想改的值，其余沿用原作。顶层是原作，临时结果见 preview。"
                             "请分别说明两组结果。ok=true 只表示工具运行成功。")
    return schema


TOOLS = [
    tool("list_templates", "列出模板和合成场景。若有 output_root_error 请先检查输出目录。ssvep.create_examples 按预设提供参数，defaults 仅适用于 grid。", {}),
    tool("create_project", "在指定输出根目录新建离线 HTML 作品。已有同名目录会被拒绝。", {
        "project_id": PROJECT_ID,
        "template_id": {"type": "string", "enum": list(TITLES), "default": "lighthouse"},
        "config": CONFIG,
    }, read_only=False),
    tool("validate_project", "按短名核对输出目录中的项目，不执行 HTML。工坊下载的单个文件请用 Connect 核对，"
         "要修改请在工坊打开，不要猜短名。", {
        "project_id": PROJECT_ID,
    }),
    tool("simulate_project", "按项目短名试跑游戏。all 对照四种合成场景，单项另含逐秒帧。preview 可临时比较不同门槛或目标，不改原作。", {
        "project_id": PROJECT_ID,
        "preview": preview_schema(CONFIG, ("threshold", "goal")),
        "scenario": {"type": "string", "enum": [*SCENARIOS, "all"], "default": "mixed",
                     "description": "选 all 比较 results 下各场景的 stars、completed、completed_at。未通关时秒数为 null。"},
    }),
]
SSVEP_TOOLS = [
    tool("create_ssvep_project", "创建可独立运行的 Python SSVEP 项目。默认合成输入，不启用设备。", {
        "project_id": PROJECT_ID,
        "preset": {"type": "string", "enum": list(PRESETS), "default": "grid",
                   "description": "grid 默认四向移动。reader 默认 10、12 Hz 双目标翻页，"
                                  "需使用 console 和依次排列的 previous、next。省略 config 即可使用预设。"},
        "config": ssvep_config_schema(),
    }, read_only=False),
    tool("validate_ssvep_project", "比对核心文件和参数。控制端允许自定义，不执行或验证用户代码。", {
        "project_id": PROJECT_ID,
    }),
    tool("simulate_ssvep_project", "用合成输入检查项目，不执行控制端。先用 scenario=all 核对 assessment.passed。"
         "preview 在同一输入上试算最低得分和领先分差，另看 preview.assessment.passed。单场景给出命令和状态次数。", {
        "project_id": PROJECT_ID,
        "preview": preview_schema(SETTINGS_SCHEMA, ("min_score", "min_margin")),
        "scenario": {"type": "string", "enum": [*SSVEP_SCENARIOS, "all"], "default": "sequence"},
    }),
    tool("rehearse_experiment", "合成演练三轮。带标记时看 validation.passed，原配置通过才在内存拟合。"
         "preview 另做按轮验证，不拟合最终模型。动作自检请另用 simulate_ssvep_project。"
         "合成演练无需设备。local_prerequisites 仅供另行接入设备时参考。", {
        "project_id": PROJECT_ID,
        "preview": preview_schema(SETTINGS_SCHEMA, ("min_score", "min_margin")),
        "markers": {"type": "boolean", "default": True,
                    "description": "无标记演练不验证或训练模型，此时请省略 preview。"},
    }),
]
SSVEP_NAMES = {item["name"] for item in SSVEP_TOOLS}
TOOLS.extend(SSVEP_TOOLS)
SCHEMAS = {item["name"]: item["inputSchema"] for item in TOOLS}
SCHEMAS["rehearse_experiment"].update({
    "if": {"required": ["markers"], "properties": {"markers": {"const": False}}},
    "then": {"properties": {"preview": {"maxProperties": 0}}},
})
_REPAIR = "演练模块版本不一致或文件不完整。请保留作品，将整包解压到新目录后重试。"


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def call_tool(root, name, args):
    schema = SCHEMAS[name]
    try:
        if (not isinstance(args, dict) or args.keys() - schema["properties"].keys()
                or not args.keys() >= set(schema["required"])):
            raise ToolError("invalid_arguments", "请按工具定义填写必需参数，不接受额外字段。")
        runner = run_ssvep_tool if name in SSVEP_NAMES else run_tool
        try:
            data = runner(root, name, args)
        except (KeyError, TypeError, ImportError, SyntaxError, AttributeError):
            # Experiment modules are loaded lazily. Keep discovery and the other
            # tools available even when an installation is mixed or incomplete.
            if name not in ("simulate_project", "simulate_ssvep_project", "rehearse_experiment"):
                raise
            raise ToolError("simulation_unavailable", _REPAIR) from None
        if args.get("preview") and "preview" not in data:
            # Do not report a successful comparison if an older runner ignored it.
            raise ToolError("simulation_unavailable", _REPAIR)
        if name == "list_templates":
            data["ssvep"] = catalogue()
            # A bad output path must not prevent discovery or trigger host reconnects.
            try:
                _check_output_root(root)
            except ToolError as exc:
                data["output_root_error"] = {"code": exc.code, "message": str(exc)}
    except ToolError as exc:
        data = {"ok": False, "error": {"code": exc.code, "message": str(exc)}}
    except FileNotFoundError:
        data = {"ok": False, "error": {"code": "not_found", "message": "找不到指定作品。"}}
    except OSError as exc:
        reading = name not in ("create_project", "create_ssvep_project")
        message = project_io_message(exc, reading_project=reading)
        data = {"ok": False, "error": {"code": "io_error", "message": message}}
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
                "capabilities": {"tools": {"listChanged": False}, "prompts": {"listChanged": False}},
                "instructions": INSTRUCTIONS,
                "serverInfo": {"name": "mynur", "version": VERSION},
            }
        elif method == "ping":
            result = {}
        elif method not in ("tools/list", "tools/call", "prompts/list", "prompts/get"):
            return error(request_id, -32601, "Method not found")
        elif self.phase != "ready":
            return error(request_id, -32002, "Complete initialize and notifications/initialized first")
        elif method in ("tools/list", "prompts/list"):
            if params.get("cursor") is not None:
                return error(request_id, -32602, "Unknown cursor")
            if method == "tools/list":
                result = {"tools": TOOLS}
            else:
                result = {"prompts": [
                    {"name": name, "description": item[0], "arguments": []}
                    for name, item in PROMPTS.items()
                ]}
        elif method == "prompts/get":
            name = params.get("name")
            if not isinstance(name, str) or name not in PROMPTS or params.get("arguments", {}) != {}:
                return error(request_id, -32602, "Choose a listed prompt without arguments")
            description, text = PROMPTS[name]
            result = {"description": description, "messages": [
                {"role": "user", "content": {"type": "text", "text": text}},
            ]}
        else:
            name = params.get("name")
            if not isinstance(name, str) or name not in SCHEMAS:
                return error(request_id, -32602, "Unknown tool. Use the exact name returned by tools/list.")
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


def _check_output_root(root):
    """Check the configured path without creating or listing any directory."""
    from projects import _check_root

    try:
        _check_root(root, create=False)
    except ToolError as exc:
        if exc.code != "unsafe_path":
            raise
        raise ToolError(exc.code, str(exc) + "输出根目录是作品文件夹的上一级。"
                        "For Projects/harbor/index.html, choose Projects.") from None
    except FileNotFoundError:
        # Creation belongs to create_project, not to setup or discovery.
        pass
    except OSError:
        raise ToolError("io_error", "无法核对作品目录，请检查本地路径和访问权限。") from None


def _configuration(flavor, root):
    """Render one local launch entry. Never read or edit a client's settings."""
    _check_output_root(root)
    command = sys.executable
    args = ["-I", "-B", "-X", "utf8", str(Path(__file__).resolve()), "--output-root", str(root)]
    if flavor == "codex":
        # JSON-quoted strings and arrays work as TOML basic values here.
        config = f"[mcp_servers.mynur]\ncommand = {encode(command)}\nargs = {encode(args)}"
        return config.replace("\x7f", "\\u007f")
    entry = {"command": command, "args": args}
    return json.dumps({"mcpServers": {"mynur": entry}}, ensure_ascii=False, indent=2)


def _comparison(run, kind):
    """Select public teaching results, excluding project names, local paths and samples."""
    pair = {}
    for side, result in (("saved", run), ("preview", run["preview"])):
        if kind == "game":
            outcomes = result["results"]
            if (run["source"] != "synthetic" or not isinstance(outcomes, dict)
                    or not outcomes.keys() >= set(SCENARIOS)):
                raise ValueError(_REPAIR)
            mixed = outcomes["mixed"]
            pair[side] = {key: result[key] for key in ("threshold", "goal")}
            pair[side].update({key: mixed[key] for key in ("stars", "completed", "completed_at")})
            continue
        if result["origin"] != "synthetic" or result["device_checked"] is not False:
            raise ValueError(_REPAIR)
        config = run["parameters"] if side == "saved" else result
        row = {key: config[key] for key in ("min_score", "min_margin")}
        if kind == "actions":
            checks = result["assessment"]
            scenarios = checks["scenarios"]
            if not isinstance(scenarios, dict) or not scenarios.keys() >= set(SSVEP_SCENARIOS):
                raise ValueError(_REPAIR)
            row.update(passed=checks["passed"], scenarios={})
            for name in SSVEP_SCENARIOS:
                case = scenarios[name]
                commands = case["commands"]
                # Only the built-in reader is included in this installation report.
                if (not isinstance(commands, list) or any(c not in ("previous", "next") for c in commands)
                        or type(case["passed"]) is not bool):
                    raise ValueError(_REPAIR)
                row["scenarios"][name] = {"passed": case["passed"], "commands": commands}
            if row["passed"] is not all(case["passed"] for case in row["scenarios"].values()):
                raise ValueError(_REPAIR)
        else:
            row.update({key: result[key] for key in ("runs", "trials", "fit", "model_saved")})
            row.update({key: result["validation"][key] for key in ("passed", "accuracy", "abstentions")})
            n, missed = row["trials"], row["abstentions"]
            if (row["model_saved"] is not False or not 0 <= missed <= n or n <= 0
                    or not 0 <= row["accuracy"] <= (n - missed) / n
                    or (row["passed"] and missed == n)):
                raise ValueError(_REPAIR)
        pair[side] = row
    return pair


def _check_install():
    """Smoke-test the installed templates in a temporary folder, without a host."""
    with tempfile.TemporaryDirectory(prefix="mynur-check-") as tmp:
        root = Path(tmp).resolve() / "projects"

        def check(name, **arguments):
            result = call_tool(root, name, arguments)["structuredContent"]
            if not result["ok"]:
                if result["error"]["code"] in ("invalid_scenario", "invalid_preview", "invalid_arguments"):
                    # Only known-good built-in examples reach the install check.
                    raise ValueError(_REPAIR)
                raise ValueError(result["error"]["message"])
            return result

        def mixed(run):
            outcome = run["results"]["mixed"]
            return outcome["stars"], outcome["completed"], outcome["completed_at"]

        check("list_templates")
        comparisons = {}
        for preset in PRESETS:
            check("create_ssvep_project", project_id=preset, preset=preset)
            check("validate_ssvep_project", project_id=preset)
            run = check("simulate_ssvep_project", project_id=preset, scenario="all", preview={"min_score": 1})
            if run["assessment"]["passed"] is not True or run["preview"]["assessment"]["passed"] is not False:
                raise ValueError(f"{preset} 的合成动作对照未通过。{_REPAIR}")
            if preset == "reader":
                comparisons["actions"] = _comparison(run, "actions")
        experiment = check("rehearse_experiment", project_id="reader", preview={"min_score": 1})
        trial = experiment["preview"]
        if (experiment["validation"]["passed"] is not True or experiment["fit"] is not True
                or trial["validation"]["passed"] is not False or trial["fit"] is not False):
            raise ValueError(_REPAIR)
        comparisons["experiment"] = _comparison(experiment, "experiment")
        for game in TITLES:
            check("create_project", project_id=game, template_id=game)
            check("validate_project", project_id=game)
            run = check("simulate_project", project_id=game, scenario="all", preview={"threshold": 0.85})
            if mixed(run) != (5, True, 22) or mixed(run["preview"]) != (4, False, None):
                raise ValueError(f"{game} 的原作和试算对照未通过。{_REPAIR}")
            if game == "lighthouse":
                comparisons["game"] = _comparison(run, "game")
        return {
            "ok": True, "version": VERSION, "origin": "synthetic",
            "device_checked": False, "model_saved": False,
            "tools": [tool["name"] for tool in TOOLS], "prompts": list(PROMPTS),
            "comparisons": comparisons,
        }


def _check_text(report):
    pairs = report["comparisons"]
    lines = [
        "临时示例中，试算提高了门槛。结果符合预期。",
        "仅试算组的游戏未通关，动作自检和按轮验证未通过。",
    ]
    names = {"sequence": "依次选中", "idle": "空闲", "dropout": "断流恢复", "ambiguous": "双目标"}
    page_names = {"previous": "上一页", "next": "下一页"}
    for side, label in (("saved", "原作"), ("preview", "试算")):
        game = pairs["game"][side]
        actions = pairs["actions"][side]
        marked = pairs["experiment"][side]
        status = f"第 {game['completed_at']} 秒完成" if game["completed"] else "未完成"
        failed = [names.get(key, key) for key, item in actions["scenarios"].items() if not item["passed"]]
        count = len(actions["scenarios"])
        detail = f"，未通过的场景为{'、'.join(failed)}" if failed else ""
        # A passing scenario can legitimately be silent. Show what would be
        # issued, grouping identical sequences rather than counting page turns.
        groups = {}
        for key, item in actions["scenarios"].items():
            groups.setdefault(tuple(item["commands"]), []).append(names.get(key, key))
        sequences = []
        for commands, cases in groups.items():
            group = f"全部 {count} 个场景" if len(cases) == count else "、".join(cases)
            steps = " → ".join(page_names[c] for c in commands) or "无命令"
            sequences.append(f"    {group}　{steps}")
        fit = "已在内存拟合" if marked["fit"] else "未拟合最终模型"
        lines.extend([
            "",
            f"{label} · 灯塔门槛 {game['threshold']:.0%}，翻页器最低得分 {actions['min_score']:g}",
            f"  灯塔综合演示  {game['stars']}/{game['goal']} 星，{status}",
            f"  翻页动作自检  {count - len(failed)}/{count} 项通过{detail}",
            *sequences,
            f"  按轮验证  正确率 {marked['accuracy']:.0%}，拒判 "
            f"{marked['abstentions']}/{marked['trials']} 次",
            f"            {fit}",
        ])
    lines.extend(["空闲和双目标都应保持静默。自检未实际翻页。", "带标记实验单独验证，未保存模型。"])
    return "\n".join(lines)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Unknown arguments and invalid choices can contain fragments of local paths.
        super().error("Check the options and quote the entire absolute path after --output-root.")

    def fail(self, safe_message):
        super().error(safe_message)


def main(argv=None):
    parser = _Parser(prog="server.py", description=__doc__, allow_abbrev=False, exit_on_error=False)
    parser.add_argument("--output-root", type=Path,
                        help="Absolute parent of project folders. For Projects/harbor/index.html, choose Projects.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--print-config", choices=("codex", "json"),
                      help="Print one configuration entry. No settings will be changed.")
    mode.add_argument("--check", action="store_true",
                      help="Test the installed templates with synthetic signals, then exit")
    parser.add_argument("--report", choices=("text", "json"),
                        help="Show saved and preview results for the temporary --check examples")
    try:
        options = parser.parse_args(argv)
    except argparse.ArgumentError as exc:
        if exc.argument_name == "--report":
            parser.fail("请运行 python server.py --check --report text，需要 JSON 时将 text 换成 json。"
                        " Use --check --report text or --check --report json.")
        parser.error("")  # Never forward raw argument values.
    if options.report and not options.check:
        parser.fail("--report requires --check.")
    if sys.stdout is None or (sys.stdin is None and not (options.check or options.print_config)):
        parser.fail("Missing standard streams. Use a terminal or configure the host to use python.exe.")
    if options.check or options.print_config:
        sys.stdout.reconfigure(encoding="utf-8")
        try:
            if options.check:
                if options.output_root is not None:
                    parser.fail("--check uses temporary projects. Omit --output-root.")
                try:
                    report = _check_install()
                    if options.report == "json":
                        print(encode(report))
                        return
                    detail = _check_text(report) if options.report == "text" else ""
                except (KeyError, TypeError):
                    # A mixed installation can still return an older response shape.
                    parser.fail(_REPAIR)
                print(f"MyNur {VERSION} OK · {len(TOOLS)} tools · {len(PROMPTS)} prompts\n"
                      "安装自检通过。已核对游戏、动作和带标记实验的合成示例及只读试算（preview）。"
                      "未连接设备或 AI 客户端。")
                if detail:
                    print(detail)
            else:
                root = options.output_root or Path.home() / "MyNur" / "Projects"
                print(_configuration(options.print_config, root))
        except OSError:
            parser.fail("Cannot check local files. Verify access to the installation and temporary directory.")
        except (ToolError, ValueError) as exc:
            parser.fail(str(exc))
        return
    if options.output_root is None:
        parser.fail("Provide --output-root to serve, --check to test or --print-config to set up.")
    serve(options.output_root, sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    main()
