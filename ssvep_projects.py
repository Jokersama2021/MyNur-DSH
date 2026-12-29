# SPDX-License-Identifier: Apache-2.0
"""Create standalone projects. No imports from the destination, even for simulation."""

from collections import Counter
import hashlib
import json
from pathlib import Path

from projects import TEMPLATE_HINT, ToolError, _check_directory, _check_root, _project_id, _read_regular, _write_project
from ssvep.settings import DEFAULTS, load_config, normalize
from ssvep.synthetic import SCENARIOS, assess_controls, run_demo


VERSION = "0.3.3-rc.1"
PRESETS = ("grid", "reader")
_ROOT = Path(__file__).resolve().parent
_LIMIT = 96 * 1024
_CONFIG_LIMIT = 16 * 1024
_ENTRY_POINTS = {name: "starter/" + name for name in ("main.py", "selftest.py", "experiment.py")}
# Ship the runtime, not the MCP host, test fixtures or local development files.
_CORE = {
    **{f"ssvep/{name}.py": f"ssvep/{name}.py" for name in (
        "__init__", "settings", "engine", "decision", "live", "synthetic",
        "paradigm", "training", "preflight", "collection",
    )},
    **_ENTRY_POINTS,
    **{name: name for name in ("mynur_signal.py", "requirements-live.txt")},
}
_GUIDES = {"README.md": "starter/README.md", "LICENSE": "LICENSE", "NOTICE": "NOTICE"}
_CONTROLS = {"grid": "starter/controls.py", "reader": "examples/reader/controls.py"}


def catalogue():
    return {
        "presets": list(PRESETS),
        "defaults_preset": "grid",
        "defaults": normalize({}),
        "create_examples": {
            "grid": {"project_id": "maze", "preset": "grid"},
            "reader": {"project_id": "book", "preset": "reader"},
        },
        "scenarios": [*SCENARIOS, "all"],
        "assessment": {"tool": "simulate_ssvep_project", "scenario": "all", "check": "assessment.passed"},
        "editable": ["config.json", "controls.py"],
        "experiments": ["unmarked", "marked"],
        "device_access": False,
    }


def _project_entry(data):
    """Keep package-only guidance out of the standalone 0.3.2 entry points."""
    begin = b"    # BEGIN starter only\n"
    end = b"    # END starter only\n"
    head, _, rest = data.partition(begin)
    guide, _, body = rest.partition(end)
    if (data.count(begin) != 1 or data.count(end) != 1 or not guide.strip()
            or not head.endswith(b"def main(argv=None):\n") or not body.strip()):
        raise ToolError("template_unavailable", "项目入口模板损坏。" + TEMPLATE_HINT)
    return head + body


def _installed(relative):
    try:
        path = _ROOT / relative
        for folder in Path(relative).parents:
            _check_directory(_ROOT / folder)
        data = _read_regular(path, _LIMIT, installed=True)
        data.decode("utf-8")
        if data.strip():
            data = data.replace(b"\r\n", b"\n")
            # Only project the installed source. Inspect submitted files in full.
            return _project_entry(data) if relative in _ENTRY_POINTS.values() else data
    except (OSError, UnicodeError, ToolError):
        pass
    raise ToolError("template_unavailable", "项目模板缺失或损坏。" + TEMPLATE_HINT)


def _parameters(options, preset):
    if preset not in PRESETS:
        raise ToolError("invalid_preset", "请选择 grid 或 reader。")
    if not isinstance(options, dict):
        raise ToolError("invalid_config", "config 必须是 JSON 对象。")
    if preset == "reader":
        try:
            defaults = load_config(_installed("examples/reader/config.json").decode("utf-8"))
        except ValueError:
            raise ToolError("template_unavailable", "阅读器模板缺失或损坏。" + TEMPLATE_HINT) from None
        options = {**defaults, **options}
    try:
        config = normalize(options)
    except ValueError as exc:
        raise ToolError("invalid_config", str(exc)) from None
    _check_adapter(preset, config)
    return config


def _check_adapter(preset, config):
    if preset == "reader" and (config["commands"] != ["previous", "next"]
                               or config["adapter"] != "console"):
        raise ToolError("invalid_config", "阅读器需使用 console 和按顺序排列的 previous、next 两个命令。")


def _create(root, project_id, config, preset):
    # Read the whole allowlist before reserving the destination.
    sources = {**_CORE, **_GUIDES, "controls.py": _CONTROLS[preset]}
    payloads = {target: _installed(source) for target, source in sources.items()}
    payloads["config.json"] = (json.dumps(config, ensure_ascii=False, indent=2,
                                         allow_nan=False) + "\n").encode("utf-8")
    _write_project(root, project_id, payloads, subfolders=("ssvep",))


