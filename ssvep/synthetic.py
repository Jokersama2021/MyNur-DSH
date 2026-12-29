# SPDX-License-Identifier: Apache-2.0
"""Deterministic synthetic inputs for exercising the complete controller offline."""

from math import sin, sqrt, tau
from random import Random

from .decision import Controller
from .settings import normalize


SCENARIOS = ("sequence", "idle", "dropout", "ambiguous")


def _timing(cfg):
    # Count samples, not seconds: e.g. 1.08 / 0.12 rounds above 9.
    rate = cfg["sample_rate_hz"]
    window = round(rate * cfg["window_s"])
    size = round(rate * cfg["step_s"])
    return size, (window - 1) // size  # Full steps before the first scored window.


def steps(config, scenario="sequence"):
    """Yield step-sized blocks in microvolts, with explicit gaps between trials."""
    if scenario not in SCENARIOS:
        raise ValueError("Unknown synthetic scenario")
    cfg = normalize(config)
    rate = cfg["sample_rate_hz"]
    size, warmup = _timing(cfg)
    # Fill one window, confirm the target, then show one held frame.
    count = warmup + cfg["confirm_windows"] + 1
    frequencies = cfg["frequencies_hz"]
    if scenario == "sequence":
        trials = [(f,) for f in frequencies]
    elif scenario == "dropout":
        trials = [(frequencies[0],), (frequencies[1],)]
    elif scenario == "ambiguous":
        trials = [frequencies[:2]]
    else:
        trials = [()]

    rng = Random(1729)
    channels = range(len(cfg["channels"]))
    for trial, tones in enumerate(trials):
        if trial:
            for _ in range(3 if scenario == "dropout" else 1):
                yield None
        gain = 12.0 / sqrt(max(1, len(tones)))
        for start in range(0, count * size, size):
            rows = []
            for i in range(start, start + size):
                t = i / rate
                # Keep competing tones in the same mixture on every channel.
                # Otherwise CCA could isolate one of them by combining channels.
                wave = gain * sum(sin(tau * f * t) for f in tones)
                rows.append([
                    3.0 + ch + 0.1 * t + (1 + 0.05 * ch) * wave + rng.uniform(-1.5, 1.5)
                    for ch in channels
                ])
            yield rows


def run_demo(config, scenario="sequence") -> list[dict]:
    """Run the same rolling-window and confirmation logic as a live input source."""
    controller = Controller(config)
    return [controller.push(block) for block in steps(config, scenario)]


def _check_frames(cfg, scenario, frames, expected, commands):
    """Check when each event occurred, even if the final command list is correct."""
    _, warmup = _timing(cfg)
    needed = cfg["confirm_windows"]
    warming = [("warming", None, 0)] * warmup
    trace = [(f["state"], f["candidate"], f["streak"]) for f in frames]
    issues = []
    if any((f["state"] == "active") != (f["command"] is not None) for f in frames):
        issues.append("命令只能在首次确认时发出一次。")

    if not expected:
        label = "空闲" if scenario == "idle" else "双目标"
        if commands:
            issues.append(f"{label}输入触发了命令，请检查 min_score 和 min_margin。")
        elif trace != warming + [("uncertain", None, 0)] * (needed + 1):
            issues.append(f"{label}输入未在完整窗口上持续拒判，请核对判定门槛。")
        return issues

    if commands != expected:
        if not commands:
            issues.append("没有触发目标命令，请检查 min_score 和 min_margin。")
        else:
            issues.append("命令的顺序或次数与配置不符。")
    if any(f["state"] == "dropout" and (f["command"] is not None or f["scores"]
           or f["score"] is not None or f["margin"] is not None) for f in frames):
        issues.append("断流期间应清空得分且不发命令。")

    target_trace = []
    for index, command in enumerate(expected):
        if index:
            target_trace.extend([("dropout", None, 0)] * (3 if scenario == "dropout" else 1))
        target_trace.extend(warming)
        target_trace.extend(("confirming", command, i) for i in range(1, needed))
        target_trace.extend([("active", command, needed), ("held", command, needed)])
    if trace != target_trace and commands:
        if scenario == "dropout":
            issues.append("请检查断流复位、恢复后重新积满窗口及连续确认的过程。")
        else:
            issues.append("每个目标都应先积满窗口并连续确认，持续选中时保持且不重复触发。")
    return issues


def assess_controls(config) -> dict:
    """Exercise this configuration only, with no control code, devices or real samples."""
    cfg = normalize(config)
    expected = {"sequence": cfg["commands"], "dropout": cfg["commands"][:2],
                "idle": [], "ambiguous": []}
    scenarios = {}
    for name in SCENARIOS:
        frames = run_demo(cfg, name)
        commands = [f["command"] for f in frames if f["command"] is not None]
        issues = _check_frames(cfg, name, frames, expected[name], commands)
        scenarios[name] = dict(passed=not issues, expected=expected[name], commands=commands, issues=issues)
    return dict(passed=all(s["passed"] for s in scenarios.values()), scenarios=scenarios, synthetic=True)
