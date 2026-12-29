# SPDX-License-Identifier: Apache-2.0
"""本地 SSVEP 实验。先生成计划，再演练或采集。验证通过后才可拟合离线模型。"""

import argparse
import json
import math
import os
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent
ORIGIN = {"synthetic": "合成数据", "local": "本地采集"}


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse can include operator-supplied source IDs and paths in errors.
        self.print_usage(sys.stderr)
        self.exit(2, "参数无效。请用 --help 查看本步骤需要的参数。\n")


def _local_path(value):
    if not value or value.startswith(("//", "\\\\")) or "://" in value:
        raise ValueError("请指定本地文件。")
    return Path(value)


def _finite(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("分数必须是有限数字。")
    return value


def _parse(argv):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="step", required=True, title="步骤")
    descriptions = {
        "plan": "生成随机顺序的试次计划，不呈现刺激",
        "simulate": "按计划生成合成信号，保存每个试次的 CCA 分数",
        "check": "明确允许连接指定 LSL 来源，检查一窗数据。配置不匹配时仅显示本地建议",
        "collect": "人工逐试次确认后，从本地 LSL 输入计算分数",
        "validate": "每次留出一整组试次，验证带标记数据",
        "fit": "复核验证报告并拟合离线模型",
        "predict": "用一组 CCA 分数做离线预测，不触发动作",
    }
    for name, text in descriptions.items():
        p = sub.add_parser(name, description=text, help=text, allow_abbrev=False)
        if name == "plan":
            p.add_argument("--unmarked", action="store_true", help="不指定目标，不用于监督训练")
            p.add_argument("--runs", type=int, default=3, help="组数 1–10，默认 3")
            p.add_argument("--repeats", type=int, default=1, help="组内每个目标重复 1–5 次，默认 1")
            p.add_argument("--seed", type=int, default=42, help="打乱试次顺序的种子，默认 42")
        if name in ("simulate", "collect"):
            p.add_argument("--plan", type=_local_path, required=True, help="已有计划 JSON")
        if name in ("check", "collect"):
            p.add_argument("--source-id", required=True, help="本地 LSL 来源的完整 ID，不写入结果")
        if name in ("validate", "fit"):
            p.add_argument("--data", type=_local_path, required=True, help="带标记试次 JSON")
        if name == "fit":
            p.add_argument("--report", type=_local_path, required=True, help="同一批数据的验证报告")
        if name == "predict":
            p.add_argument("--model", type=_local_path, required=True, help="已拟合的模型 JSON")
            p.add_argument("--scores", type=_finite, nargs="+", required=True, help="按目标频率顺序给出分数")
        if name not in ("check", "predict"):
            p.add_argument("--out", type=_local_path, required=True, help="当前目录下或指定位置的新 JSON 文件")
    return parser.parse_args(argv)


def _unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("JSON 字段重复。")
    return values


def _read(path):
    if not path.is_file():
        raise OSError("需要普通文件。")
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique,
                      parse_float=_finite, parse_constant=_finite)


def _write(path, result):
    # Serialize only the completed result. Exclusive creation also protects
    # a file created by someone else while the operator was collecting.
    text = json.dumps(result, ensure_ascii=False, allow_nan=False) + "\n"
    file = open(path, "x", encoding="utf-8", opener=lambda name, flags: os.open(name, flags, 0o600))
    try:
        with file:
            file.write(text)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


class _Cancelled(Exception):
    pass


def _confirm(prompt):
    question = prompt + " 确认请输入 yes 或 是，其他输入取消。\n> "
    if sys.stdin.isatty() or not hasattr(sys.stdin, "buffer"):
        replies = (input(question),)
    else:
        # A Windows pipe may use its local code page or send UTF-8.
        print(question, end="", flush=True)
        raw = sys.stdin.buffer.readline()
        replies = (raw.decode(enc, errors="replace") for enc in ("utf-8-sig", sys.stdin.encoding))
    if not any(reply.strip().casefold() in ("yes", "是") for reply in replies):
        raise _Cancelled
    return True


def _collect(plan, config, source_id):
    print("本地采集只保存计划和每次的 CCA 分数。请自行安排外部范式，按回车不代表刺激起点。")
    if not plan["markers"]:
        print("无标记计划，不记录目标标签，不能用于监督训练。")
    _confirm("请确认设备已连接、已在 MyNur Studio 检查信号、获准共享并已开启 LSL。仅用正常采集，测阻抗前先停止接收。")

    from ssvep.collection import collect

    def ready(trial):
        target = trial["target"]
        label = "无标记" if target is None else (
            f"{config['frequencies_hz'][target]:g} Hz · {config['commands'][target]}"
        )
        match = "外部试次" if target is None else "外部试次和目标标记"
        return _confirm(f"第 {trial['run']} 组，第 {trial['trial']} 次 · {label}。"
                        f"请核对{match}，确认已准备好采集。")

    return collect(plan, config, source_id, ready=ready)


