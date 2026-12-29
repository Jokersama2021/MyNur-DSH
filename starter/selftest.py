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
    # BEGIN starter only
    if not (ROOT / "ssvep" / "__init__.py").is_file():
        parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
        parser.add_argument("--json", action="store_true", help="只输出一份 JSON 自检结果")
        args = parser.parse_args(argv)
        note = ("请进入带有 config.json 和 ssvep 文件夹的完整项目。"
                "如果你在 starter 模板中，请回到上一级运行 python create_ssvep.py compass。")
        if args.json:
            report = dict(passed=False, synthetic=True, scenarios={}, error=note)
            print(json.dumps(report, ensure_ascii=False))
        else:
            print("自检未通过。" + note, file=sys.stderr)
        return 1
    # END starter only
    from ssvep.settings import read_project_config
    from ssvep.synthetic import assess_controls

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--json", action="store_true", help="只输出一份 JSON 自检结果")
    args = parser.parse_args(argv)
    try:
        config = read_project_config(ROOT)
    except ValueError as exc:
        result = dict(passed=False, synthetic=True, scenarios={}, error=str(exc))
    else:
        try:
            result = assess_controls(config)
        except (OSError, ValueError):
            result = dict(passed=False, synthetic=True, scenarios={},
                          error="合成自检未完成。请核对 config.json 中的采样率、频率和窗口。")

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
