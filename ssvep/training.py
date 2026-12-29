# SPDX-License-Identifier: Apache-2.0
"""Offline nearest-centroid demo on labelled trial-level CCA score vectors.

Each validation fold holds out a whole run. All abstentions count against
accuracy and recall. A passing report applies only to the matching dataset.
The checksums detect changes, but cannot authenticate an origin or labels.
"""

import hashlib
import json
import math

from .decision import confidence_gate
from .paradigm import _same, validate_plan
from .settings import DEFAULTS, normalize


_METHOD = "nearest_centroid"
_MIN_ACCURACY = 0.70
_MIN_RECALL = 0.50
_ORIGINS = ("synthetic", "local")
_MODEL_KEYS = {"schema", "method", "origin", "config", "centroids",
               "dataset_sha256", "model_sha256"}


def _digest(value):
    data = json.dumps(value, ensure_ascii=False, allow_nan=False,
                      sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _config(config):
    if type(config) is not dict or config.keys() != DEFAULTS.keys():
        raise ValueError("需要完整的实验配置。")
    return normalize(config)


def _header(value, keys):
    if (type(value) is not dict or value.keys() != keys
            or type(value["schema"]) is not int or value["schema"] != 1
            or type(value["origin"]) is not str or value["origin"] not in _ORIGINS):
        raise ValueError("实验文件格式、版本或来源无效。")


def _vector(values, size):
    if (type(values) is not list or len(values) != size
            or any(type(x) not in (int, float) or not 0 <= x <= 1 for x in values)):
        raise ValueError("每个目标都需要一个 0 到 1 之间的有限分数。")
    return values.copy()


def _dataset(dataset, config):
    _header(dataset, {"schema", "origin", "plan", "trials"})
    plan = validate_plan(dataset["plan"], _config(config))
    if not plan["markers"]:
        raise ValueError("没有实验标签，不能进行监督验证或训练。")
    if plan["runs"] < 3:
        raise ValueError("请准备至少 3 轮完整、相互独立的带标签实验。")
    trials = dataset["trials"]
    if type(trials) is not list or len(trials) != len(plan["trials"]):
        raise ValueError("试次数量与实验计划不符。")
    size = len(plan["config"]["commands"])
    seen = {}
    clean = []
    for trial, expected in zip(trials, plan["trials"]):
        if (type(trial) is not dict or trial.keys() != {"run", "trial", "target", "scores"}
                or any(not _same(trial[key], val) for key, val in expected.items())):
            raise ValueError("试次字段、标签或顺序与实验计划不符。")
        scores = _vector(trial["scores"], size)
        run = expected["run"]
        if seen.setdefault(tuple(scores), run) != run:
            raise ValueError("不同轮次出现完全相同的分数向量，请核对数据是否重复。")
        clean.append(dict(expected, scores=scores))
    return dict(schema=1, origin=dataset["origin"], plan=plan, trials=clean)


def _centroids(trials, size):
    groups = [[] for _ in range(size)]
    for trial in trials:
        groups[trial["target"]].append(trial["scores"])
    # A validated plan has every target in every run.
    return [[math.fsum(column) / len(group) for column in zip(*group)]
            for group in groups]


def _peak_target(cfg, scores):
    first, second = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)[:2]
    accepted, _ = confidence_gate(scores[first], scores[second], cfg)
    return first if accepted else None


def mapping_diagnostic(dataset, config) -> dict:
    """Compare gated, single-window CCA peaks with planned labels.

    Abstentions count as misses. This does not evaluate temporal confirmation,
    fit a model, or change whether the supervised validation passes.
    """
    data = _dataset(dataset, config)
    cfg = data["plan"]["config"]
    matches = abstentions = 0
    for trial in data["trials"]:
        peak = _peak_target(cfg, trial["scores"])
        if peak is None:
            abstentions += 1
        elif peak == trial["target"]:
            matches += 1
    total = len(data["trials"])
    return dict(matches=matches, total=total, abstentions=abstentions, agreement=matches / total)


