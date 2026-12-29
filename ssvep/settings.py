# SPDX-License-Identifier: Apache-2.0
"""Shared, dependency-free validation for generated and local SSVEP projects."""

from copy import deepcopy
from fractions import Fraction
from pathlib import Path
import json
import re


DEFAULTS = {
    "sample_rate_hz": 250,
    "channels": ["CH1", "CH2"],
    "frequencies_hz": [8, 10, 12, 15],
    "commands": ["left", "right", "up", "down"],
    "window_s": 2,
    "step_s": 0.5,
    "harmonics": 2,
    "min_score": 0.55,
    "min_margin": 0.10,
    "confirm_windows": 2,
    "adapter": "grid",
}

_RESERVED = ("neutral", "idle", "idles")
_COMMAND = r"^[a-z][a-z0-9_-]{0,23}$"
_NUMBERS = {
    "sample_rate_hz": {"type": "integer", "minimum": 100, "maximum": 2048},
    "window_s": {"type": "number", "minimum": 1, "maximum": 4},
    "step_s": {"type": "number", "minimum": 0.1, "maximum": 1},
    "harmonics": {"type": "integer", "minimum": 1, "maximum": 3},
    "min_score": {"type": "number", "exclusiveMinimum": 0, "maximum": 1},
    "min_margin": {"type": "number", "exclusiveMinimum": 0, "maximum": 1},
    "confirm_windows": {"type": "integer", "minimum": 1, "maximum": 5},
}
_FREQUENCY = {"type": "number", "minimum": 5, "maximum": 45}
_FIELDS = {
    **_NUMBERS,
    "channels": {
        "type": "array", "minItems": 1, "maxItems": 8, "uniqueItems": True,
        "items": {"type": "string", "minLength": 1, "maxLength": 32,
                  "pattern": r"^\S(?:.*\S)?$", "not": {"pattern": r"[\u0000-\u001f\u007f-\u009f]"}},
        "description": "按采集顺序填写不重复的可打印通道名，首尾不留空白。",
    },
    "frequencies_hz": {
        "type": "array", "minItems": 2, "maxItems": 6, "uniqueItems": True,
        "items": _FREQUENCY,
        "description": "目标频率及其谐波需低于采样率的一半，互相至少相隔 1/window_s Hz。",
    },
    "commands": {
        "type": "array", "minItems": 2, "maxItems": 6, "uniqueItems": True,
        "items": {"type": "string", "pattern": _COMMAND, "maxLength": 24,
                  "not": {"enum": list(_RESERVED)}},
        "description": "与频率逐一对应。只填 2 或 3 个频率时，默认取前 2 或 3 个方向。",
    },
    "adapter": {
        "type": "string", "enum": ["grid", "console"],
        "description": "grid 支持 left、right、up、down。console 仅以文本显示自定义命令。",
    },
}
SETTINGS_SCHEMA = {
    "type": "object",
    "description": "可只填写要修改的参数。window_s 与 step_s 乘以采样率都必须是整数。",
    "properties": {key: {**deepcopy(_FIELDS[key]), "default": deepcopy(value)}
                   for key, value in DEFAULTS.items()},
    "required": [],
    "additionalProperties": False,
    # An omitted adapter comes from the preset. In particular reader uses console.
    "if": {"required": ["adapter"], "properties": {"adapter": {"const": "grid"}}},
    "then": {"properties": {
        "commands": {"items": {"enum": DEFAULTS["commands"].copy()}},
        "frequencies_hz": {"maxItems": 4},
    }},
}


def _number(key, value, rule):
    integer = rule["type"] == "integer"
    valid_type = type(value) is int if integer else type(value) in (int, float)
    upper = rule["maximum"]
    if "exclusiveMinimum" in rule:
        if not valid_type or not 0 < value <= upper:
            raise ValueError(f"{key} 必须是大于 0 且不超过 {upper} 的数字。")
    elif not valid_type or not rule["minimum"] <= value <= upper:
        kind = "整数" if integer else "数字"
        raise ValueError(f"{key} 必须是 {rule['minimum']} 到 {upper} 之间的{kind}。")


def _check_references(config):
    rate = config["sample_rate_hz"]
    window = config["window_s"]
    for key in ("window_s", "step_s"):
        # Convert the nearest whole sample count back to seconds. For example,
        # 0.29 * 100 rounds a little below 29, but 29 / 100 equals 0.29.
        count = round(config[key] * rate)
        if count / rate != config[key]:
            raise ValueError(f"{key} 乘以 sample_rate_hz 必须得到整数个采样点。")
    if config["step_s"] > window:
        raise ValueError("step_s 不能超过 window_s。")

    # Compare decimal frequencies exactly, including harmonic-to-harmonic pairs.
    references = []
    for index, frequency in enumerate(config["frequencies_hz"]):
        _number(f"frequencies_hz[{index}]", frequency, _FREQUENCY)
        fundamental = Fraction(str(frequency))
        for harmonic in range(1, config["harmonics"] + 1):
            position = fundamental * harmonic
            if 2 * position >= rate:
                raise ValueError(f"frequencies_hz[{index}] 的 {harmonic} 倍频必须低于 "
                                 "sample_rate_hz 的一半，请降低频率或 harmonics。")
            references.append((position, index, harmonic))
    references.sort()
    spacing = Fraction(rate, round(rate * window))
    for (left, i, h), (right, j, k) in zip(references, references[1:]):
        if right - left < spacing:
            raise ValueError(f"frequencies_hz[{i}] 的 {h} 倍频与 [{j}] 的 {k} 倍频过近。"
                             "请调整目标频率或 harmonics，间隔需至少为 1/window_s Hz。")


