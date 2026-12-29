# SPDX-License-Identifier: Apache-2.0
"""One bounded LSL sample check, without recording or controlling the sender."""

from collections import deque
from contextlib import ExitStack

from . import engine, live
from .settings import DEFAULTS, normalize


class _WindowError(ValueError):
    """An operational failure with a message safe to display to the operator."""


def _window_scores(rows, cfg):
    try:
        values = engine.scores(rows, cfg)
    except (ValueError, ArithmeticError):
        raise _WindowError("完整窗口未通过信号检查，请检查输入后重试。") from None
    if (not isinstance(values, list) or len(values) != len(cfg["frequencies_hz"])
            or any(type(v) not in (int, float) or not 0 <= v <= 1 for v in values)):
        raise _WindowError("未获得完整、有效的 CCA 得分。")
    return values


def take_window(config, source_id: str, *, trial: bool = False) -> list:
    """Read the first continuous window from a new subscription, then close it.

    When the step does not divide the window, retain the newest rows, as in
    Controller.push(). Never skip over a gap or retry on another outlet.
    """
    if type(config) is not dict or config.keys() != DEFAULTS.keys():
        raise ValueError("需要完整的实验配置。")
    cfg = normalize(config)
    if not isinstance(source_id, str) or not source_id.strip() or "\0" in source_id:
        raise ValueError("请指定完整的 LSL 来源 ID。")
    count = round(cfg["sample_rate_hz"] * cfg["window_s"])
    step = round(cfg["sample_rate_hz"] * cfg["step_s"])
    rows = deque(maxlen=count)
    try:
        with ExitStack() as cleanup:
            stream = iter(live.live_steps(cfg, source_id, trial=trial))
            if hasattr(stream, "close"):
                cleanup.callback(stream.close)
            for _ in range((count + step - 1) // step):
                block = next(stream, None)
                if block is None:
                    raise _WindowError("样本中断、缺失或过期，请检查输入后重试。")
                try:
                    engine.validate_rows(block, cfg)
                except (ValueError, ArithmeticError):
                    raise _WindowError("采样步长、通道或信号数值异常，请检查输入。") from None
                rows.extend(list(row) for row in block)
    except _WindowError:
        raise
    except (ImportError, RuntimeError, OSError, ValueError, TypeError, ArithmeticError):
        # Library diagnostics may contain paths or source identifiers.
        raise _WindowError("接收失败，请检查 LSL、来源、采样率和通道设置。") from None
    window = list(rows)
    _window_scores(window, cfg)
    return window


def check_source(config, source_id: str) -> dict:
    """Check reception and numeric validity only, without evaluating device status."""
    try:
        window = take_window(config, source_id)
    except _WindowError as exc:
        return dict(passed=False, reason=str(exc), samples=0)
    return dict(passed=True, reason="已收到一个连续窗口，样本数值检查通过。", samples=len(window))
