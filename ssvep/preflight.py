# SPDX-License-Identifier: Apache-2.0
"""One bounded LSL sample check, without recording or controlling the sender."""

from collections import deque
from contextlib import ExitStack
import json
from math import ceil
from threading import Event

from . import engine, live
from .settings import DEFAULTS, SETTINGS_SCHEMA, normalize


class _WindowError(ValueError):
    """An operational failure with a message safe to display to the operator."""


class _SourceError(_WindowError):
    """The live adapter rejected the selected source before reading a window."""


def _source_advice(config, source_id):
    # Only the explicit local check asks for advice. Confirm current metadata
    # for this ID alone. Never reopen a sample stream or try another source.
    try:
        import mynur_signal as signal

        lsl = signal._pylsl()
        source = signal._resolve_source(lsl, source_id, Event())
        with signal._connect(lsl, source, 0.5) as (_, info, columns):
            rate = info.nominal_srate()
            if rate != source.nominal_srate() or info.channel_count() != source.channel_count():
                return "来源信息已改变，请在 Studio 核对共享设置后重试。"
    except (ImportError, AttributeError, TypeError):
        return "无法读取来源信息。请检查 pylsl 和 liblsl，并使用同一版本的完整项目。"
    except (OSError, RuntimeError, ValueError, ArithmeticError):
        return ("未能确认唯一的 EEG 来源和通道信息。请在本机运行 python main.py --list-sources，"
                "核对 Studio 共享状态和完整来源 ID，排除重复 ID。")

    limits = SETTINGS_SCHEMA["properties"]["sample_rate_hz"]
    if rate != int(rate) or not limits["minimum"] <= rate <= limits["maximum"]:
        return (f"项目要求 {limits['minimum']} 到 {limits['maximum']} Hz 的整数采样率。"
                "请在 Studio 核对设备实际支持的采样率，再选择兼容来源。")

    labels = [s for s in columns if len(s) <= 32 and s.isprintable() and source_id not in s]
    if not labels:
        return "没有可用通道。请在 Studio 共享名称唯一、长度不超过 32 的微伏 EEG 列，排除触发和 IMU 列。"

    changes = {}
    rate = int(rate)
    if rate != config["sample_rate_hz"]:
        changes["sample_rate_hz"] = rate
        for key in ("window_s", "step_s"):
            duration = config[key]
            if round(duration * rate) / rate != duration:
                changes[key] = ceil(duration * rate) / rate
    wanted = config["channels"]
    if any(name not in labels for name in wanted):
        spare = iter(name for name in labels if name not in wanted)
        chosen = [name if name in labels else next(spare, None) for name in wanted]
        changes["channels"] = [name for name in chosen if name is not None]
    if not changes:
        return "当前采样率和通道已匹配。请重新确认来源、数据连续性和项目版本。"
    try:
        normalize({**config, **changes})
    except ValueError:
        return (f"当前来源为 {rate} Hz，无法保留原实验参数。请核对 frequencies_hz 和 harmonics，"
                "每个目标的最高倍频都须低于采样率的一半，或另选兼容来源。")
    fields = json.dumps(changes, ensure_ascii=False)
    return ("请先在 Studio 核对采样率和电极接线。以下是本机 config.json 的修改建议，"
            "只更新同名字段，保留其余设置。没有自动改动文件。修改后请重新检查并生成新计划。\n" + fields)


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
    except ValueError:
        raise _SourceError("接收失败，请检查 LSL、来源、采样率和通道设置。") from None
    except (AttributeError, TypeError):
        raise _WindowError("无法调用接收接口。请检查 pylsl，并使用同一版本的完整项目。") from None
    except (ImportError, RuntimeError, OSError, ArithmeticError):
        # Library diagnostics may contain paths or source identifiers.
        raise _WindowError("接收失败，请检查 LSL、来源、采样率和通道设置。") from None
    window = list(rows)
    _window_scores(window, cfg)
    return window


def check_source(config, source_id: str, *, local_advice=False) -> dict:
    """Check reception and numeric validity only, without evaluating device status."""
    try:
        window = take_window(config, source_id)
    except _WindowError as exc:
        reason = str(exc)
        if local_advice and isinstance(exc, _SourceError):
            reason = _source_advice(config, source_id)
        return dict(passed=False, reason=reason, samples=0)
    return dict(passed=True, reason="已收到一个连续窗口，样本数值检查通过。", samples=len(window))
