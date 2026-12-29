# SPDX-License-Identifier: Apache-2.0
"""用合成数据检查判定流程，不加载 controls.py 或连接 LSL。"""

from math import ceil
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent


def _check_defaults(config):
    from ssvep.synthetic import run_demo

    commands = config["commands"]
    expected = {"sequence": commands, "idle": [], "ambiguous": [], "dropout": commands[:2]}
    for scenario, wanted in expected.items():
        frames = run_demo(config, scenario)
        actions = [f["command"] for f in frames if f["command"] is not None]
        states = [f["state"] for f in frames]
        if actions != wanted or any((f["state"] == "active") != (f["command"] is not None) for f in frames):
            raise ValueError(f"{scenario} 的触发顺序异常。")
        if not wanted and "uncertain" not in states:
            raise ValueError(f"{scenario} 未完成判定。")
        if scenario == "sequence" and "held" not in states:
            raise ValueError("未观察到持续选中。")
        if scenario == "dropout":
            if "dropout" not in states:
                raise ValueError("未观察到断流。")
            last_gap = max(i for i, state in enumerate(states) if state == "dropout")
            warmup = ceil(config["window_s"] / config["step_s"]) - 1
            fresh = ["warming"] * warmup + ["confirming"] * (config["confirm_windows"] - 1) + ["active"]
            if states[last_gap + 1:last_gap + 1 + len(fresh)] != fresh:
                raise ValueError("断流后没有重新积累和确认。")
        print(f"  通过   {scenario:<10}   " + (" → ".join(actions) or "无动作"))


def main():
    from ssvep.settings import load_config, normalize
    from ssvep.synthetic import run_demo

    try:
        config = load_config((ROOT / "config.json").read_text(encoding="utf-8"))
        defaults = normalize({})
        print("MyNur SSVEP  |  默认参数 · 合成自检")
        _check_defaults(defaults)
        if config != defaults:
            # A deliberately high threshold may suppress every custom target.
            actions = [f["command"] for f in run_demo(config) if f["command"] is not None]
            print("当前配置的合成结果   " + (" → ".join(actions) or "无动作，请检查阈值和领先要求。"))
    except (OSError, ValueError) as exc:
        print(f"自检未通过。{exc}", file=sys.stderr)
        return 1
    print("自检通过。仅验证软件流程，不评估真实信号或控制效果。")
    return 0


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    for console in (sys.stdout, sys.stderr):
        console.reconfigure(encoding="utf-8")
    raise SystemExit(main())