def _classify(centroids, cfg, scores):
    if _peak_target(cfg, scores) is None:
        return None
    distances = sorted((math.dist(scores, center), i) for i, center in enumerate(centroids))
    if math.isclose(distances[0][0], distances[1][0], rel_tol=0, abs_tol=1e-12):
        return None
    return distances[0][1]


def _fold(trials, cfg, run):
    size = len(cfg["commands"])
    train = [trial for trial in trials if trial["run"] != run]
    test = [trial for trial in trials if trial["run"] == run]
    centers = _centroids(train, size)
    confusion = [[0] * size for _ in range(size)]
    abstentions = [0] * size
    for trial in test:
        predicted = _classify(centers, cfg, trial["scores"])
        target = trial["target"]
        if predicted is None:
            abstentions[target] += 1
        else:
            confusion[target][predicted] += 1
    correct = sum(confusion[i][i] for i in range(size))
    return dict(held_out_run=run, train_count=len(train), test_count=len(test),
                correct=correct, accuracy=correct / len(test), confusion=confusion,
                abstentions=sum(abstentions), abstentions_by_class=abstentions)


def _report(data):
    plan = data["plan"]
    cfg = plan["config"]
    labels = range(len(cfg["commands"]))
    folds = [_fold(data["trials"], cfg, run) for run in range(1, plan["runs"] + 1)]
    confusion = [[sum(f["confusion"][i][j] for f in folds) for j in labels]
                 for i in labels]
    abstentions = [sum(f["abstentions_by_class"][i] for f in folds) for i in labels]
    recall = [confusion[i][i] / (sum(confusion[i]) + abstentions[i]) for i in labels]
    correct = sum(f["correct"] for f in folds)
    total = len(data["trials"])
    accuracy = correct / total
    return dict(
        schema=1, origin=data["origin"], dataset_sha256=_digest(data),
        method=_METHOD, validation="leave_one_run_out", runs=plan["runs"], folds=folds,
        classes=cfg["commands"].copy(), total=total, correct=correct, accuracy=accuracy,
        confusion=confusion, abstentions=sum(abstentions), abstentions_by_class=abstentions,
        recall=recall, min_accuracy=_MIN_ACCURACY, min_recall=_MIN_RECALL,
        min_score=cfg["min_score"], min_margin=cfg["min_margin"],
        passed=accuracy >= _MIN_ACCURACY and min(recall) >= _MIN_RECALL,
    )


def validate_runs(dataset, config) -> dict:
    """Validate by run. Confusion rows are true targets, columns are predictions."""
    return _report(_dataset(dataset, config))


def fit_validated(dataset, config, report) -> dict:
    """Recompute every fold and require the matching, unmodified passing report."""
    data = _dataset(dataset, config)
    verified = _report(data)
    if not _same(report, verified):
        raise ValueError("验证报告与当前数据或配置不一致，请重新验证。")
    if not verified["passed"]:
        raise ValueError("验证未通过，不能拟合模型。")
    cfg = data["plan"]["config"]
    model = dict(schema=1, origin=data["origin"], method=_METHOD, config=cfg,
                 dataset_sha256=verified["dataset_sha256"],
                 centroids=_centroids(data["trials"], len(cfg["commands"])))
    model["model_sha256"] = _digest(model)
    return model


def predict(model, config, scores) -> int | None:
    """Return the offline target index, or None for uncertain input. No actions."""
    cfg = _config(config)
    _header(model, _MODEL_KEYS)
    if model["method"] != _METHOD or not _same(model["config"], cfg):
        raise ValueError("模型方法或参数不匹配，请使用当前配置重新验证和训练。")
    size = len(cfg["commands"])
    centers = model["centroids"]
    if type(centers) is not list or len(centers) != size:
        raise ValueError("模型缺少有效的类别中心。")
    centers = [_vector(center, size) for center in centers]
    digest = model["dataset_sha256"]
    if (type(digest) is not str or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest)):
        raise ValueError("模型缺少有效的数据摘要。")
    payload = {key: value for key, value in model.items() if key != "model_sha256"}
    if model["model_sha256"] != _digest(payload):
        raise ValueError("模型内容已改变，请重新验证和训练。")
    return _classify(centers, cfg, _vector(scores, size))
