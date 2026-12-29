# SPDX-License-Identifier: Apache-2.0
"""Reproducible trial schedules and offline synthetic CCA features."""

from math import sin, tau
from random import Random

from .settings import DEFAULTS, normalize


def _same(actual, expected):
    """Compare JSON structures without treating True, 1 and 1.0 as identical."""
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, dict):
        return (actual.keys() == expected.keys()
                and all(_same(actual[k], v) for k, v in expected.items()))
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(map(_same, actual, expected))
    return actual == expected


def _schedule(count, runs, repeats, seed):
    rng = Random(seed)
    for run in range(1, runs + 1):
        targets = list(range(count)) * repeats
        rng.shuffle(targets)
        for trial, target in enumerate(targets, 1):
            yield run, trial, target


def make_plan(config, *, markers=True, runs=3, repeats=1, seed=42) -> dict:
    """Shuffle a balanced set of targets per run. Trial numbers restart at one."""
    if type(config) is not dict or config.keys() != DEFAULTS.keys():
        raise ValueError("需要完整的实验配置。")
    cfg = normalize(config)
    if type(markers) is not bool:
        raise ValueError("markers 必须是布尔值。")
    for name, value, low, high in (("runs", runs, 1, 10), ("repeats", repeats, 1, 5),
                                   ("seed", seed, 0, 2147483647)):
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{name} 必须是 {low} 到 {high} 之间的整数。")
    trials = [
        dict(run=run, trial=trial, target=target if markers else None)
        for run, trial, target in _schedule(len(cfg["commands"]), runs, repeats, seed)
    ]
    return dict(schema=1, config=cfg, markers=markers, runs=runs, repeats=repeats,
                seed=seed, trials=trials)


def validate_plan(plan, config) -> dict:
    """Recreate a plan from its parameters and the current configuration."""
    if type(plan) is not dict:
        raise ValueError("实验计划必须是 JSON 对象。")
    clean = make_plan(config, markers=plan.get("markers"), runs=plan.get("runs"),
                      repeats=plan.get("repeats"), seed=plan.get("seed"))
    if not _same(plan, clean):
        raise ValueError("实验计划与配置或试次顺序不符，请重新生成计划。")
    return clean


def _window(cfg, target, rng):
    """Build one independent trial with a fresh phase, channel gains and noise."""
    rate = cfg["sample_rate_hz"]
    omega = tau * cfg["frequencies_hz"][target] / rate
    phase = rng.uniform(0, tau)
    gains = [rng.uniform(8, 15) for _ in cfg["channels"]]
    rows = []
    for i in range(round(rate * cfg["window_s"])):
        wave = sin(omega * i + phase)
        rows.append([gain * wave + rng.uniform(-3, 3) for gain in gains])
    return rows


def synthetic_dataset(plan, config) -> dict:
    """Compute one real CCA vector per synthetic trial and discard the samples."""
    from . import engine

    clean = validate_plan(plan, config)
    cfg = clean["config"]
    # Keep signal noise independent from the shuffle. Hiding labels leaves the
    # synthetic inputs unchanged, but cannot turn them into training labels.
    rng = Random(f"synthetic-{clean['seed']}")
    order = _schedule(len(cfg["commands"]), clean["runs"], clean["repeats"], clean["seed"])
    trials = []
    for trial, (_, _, target) in zip(clean["trials"], order, strict=True):
        scores = engine.scores(_window(cfg, target, rng), cfg)
        trials.append(dict(trial, scores=scores))
    return dict(schema=1, origin="synthetic", plan=clean, trials=trials)
