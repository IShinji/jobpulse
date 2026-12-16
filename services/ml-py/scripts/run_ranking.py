"""Issue #11 端到端实验：点击数据统计 → e5 双塔微调 vs 基线 → 弱监督点击排序 LR/GBDT/MLP。

用法（备份只读，不进仓库）：
  uv sync --extra track
  uv run python scripts/run_ranking.py --backup /临时目录/jobs.db \
    --queries ../../eval/retrieval/queries.json
MLflow 写到本目录 mlruns/（已 gitignore）；汇总写 results/ranking.json。
"""

from __future__ import annotations

import argparse
import importlib
import json
import math
import os
import re
import time
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModel, AutoTokenizer

from jobpulse_ml.ctr import CVOptions, char_ngrams, evaluate_grouped, jaccard
from jobpulse_ml.data import click_stats, group_split, read_jobs, title_group
from jobpulse_ml.metrics import mrr, ndcg_at_k, recall_at_k
from jobpulse_ml.stats import group_bootstrap_auc
from jobpulse_ml.twotower import TrainConfig, TwoTower, set_seed, train_contrastive

MODEL = "intfloat/multilingual-e5-small"
KS = (1, 5, 10, 20)


def body(j: dict) -> str:
    return (j["description"] + "\n" + j["requirement"]).strip()


def rank_eval(tt: TwoTower, queries: list[tuple[str, set[str]]], docs: list[tuple[str, str]]):
    keys = [k for k, _ in docs]
    dv = tt.encode([t for _, t in docs], "passage")
    qv = tt.encode([q for q, _ in queries], "query")
    order = torch.argsort(qv @ dv.T, dim=1, descending=True)[:, :100].tolist()
    per = []
    for (_, rel), o in zip(queries, order, strict=True):
        ranked = [keys[i] for i in o]
        m = {f"R@{k}": recall_at_k(ranked, rel, k) for k in KS}
        m["NDCG@10"] = ndcg_at_k(ranked, rel, 10)
        m["MRR"] = mrr(ranked, rel)
        per.append(m)
    return {k: float(np.mean([p[k] for p in per])) for k in per[0]}, per


def _build_eval_sets(te: list[dict], qs: list[dict]):
    """评测 A/B 的查询与语料。返回 (qa, keep_a, docs_a, qb, docs_b)。"""
    # 评测 A：30 条需求式查询 × 测试切分语料（标题+正文），相关 = 标题匹配正则
    docs_a = [(j["key"], j["title"] + "\n" + body(j)) for j in te]
    qa = [
        (
            q["query"],
            {j["key"] for j in te if re.search(q["relevant_title"], j["title"], re.IGNORECASE)},
        )
        for q in qs
    ]
    keep_a = [i for i, (_, r) in enumerate(qa) if r]
    qa = [qa[i] for i in keep_a]
    # 评测 B：测试组标题 → 测试正文（不含标题），相关 = 同模板组
    by_g: dict[str, list[dict]] = {}
    for j in te:
        by_g.setdefault(title_group(j["title"]), []).append(j)
    docs_b = [(j["key"], body(j)) for j in te]
    qb = [(g_jobs[0]["title"], {j["key"] for j in g_jobs}) for g_jobs in by_g.values()]
    return qa, keep_a, docs_a, qb, docs_b


