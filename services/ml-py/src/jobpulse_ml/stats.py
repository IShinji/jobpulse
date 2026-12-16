"""多种子统计：均值、样本标准差、t 分布 95% 置信区间、配对 t 检验。"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy as np
from scipy import stats as sps
from sklearn.metrics import roc_auc_score

_MIN_SEEDS = 2  # 样本标准差与 t 区间至少要 2 个值

if TYPE_CHECKING:
    from collections.abc import Sequence


def seed_list(spec: str) -> list[int]:
    """'0-4' → [0..4]；'0,3,7' → [0,3,7]。"""
    spec = spec.strip()
    if not spec:
        raise ValueError("empty seed spec")
    if "-" in spec and "," not in spec:
        lo, hi = (int(x) for x in spec.split("-", 1))
        return list(range(lo, hi + 1))
    return [int(x) for x in spec.split(",")]


def summarize(xs: Sequence[float], conf: float = 0.95) -> dict:
    a = np.asarray(xs, dtype=float)
    n = len(a)
    if n < _MIN_SEEDS:
        raise ValueError("need at least 2 values")
    mean, std = float(a.mean()), float(a.std(ddof=1))
    half = float(sps.t.ppf((1 + conf) / 2, n - 1)) * std / math.sqrt(n)
    return {"n": n, "mean": mean, "std": std, "ci95": [mean - half, mean + half]}


def paired_diff(base: Sequence[float], other: Sequence[float], conf: float = 0.95) -> dict:
    """other − base 的逐种子配对差；significant = t 区间不跨 0。"""
    if len(base) != len(other):
        raise ValueError("length mismatch")
    d = np.asarray(other, dtype=float) - np.asarray(base, dtype=float)
    s = summarize(d, conf)
    p = 0.0 if s["std"] == 0 else float(sps.ttest_1samp(d, 0.0).pvalue)
    s["p_value"] = p
    s["significant"] = bool(s["ci95"][0] > 0 or s["ci95"][1] < 0)
    return s


def group_bootstrap_auc(
    y: Sequence[int],
    scores: Sequence[float],
    groups: Sequence[int],
    n_boot: int = 2000,
    seed: int = 0,
) -> dict:
    """按组（查询方向）有放回重采样的 AUC 百分位 95% 区间。"""
    y, s, g = np.asarray(y), np.asarray(scores, dtype=float), np.asarray(groups)
    ug = np.unique(g)
    idx = {k: np.flatnonzero(g == k) for k in ug}
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n_boot):
        pick = np.concatenate([idx[k] for k in rng.choice(ug, len(ug), replace=True)])
        if y[pick].min() == y[pick].max():
            continue
        boots.append(roc_auc_score(y[pick], s[pick]))
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"auc": float(roc_auc_score(y, s)), "ci95": [float(lo), float(hi)], "n_boot": len(boots)}