def normalize(options: dict) -> dict:
    """Check a partial configuration and return an independent full configuration."""
    if not isinstance(options, dict):
        raise ValueError("配置必须是 JSON 对象。")
    if "source_id" in options:
        raise ValueError("请从配置中删除 source_id。实时源由本地启动时单独选择。")
    if options.keys() - DEFAULTS.keys():
        raise ValueError("配置含有未知字段。可用字段为 " + "、".join(DEFAULTS) + "。")
    config = {**DEFAULTS, **options}
    for key, rule in _NUMBERS.items():
        _number(key, config[key], rule)

    channels = config["channels"]
    if not isinstance(channels, list) or not 1 <= len(channels) <= 8:
        raise ValueError("channels 必须是包含 1 到 8 个通道名的列表。")
    for index, name in enumerate(channels):
        if (not isinstance(name, str) or not 1 <= len(name) <= 32
                or not name.isprintable() or name != name.strip()):
            raise ValueError(f"channels[{index}] 需要 1 到 32 个可打印字符，首尾不能有空白。")
    if len(set(channels)) != len(channels):
        raise ValueError("channels 中的通道名不能重复。")

    frequencies = config["frequencies_hz"]
    if not isinstance(frequencies, list) or not 2 <= len(frequencies) <= 6:
        raise ValueError("frequencies_hz 必须是包含 2 到 6 个目标频率的列表。")
    _check_references(config)
    if config["adapter"] not in ("grid", "console"):
        raise ValueError("adapter 只能是 grid 或 console。")
    if len(frequencies) > 4 and config["adapter"] == "grid":
        raise ValueError("grid 仅有四个方向。超过四个目标请将 adapter 设为 console 并逐一填写 commands。")
    if "commands" not in options:
        config["commands"] = DEFAULTS["commands"][:len(frequencies)]
    commands = config["commands"]
    if not isinstance(commands, list) or len(commands) != len(frequencies):
        raise ValueError("commands 需要按 frequencies_hz 的顺序为每个目标指定一个命令。")
    for index, name in enumerate(commands):
        if not isinstance(name, str) or not re.fullmatch(_COMMAND, name):
            raise ValueError(f"commands[{index}] 需以小写字母开头，限 1 到 24 个小写字母、数字、_ 或 -。")
        if name in _RESERVED:
            raise ValueError(f"commands[{index}] 不能使用保留词 " + "、".join(_RESERVED) + "。")
    if len(set(commands)) != len(commands):
        raise ValueError("commands 中的命令不能重复。")
    if config["adapter"] == "grid" and not set(commands) <= set(DEFAULTS["commands"]):
        raise ValueError("grid 的 commands 仅支持 left、right、up、down。自定义命令请将 adapter 设为 console。")
    return deepcopy(config)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            field = key if key in DEFAULTS else "配置字段"
            raise ValueError(f"{field} 重复，请只保留一次。")
        result[key] = value
    return result


def _nonfinite(_):
    raise ValueError("配置中的数字必须有限，不能使用 NaN 或 Infinity。")


def _json_integer(token):
    try:
        return int(token)
    except ValueError:
        raise ValueError("配置中的整数过长，请检查参数范围。") from None


def load_config(text: str) -> dict:
    """Load JSON text with at most one leading UTF-8 BOM from a text editor."""
    if not isinstance(text, str):
        raise ValueError("请提供 JSON 格式的配置文本。")
    try:
        options = json.loads(text.removeprefix("\ufeff"), object_pairs_hook=_unique, parse_constant=_nonfinite,
                             parse_int=_json_integer)
    except json.JSONDecodeError as exc:
        raise ValueError(f"配置 JSON 格式有误，请检查第 {exc.lineno} 行第 {exc.colno} 列。") from None
    except RecursionError:
        raise ValueError("配置 JSON 嵌套过深，请使用单层参数对象。") from None
    return normalize(options)


def read_project_config(root: Path) -> dict:
    """Give all three standalone entry points the same path-free repair guidance."""
    try:
        text = (root / "config.json").read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ValueError("缺少 config.json。请确认已完整解压项目，配置文件与 main.py 应在同一目录。") from None
    except UnicodeError:
        raise ValueError("无法解码 config.json。请在文本编辑器中将文件另存为 UTF-8。") from None
    except OSError:
        raise ValueError("无法读取 config.json。请检查文件类型和读取权限。") from None
    try:
        return load_config(text)
    except ValueError as exc:
        # load_config names approved fields or positions, never user values.
        raise ValueError(f"请检查 config.json。{exc}") from None