# One fingerprint per known complete core, never a union of individual files.
# Configuration and the editable controller are checked separately.
_INTERIM_TEMPLATE = "0.3.2-preview"
_PRIOR_CORES = {
    # An untagged build copied three package-only hints. Stable 0.3.2
    # cannot open that variant, so don't report it as the released template.
    "5166c6d3bc0157d32c3d1f8c464412108d2e576c044539733ef5acf230c30b73": _INTERIM_TEMPLATE,
    "d07341cf84671f6bc7ae585fdf4d41723dd3a3c0d3ff3ba6cd3513ee0f1964d4": "0.3.2",
    "6d8a78352b2f0130529079b23d36b4187e8de79260bf3b82f1ca24ab3ad2650e": "0.3.1",
    "c045481993f5e1b823e96ab93b0d0681dd384266590cc2c2327d35368f391c8c": "0.3.0",
    "1f65df096146d72d235dc87fa9ccaf1f054d3e794c052dc165f0cf2147a7848a": "0.2.1",
    "4c72d8c8adbc91941d94331c21f793b66ba3af2f694e0e7b1498a264e03de617": "0.2.0",
}


def _fingerprint(files):
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode("ascii") + b"\0" + hashlib.sha256(files[name]).digest())
    return digest.hexdigest()


def _inspect(root, project_id):
    folder = root / project_id
    try:
        _check_root(root, create=False)
        _check_directory(folder)
    except FileNotFoundError:
        raise ToolError("not_found", "找不到指定作品。请核对输出根目录和作品短名。"
                        "根目录应是作品文件夹的上一级，project_id 只填文件夹名。"
                        "改动根目录后重启服务再核对，勿同名新建。") from None
    try:
        _check_directory(folder / "ssvep")
        data = _read_regular(folder / "config.json", _CONFIG_LIMIT)
        try:
            config = load_config(data.decode("utf-8"))
        except UnicodeError:
            raise ToolError("invalid_config", "请把 config.json 保存为 UTF-8。") from None
        except ValueError as exc:
            raise ToolError("invalid_config", str(exc)) from None
        core = {name: _read_regular(folder / name, _LIMIT).replace(b"\r\n", b"\n")
                for name in _CORE}
        changed = [name for name, source in _CORE.items() if core[name] != _installed(source)]
        version = _PRIOR_CORES.get(_fingerprint(core)) if changed else VERSION
        if version is None:
            raise ToolError("core_changed", f"{changed[0]} 与当前模板不一致。请保留原件，另建项目对照。")
        code = _read_regular(folder / "controls.py", _LIMIT).replace(b"\r\n", b"\n")
        adapter = next((key for key, name in _CONTROLS.items() if code == _installed(name)), "custom")
        _check_adapter(adapter, config)
    except FileNotFoundError:
        raise ToolError("incomplete_project", "请核对输出根目录和作品短名。若是以 index.html 为入口的网页游戏，"
                        "请用 validate_project 核对。若是 SSVEP 项目，请检查配置、控制端和识别文件是否齐全。") from None
    # A blank controller cannot provide Control for an interactive run.
    # Other custom files may declare their own encoding. Do not parse or import them.
    return config, adapter, version, not code.removeprefix(b"\xef\xbb\xbf").strip()


def _simulate(config, scenario):
    if scenario == "all":
        # A successful call can diagnose a configuration that fails the checks.
        return {
            "origin": "synthetic", "scenario": "all", "device_checked": False,
            "assessment": assess_controls(config),
        }
    if scenario not in SCENARIOS:
        raise ToolError("invalid_scenario", "请选择 all、sequence、idle、dropout 或 ambiguous。")
    frames = run_demo(config, scenario)
    return {
        "origin": "synthetic", "scenario": scenario, "steps": len(frames),
        "states": dict(Counter(frame["state"] for frame in frames)),
        "actions": [{"step": i, "command": frame["command"]}
                    for i, frame in enumerate(frames, start=1) if frame["state"] == "active"],
        "device_checked": False,
    }


def _with_preview(name, config, args):
    # Only decision thresholds may change. Both runs use the same seeded
    # samples, including the same targets, timing and labels.
    experiment = name == "rehearse_experiment"
    markers = args.get("markers", True)
    if type(markers) is not bool:
        raise ToolError("invalid_markers", "markers 只能是布尔值 true 或 false。")
    keys = ("min_score", "min_margin")
    preview = args.get("preview", {})
    if not isinstance(preview, dict) or preview.keys() - set(keys):
        raise ToolError("invalid_preview", "preview 只接受最低得分 min_score 和领先分差 min_margin。")
    if preview:
        if not markers:
            raise ToolError("invalid_preview", "无标记演练请省略 preview，或启用标记后再试算。")
        try:
            trial = normalize({**config, **preview})
        except ValueError as exc:
            raise ToolError("invalid_preview", str(exc)) from None

    def run(settings, *, comparison):
        if experiment:
            return _rehearse(settings, markers, comparison=comparison)
        return _simulate(settings, args.get("scenario", "sequence"))

    result = run(config, comparison=False)
    if preview:
        result["preview"] = {key: trial[key] for key in keys}
        result["preview"].update(run(trial, comparison=True))
    return result