def _weak_click_features(qs: list[dict], jobs: list[dict], sims: np.ndarray):
    """弱监督点击排序的特征/标签/分组：每条查询取基线 top-100 候选。"""
    xs, ys, gs = [], [], []
    for qi, q in enumerate(qs):
        qn = char_ngrams(q["query"])
        for r, ji in enumerate(np.argsort(-sims[qi])[:100]):
            j = jobs[ji]
            xs.append(
                [
                    sims[qi, ji],
                    1 / (r + 1),
                    jaccard(qn, char_ngrams(j["title"])),
                    jaccard(qn, char_ngrams(body(j)[:2000])),
                    math.log1p(len(body(j))),
                    len(j["cities"]),
                    float("intern" in j["recruit_type"].lower()),
                ]
            )
            ys.append(int(bool(re.search(q["relevant_title"], j["title"], re.IGNORECASE))))
            gs.append((int(q["id"][1:]) - 1) // 2)  # 同方向的中英两条同组，按方向切分
    return np.array(xs), np.array(ys), np.array(gs)


def _run_ctr_weak(mlflow, seed: int, res: dict, data: tuple) -> None:
    """弱监督点击排序的分组交叉验证 + 分组 bootstrap，结果写入 res。data = (x, y, g)。"""
    x, y, g = data
    with mlflow.start_run(run_name="ctr-weak"):
        mlflow.log_params(
            {
                "candidates_per_query": 100,
                "cv": "GroupKFold(5) by direction",
                "label_source": "title regex (proxy, not clicks)",
                "seed": seed,
            }
        )
        oof: dict = {}
        res["ctr"] = evaluate_grouped(x, y, g, CVOptions(n_splits=5, seed=seed), oof_out=oof)
        # 按方向组 bootstrap 的 AUC 区间（反映「换一批方向」的不确定性，种子间只差模型初始化）
        res["ctr_boot"] = {m: group_bootstrap_auc(y, v, g, seed=seed) for m, v in oof.items()}
        res["ctr_data"] = {
            "rows": len(y),
            "positives": int(y.sum()),
            "groups": len(set(g.tolist())),
        }
        for m, v in res["ctr"].items():
            mlflow.log_metrics({f"{m}_auc": v["auc"], f"{m}_logloss": v["logloss"]})


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backup", required=True)
    ap.add_argument("--queries", required=True)
    ap.add_argument("--source", default="TikTok")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--test-frac", type=float, default=0.2)
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--max-length", type=int, default=256)
    ap.add_argument("--out", default="results/ranking.json")
    ap.add_argument("--save-model", help="微调编码器存到该目录（HF 格式，不入库）")
    return ap.parse_args()


def main() -> None:
    a = _parse_args()

    # 按 Issue 要求用本地 file 存储（新版 MLflow 默认拒绝，需显式允许）
    os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    mlflow = importlib.import_module("mlflow")  # 可选依赖（extra track），先设环境变量再导入

    set_seed(a.seed)
    dev = "mps" if torch.backends.mps.is_available() else "cpu"
    mlflow.set_tracking_uri(f"file:{Path('mlruns').resolve()}")
    mlflow.set_experiment("issue-11-ranking")
    res: dict = {"clicks": click_stats(a.backup)}

    jobs = [j for j in read_jobs(a.backup, source=a.source) if body(j)]
    tr, te = group_split(jobs, a.test_frac, a.seed)
    gid = {g: i for i, g in enumerate(sorted({title_group(j["title"]) for j in jobs}))}
    res["data"] = {
        "source": a.source,
        "jobs": len(jobs),
        "train_jobs": len(tr),
        "test_jobs": len(te),
        "groups": len(gid),
        "test_groups": len({title_group(j["title"]) for j in te}),
    }
    qs = json.loads(Path(a.queries).read_text())["queries"]

    qa, keep_a, docs_a, qb, docs_b = _build_eval_sets(te, qs)
    res["data"]["eval_a_queries"] = len(qa)
    res["data"]["eval_b_queries"] = len(qb)

    tok = AutoTokenizer.from_pretrained(MODEL)
    params = {k: v for k, v in vars(a).items() if k not in ("backup", "queries")}
    with mlflow.start_run(run_name="e5-base"):
        mlflow.log_params({**params, "model": MODEL, "device": dev, "finetuned": False})
        tt = TwoTower(AutoModel.from_pretrained(MODEL), tok, a.max_length).to(dev)
        res["base_a"], per_base = rank_eval(tt, qa, docs_a)
        res["base_b"], _ = rank_eval(tt, qb, docs_b)
        mlflow.log_metrics(
            {f"A_{k.replace('@', '_at_')}": v for k, v in res["base_a"].items()}
            | {f"B_{k.replace('@', '_at_')}": v for k, v in res["base_b"].items()}
        )
        # 弱监督点击排序用基线向量做候选与特征（全量语料；不依赖微调模型，免泄漏）
        all_v = tt.encode([j["title"] + "\n" + body(j) for j in jobs], "passage")
        q_v = tt.encode([q["query"] for q in qs], "query")

    pairs = [(j["title"], body(j), gid[title_group(j["title"])]) for j in tr]
    with mlflow.start_run(run_name="e5-finetuned"):
        mlflow.log_params(
            {
                **params,
                "model": MODEL,
                "device": dev,
                "finetuned": True,
                "train_pairs": len(pairs),
                "temperature": 0.05,
                "label_source": "title->JD body (same job), in-batch negatives",
            }
        )
        tt = TwoTower(AutoModel.from_pretrained(MODEL), tok, a.max_length)
        t0 = time.time()
        hist = train_contrastive(
            tt,
            pairs,
            TrainConfig(epochs=a.epochs, batch_size=a.batch_size, lr=a.lr, seed=a.seed, device=dev),
            log=lambda s, v: mlflow.log_metric("loss", v, step=s) if s > 0 else None,
        )
        res["train"] = {"epoch_loss": hist, "seconds": round(time.time() - t0, 1), "device": dev}
        res["ft_a"], per_ft = rank_eval(tt, qa, docs_a)
        res["ft_b"], _ = rank_eval(tt, qb, docs_b)
        mlflow.log_metrics(
            {f"A_{k.replace('@', '_at_')}": v for k, v in res["ft_a"].items()}
            | {f"B_{k.replace('@', '_at_')}": v for k, v in res["ft_b"].items()}
        )
        mlflow.log_metric("train_seconds", res["train"]["seconds"])
        if a.save_model:
            tt.to("cpu").save(a.save_model)
    res["per_query_a"] = [
        {
            "id": qs[i]["id"],
            "lang": qs[i]["lang"],
            "base_ndcg10": b["NDCG@10"],
            "ft_ndcg10": f["NDCG@10"],
        }
        for i, b, f in zip(keep_a, per_base, per_ft, strict=True)
    ]

    # 弱监督点击排序：每条查询取基线 top-100 候选；标签 = 标题匹配正则（代理点击）
    sims = (q_v @ all_v.T).numpy()
    x, y, g = _weak_click_features(qs, jobs, sims)
    _run_ctr_weak(mlflow, a.seed, res, (x, y, g))

    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(
        json.dumps(
            {k: v for k, v in res.items() if k != "per_query_a"}, ensure_ascii=False, indent=1
        )
    )


if __name__ == "__main__":
    main()
