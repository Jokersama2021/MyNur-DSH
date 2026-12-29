# SPDX-License-Identifier: Apache-2.0
"""Collect local CCA features for an independently operated trial schedule."""

from . import preflight
from .paradigm import validate_plan


def _dataset(plan, epochs):
    trials = []
    for trial, rows in zip(plan["trials"], epochs, strict=True):
        scores = preflight._window_scores(rows, plan["config"])
        trials.append(dict(trial, scores=scores))
    return dict(schema=1, origin="local", plan=plan, trials=trials)


def scores_from_epochs(plan, config, epochs) -> dict:
    """Score externally aligned local EEG windows in plan order, in microvolts.

    Supply one full time-major window per trial, in configured channel order.
    The caller owns timing and alignment. No stream is opened.
    """
    clean = validate_plan(plan, config)
    try:
        return _dataset(clean, epochs)
    except (ValueError, TypeError, ArithmeticError):
        raise ValueError("请按计划顺序为每个试次提供一个完整、有效的微伏采样窗口。") from None


def collect(plan, config, source_id: str, *, ready) -> dict:
    """Check the source, then open a fresh subscription after each confirmation.

    ready(trial) must return True. A target is the operator's planned label,
    with no automatic measurement of onset or verification of timing.
    """
    clean = validate_plan(plan, config)
    cfg = clean["config"]
    if not callable(ready):
        raise ValueError("请提供逐试次确认函数。")
    status = preflight.check_source(cfg, source_id)
    if status["passed"] is not True:
        raise ValueError(status["reason"])

    def windows():
        for trial in clean["trials"]:
            if ready(dict(trial)) is not True:
                raise ValueError("未确认试次，采集已取消。")
            yield preflight.take_window(cfg, source_id, trial=True)

    return _dataset(clean, windows())