def _rehearse(config, markers, *, comparison):
    from ssvep.paradigm import make_plan, synthetic_dataset
    from ssvep.training import fit_validated, mapping_diagnostic, validate_runs

    # Each plan, dataset and report is bound to one configuration. Never
    # relabel earlier trials or apply a preview report to the saved settings.
    plan = make_plan(config, markers=markers)
    data = synthetic_dataset(plan, config)
    result = {
        "origin": "synthetic", "markers": markers, "runs": plan["runs"],
        "trials": len(data["trials"]), "device_checked": False,
        "validation": None, "fit": False, "model_saved": False,
    }
    if not comparison:
        result["local_prerequisites"] = [
            "connect_device", "check_signal_in_studio", "enable_lsl_with_permission", "check_selected_source",
        ]
    if not markers:
        result["next"] = "无标签演练完成。可以用免训练 CCA，监督训练另需带标记的独立轮次。"
        return result
    result["mapping_diagnostic"] = mapping_diagnostic(data, config)
    report = validate_runs(data, config)
    result["validation"] = {key: report[key] for key in (
        "method", "accuracy", "passed", "recall", "confusion", "abstentions",
        "classes", "min_accuracy", "min_recall", "abstentions_by_class",
    )}
    if report["passed"] and not comparison:
        fit_validated(data, config, report)
        result["fit"] = True
        result["next"] = "合成数据已按轮验证并在内存拟合。"
    elif report["passed"]:
        result["next"] = "试算通过按轮验证，未拟合最终模型。"
    else:
        issues = []
        if report["accuracy"] < report["min_accuracy"]:
            issues.append(f"总正确率低于 {report['min_accuracy']:.0%}")
        low = [label for label, recall in zip(report["classes"], report["recall"])
               if recall < report["min_recall"]]
        if low:
            issues.append(f"{'、'.join(low)} 的召回率低于 {report['min_recall']:.0%}")
        result["next"] = "合成验证未通过。" + "。".join(issues) + "。请核对各类的拒判数和混淆矩阵。"
    if not comparison:
        result["next"] += "动作自检请另用 simulate_ssvep_project 的 scenario=all，查看 assessment.passed。"
    return result


def run_ssvep_tool(root, name, args):
    """Run installed code only. Never load a user's recording, report or model."""
    project_id = _project_id(args.get("project_id"))
    if name == "create_ssvep_project":
        adapter = args.get("preset", "grid")
        config = _parameters(args.get("config", {}), adapter)
        _create(root, project_id, config, adapter)
        version = VERSION
        empty_controls = False
    else:
        config, adapter, version, empty_controls = _inspect(root, project_id)
    # Deliberately omit local channel names, custom code, paths and samples.
    result = {
        "ok": True, "project_id": project_id, "entry": project_id + "/main.py",
        "controller": adapter, "controller_executed": False,
        "channel_count": len(config["channels"]),
        "parameters": {key: config[key] for key in DEFAULTS if key != "channels"},
    }
    result["template_version"] = version
    notices = []
    if empty_controls:
        notices.append("controls.py 为空。合成检查不运行控制端。直接运行 main.py 需要 Control，"
                       "请保留作品，先从备份恢复控制端。")
    elif adapter == "custom":
        notices.append("控制端已修改。仅核对内核和参数，未执行或验证 controls.py。")
    if name in ("simulate_ssvep_project", "rehearse_experiment"):
        result["simulation_version"] = VERSION
        if version != VERSION:
            notices.append(f"本次使用插件 {VERSION} 和旧项目配置演练，未执行旧版内核。")
    if version == _INTERIM_TEMPLATE:
        notices.append("这是过渡版项目。若需交给正式版 0.3.2，请保留原件，用原配置另建副本。")
    elif version != VERSION:
        notices.append(f"保留了 {version} 项目。升级请另建目录，再迁移配置和控制端。")
    if notices:
        result["notice"] = "".join(notices)
    try:
        if name == "validate_ssvep_project":
            result.update(valid=True, scope="core_and_config")
        elif name in ("simulate_ssvep_project", "rehearse_experiment"):
            result.update(_with_preview(name, config, args))
        elif name != "create_ssvep_project":
            raise ToolError("invalid_tool", "未知的项目工具。")
    except ValueError:
        raise ToolError("simulation_failed", "合成试跑未完成，请核对频率、通道和窗口设置。") from None
    return result
