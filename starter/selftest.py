# SPDX-License-Identifier: Apache-2.0
"""用当前配置和合成数据检查判定流程，不加载 controls.py 或连接 LSL。"""

import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent
LABELS = {"sequence": "依次选中", "idle": "空闲", "dropout": "断流恢复", "ambiguous": "双目标"}


def _show(result):
    print("MyNur SSVEP  |  当前配置的合成结果")
    for name, check in result["scenarios"].items():
        status = "通过" if check["passed"] else "未通过"
        actual = " → ".join(check["commands"]) or "无动作"
        print(f"  {status}   {name:<10}   {LABELS[name]}   {actual}")
        if not check["passed"]:
            print("    预期   " + (" → ".join(check["expected"]) or "无动作"))
            for issue in check["issues"]:
                print("    " + issue)
    if result["passed"]:
        print("自检通过。仅验证合成输入下的判定流程，未运行控制端或检查设备。")
    else:
        print("自检未通过。请核对 config.json 和上述场景后再试。", file=sys.stderr)


def main(argv=None):
    from ssvep.settings import load_config
    from ssvep.synthetic import assess_controls

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--json", action="store_true", help="只输出一份 JSON 自检结果")
    args = parser.parse_args(argv)
    try:
        config = load_config((ROOT / "config.json").read_text(encoding="utf-8"))
        result = assess_controls(config)
    except (OSError, UnicodeError, ValueError):
        result = dict(passed=False, synthetic=True, scenarios={},
                      error="请检查 config.json 是否存在、使用 UTF-8 编码且参数有效。")

    if args.json:
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    elif "error" in result:
        print("自检未通过。" + result["error"], file=sys.stderr)
    else:
        _show(result)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    for console in (sys.stdout, sys.stderr):
        console.reconfigure(encoding="utf-8")
    raise SystemExit(main())