def _run(args, config):
    step = args.step
    if step == "check":
        try:
            from ssvep.preflight import check_source

            summary = check_source(config, args.source_id, local_advice=True)
        except (ImportError, TypeError):
            print("预检接口不兼容，请用同一版本的模板重新生成完整项目。", file=sys.stderr)
            return 1
        if summary["passed"] is not True:
            reason = summary["reason"]
            if args.source_id in reason:
                reason = "请核对来源、采样率和通道名。"
            print("本地输入检查未通过。" + reason, file=sys.stderr)
            return 1
        print(f"本地输入检查通过，收到 {summary['samples']} 个样本。仅检查传输和窗口，不代表电极接触合格。测阻抗前先停止接收。")
        return 0

    if step == "plan":
        from ssvep.paradigm import make_plan

        result = make_plan(config, markers=not args.unmarked, runs=args.runs, repeats=args.repeats, seed=args.seed)
        mode = "无标记，不能用于监督训练" if args.unmarked else "带目标标记"
        message = f"已生成 {args.runs} 组、共 {len(result['trials'])} 个试次的计划。{mode}。"
    elif step in ("simulate", "collect"):
        from ssvep.paradigm import synthetic_dataset, validate_plan

        plan = validate_plan(_read(args.plan), config)
        if step == "simulate":
            result = synthetic_dataset(plan, config)
        else:
            result = _collect(plan, config, args.source_id)
        message = f"{ORIGIN[result['origin']]} · 已保存 {len(result['trials'])} 个试次的 CCA 分数。"
        if not plan["markers"]:
            message += "无标记，不能用于监督训练。"
    elif step == "validate":
        from ssvep.training import mapping_diagnostic, validate_runs

        data = _read(args.data)
        result = validate_runs(data, config)
        mapping = mapping_diagnostic(data, config)
        status = "通过" if result["passed"] else "未通过，不能拟合模型"
        message = (f"{ORIGIN[result['origin']]} · 整组留出验证{status}。"
                   f"离线分类准确率 {result['accuracy']:.1%}，已保存报告。\n"
                   f"单窗映射一致率 {mapping['agreement']:.1%}。达标且最高分目标与计划标签一致 "
                   f"{mapping['matches']}/{mapping['total']}，拒判 {mapping['abstentions']} 次计为未命中。\n"
                   "离线验证无法证明实时控制有效。请另测 main.py 的连续确认和实际动作。")
        if mapping["matches"] + mapping["abstentions"] < mapping["total"]:
            message += "有达标窗口的目标与标签不一致，请核对频率、命令与外部试次顺序。"
        if result["origin"] == "synthetic":
            message += "合成演练的结果不代表真实表现。"
    elif step == "fit":
        from ssvep.training import fit_validated

        result = fit_validated(_read(args.data), config, _read(args.report))
        message = f"{ORIGIN[result['origin']]} · 验证报告复核通过，已保存离线模型。不会接入 main.py。"
    else:
        from ssvep.training import predict

        model = _read(args.model)
        index = predict(model, config, args.scores)
        label = "不确定" if index is None else f"{config['commands'][index]} · {config['frequencies_hz'][index]:g} Hz"
        message = f"{ORIGIN[model['origin']]}模型 · 离线预测  {label}。未触发动作。"
        peak = max(range(len(args.scores)), key=args.scores.__getitem__)
        if index is not None and index != peak:
            message += f"单窗 CCA 最高分目标为 {config['commands'][peak]}，请核对映射。"
        print(message)
        return 0

    _write(args.out, result)
    print(message)
    return 1 if step == "validate" and result["passed"] is not True else 0


def main(argv=None):
    # BEGIN starter only
    if not (ROOT / "ssvep" / "__init__.py").is_file():
        print("请进入带有 config.json 和 ssvep 文件夹的完整项目。"
              "如果你在 starter 模板中，请回到上一级运行 python create_ssvep.py compass。", file=sys.stderr)
        return 2
    # END starter only
    args = _parse(argv)
    from ssvep.settings import read_project_config

    try:
        config = read_project_config(ROOT)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    try:
        if hasattr(args, "out"):
            if os.path.lexists(args.out):
                raise FileExistsError
            if not args.out.parent.is_dir():
                print("输出目录不存在，请先创建目录。", file=sys.stderr)
                return 1
        if hasattr(args, "source_id") and not args.source_id.strip():
            raise ValueError
        return _run(args, config)
    except FileExistsError:
        print("输出已存在。请换一个新文件名。", file=sys.stderr)
    except (EOFError, _Cancelled):
        print("已取消采集。", file=sys.stderr)
    except KeyboardInterrupt:
        print("已中止。", file=sys.stderr)
        return 130
    except OSError:
        print("无法读写实验文件。请检查文件、目录和访问权限。", file=sys.stderr)
    except (ValueError, RuntimeError, ImportError):
        hints = {
            "plan": "请检查组数、重复次数和随机种子。",
            "simulate": "请核对计划与当前配置。",
            "check": "请检查本地 LSL、来源 ID、采样率和通道。",
            "collect": "请核对计划、本地 LSL、信号连续性及是否混入确认前的样本。未回退到合成数据。",
            "validate": "请使用与当前配置一致、带标记且至少有三组独立试次的数据。",
            "fit": "请对同一份数据重新验证，确认报告通过且参数未变。",
            "predict": "请检查模型、配置和按频率顺序输入的 CCA 分数。",
        }
        print("操作未完成。" + hints[args.step], file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    for console in (sys.stdout, sys.stderr):
        console.reconfigure(encoding="utf-8")
    raise SystemExit(main())
