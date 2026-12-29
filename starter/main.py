# SPDX-License-Identifier: Apache-2.0
"""MyNur SSVEP 控制示例。直接运行即可体验合成数据，无需安装依赖。"""

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent


def _intro(config, scenario):
    if scenario is None:
        print("MyNur SSVEP  |  实时 LSL 输入  |  按 Ctrl+C 停止")
        print("仅用正常采集。测阻抗前先停止接收，测试波也可能触发动作。")
    else:
        names = {"sequence": "依次选择", "idle": "无目标", "dropout": "中途断流", "ambiguous": "目标竞争"}
        print(f"MyNur SSVEP  |  合成演示 · {names[scenario]}  |  无闪烁刺激，不连接设备")
    pairs = zip(config["frequencies_hz"], config["commands"])
    print("目标   " + "    ".join(f"{freq:g} Hz → {cmd}" for freq, cmd in pairs))
    print(f"判定   每 {config['step_s']:g} 秒更新一次，使用最近 {config['window_s']:g} 秒数据，"
          f"连续 {config['confirm_windows']} 次达到条件才触发。", flush=True)


def _reading(value, minimum):
    # Preserve the full value when rounding could hide a threshold crossing.
    return str(value) if abs(value - minimum) < 1e-6 else f"{value:.6f}"


def _status(frame, config, scenario):
    state = frame["state"]
    if state == "warming":
        return "正在积累连续样本"
    if state == "dropout":
        return "切换目标，清空旧窗口" if scenario == "sequence" else "信号中断，停止动作并清空旧窗口"
    if state == "invalid":
        return "样本无效，停止动作并重新积累"
    if state == "held":
        return "持续选中，不重复触发"
    if state == "confirming":
        return f"候选 {frame['candidate']}   {frame['streak']}/{config['confirm_windows']}"
    score, margin = frame["score"], frame["margin"]
    minimum, gap = config["min_score"], config["min_margin"]
    detail = f"CCA 得分 {_reading(score, minimum)}   分差 {_reading(margin, gap)}"
    if state == "uncertain":
        reasons = []
        if score < minimum:
            reasons.append(f"得分低于 {minimum}")
        if margin < gap:
            reasons.append(f"分差低于 {gap}")
        if not reasons:
            # An exact decimal gap can round up to the threshold in the frame.
            reasons.append(f"分差略低于 {gap}（显示值已舍入）")
        return "、".join(reasons) + "，不触发   " + detail
    return "已确认   " + detail


def _run(config, stream, *, scenario, jsonl):
    from ssvep.decision import Controller

    with ExitStack() as cleanup:
        if hasattr(stream, "close"):
            cleanup.callback(stream.close)
        controller = Controller(config)
        frames = (controller.push(rows) for rows in stream)
        if jsonl:
            for frame in frames:
                print(json.dumps(frame, allow_nan=False, separators=(",", ":")), flush=True)
            return

        from controls import Control

        _intro(config, scenario)
        output = Control(config)
        # ExitStack runs callbacks in reverse order, even after an exception.
        cleanup.callback(output.close)
        cleanup.callback(output.on_neutral)
        output.on_neutral()
        previous = None
        sent = 0
        route = []
        for index, frame in enumerate(frames, 1):
            state = frame["state"]
            if state not in ("active", "held"):
                output.on_neutral()
            if state != previous or state in ("active", "confirming"):
                print(f"  {index:02d}   {_status(frame, config, scenario)}", flush=True)
            if state == "active":
                output.on_command(frame["command"])
                sent += 1
                if scenario is not None:
                    route.append(frame["command"])
            previous = state

    print(f"结束   共发出 {sent} 条命令。" + " → ".join(route))
    if scenario == "sequence":
        print("下一步   先进入项目目录，再运行 python main.py --scenario dropout，或修改 controls.py。")


def main(argv=None):
    # BEGIN starter only
    if not (ROOT / "ssvep" / "__init__.py").is_file():
        print("请进入带有 config.json 和 ssvep 文件夹的完整项目。"
              "如果你在 starter 模板中，请回到上一级运行 python create_ssvep.py compass。", file=sys.stderr)
        return 2
    # END starter only
    from ssvep.settings import read_project_config
    from ssvep.synthetic import SCENARIOS, steps

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--scenario", choices=SCENARIOS, help="选择合成场景，默认 sequence")
    mode.add_argument("--list-sources", action="store_true", help="发现本机可用的 LSL 来源，输出 JSON")
    mode.add_argument("--live", metavar="SOURCE_ID", help="仅连接指定的完整 LSL 来源 ID")
    parser.add_argument("--jsonl", action="store_true", help="只输出逐帧 JSON，跳过 controls.py")
    args = parser.parse_args(argv)
    if args.live is not None and not args.live.strip():
        parser.error("--live 需要完整的来源 ID。")
    if args.list_sources and args.jsonl:
        parser.error("--jsonl 仅用于合成演示或实时输入。")

    if not args.list_sources:
        try:
            config = read_project_config(ROOT)
        except ValueError as exc:
            parser.error(str(exc))
    try:
        if args.list_sources:
            from mynur_signal import list_sources

            print(json.dumps(list_sources(), ensure_ascii=False, allow_nan=False))
            return 0
        if args.live is not None:
            from ssvep.live import live_steps

            stream = live_steps(config, args.live)
            scenario = None
        else:
            scenario = args.scenario or "sequence"
            stream = steps(config, scenario)
        _run(config, stream, scenario=scenario, jsonl=args.jsonl)
    except KeyboardInterrupt:
        print("已停止。", file=sys.stderr)
        return 130
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        if args.live is not None or args.list_sources:
            print("实时运行中止。请检查 pylsl、liblsl、来源 ID、通道名和采样率。", file=sys.stderr)
        else:
            print(f"合成演示中止。请检查 controls.py 和项目文件。{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    for console in (sys.stdout, sys.stderr):
        console.reconfigure(encoding="utf-8")
    raise SystemExit(main())
