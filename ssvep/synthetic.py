# SPDX-License-Identifier: Apache-2.0
"""Deterministic synthetic inputs for exercising the complete controller offline."""

from math import sin, sqrt, tau
from random import Random

from .decision import Controller
from .settings import normalize


SCENARIOS = ("sequence", "idle", "dropout", "ambiguous")


def steps(config, scenario="sequence"):
    """Yield step-sized blocks in microvolts, with explicit gaps between trials."""
    if scenario not in SCENARIOS:
        raise ValueError("Unknown synthetic scenario")
    cfg = normalize(config)
    rate = cfg["sample_rate_hz"]
    window = round(rate * cfg["window_s"])
    size = round(rate * cfg["step_s"])
    # Fill one window, confirm the target, then show one held frame.
    count = (window + size - 1) // size + cfg["confirm_windows"]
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
