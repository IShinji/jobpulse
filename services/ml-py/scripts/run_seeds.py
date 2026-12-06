"""多种子重复 run_ranking.py 并汇总：均值、标准差、t 分布 95% CI、相对基线的配对 t 检验。

  uv run python scripts/run_seeds.py --backup /临时目录/jobs.db \\
    --queries ../../eval/retrieval/queries.json --seeds 0-4
每个种子同时改变：80/20 模板组切分、微调的 batch 顺序与初始化、GBDT/MLP 的随机状态。
逐种子结果写 results/seeds/seed<N>.json，汇总写 results/ranking_seeds.json。
加 --aggregate-only 只汇总已有逐种子文件。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from jobpulse_ml.stats import paired_diff, seed_list, summarize

TT_METRICS = ("R@1", "R@10", "NDCG@10", "MRR")
CTR_MODELS = ("prior", "lr", "gbdt", "mlp")


def aggregate(runs: dict[int, dict]) -> dict:
    seeds = sorted(runs)
    out: dict = {
        "seeds": seeds,
        "method": "mean ± sample std; 95% CI = t 分布 (df=n-1); "
        "差值 = 逐种子配对 (ft−base 或 model−lr)，significant = 配对 t 区间不跨 0",
    }
    out["eval_a_queries"] = [runs[s]["data"]["eval_a_queries"] for s in seeds]
    out["eval_b_queries"] = [runs[s]["data"]["eval_b_queries"] for s in seeds]
    for ev in ("a", "b"):
        for m in TT_METRICS:
            base = [runs[s][f"base_{ev}"][m] for s in seeds]
            ft = [runs[s][f"ft_{ev}"][m] for s in seeds]
            out[f"{ev.upper()}_{m}"] = {
                "base": summarize(base),
                "ft": summarize(ft),
                "diff_ft_minus_base": paired_diff(base, ft),
                "per_seed": {"base": base, "ft": ft},
            }
    for m in CTR_MODELS:
        auc = [runs[s]["ctr"][m]["auc"] for s in seeds]
        ll = [runs[s]["ctr"][m]["logloss"] for s in seeds]
        out[f"CTR_{m}"] = {"auc": summarize(auc), "logloss": summarize(ll), "per_seed_auc": auc}
        if m != "lr":
            lr = [runs[s]["ctr"]["lr"]["auc"] for s in seeds]
            out[f"CTR_{m}"]["auc_diff_vs_lr"] = paired_diff(lr, auc)
    if "ctr_boot" in runs[seeds[0]]:
        out["CTR_group_bootstrap_seed0"] = runs[seeds[0]]["ctr_boot"]
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backup")
    ap.add_argument("--queries")
    ap.add_argument("--seeds", default="0-4")
    ap.add_argument("--dir", default="results/seeds")
    ap.add_argument("--out", default="results/ranking_seeds.json")
    ap.add_argument("--aggregate-only", action="store_true")
    a = ap.parse_args()
    d = Path(a.dir)
    d.mkdir(parents=True, exist_ok=True)
    runs = {}
    for s in seed_list(a.seeds):
        f = d / f"seed{s}.json"
        if not a.aggregate_only:
            cmd = [
                sys.executable,
                "scripts/run_ranking.py",
                "--backup",
                a.backup,
                "--queries",
                a.queries,
                "--seed",
                str(s),
                "--out",
                str(f),
            ]
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
        runs[s] = json.loads(f.read_text())
    res = aggregate(runs)
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1))
    for k, v in res.items():
        if k.startswith(("A_", "B_")):
            dd = v["diff_ft_minus_base"]
            print(
                f"{k}: base {v['base']['mean']:.3f} ft {v['ft']['mean']:.3f} "
                f"diff {dd['mean']:+.3f} CI [{dd['ci95'][0]:+.3f},{dd['ci95'][1]:+.3f}] "
                f"p={dd['p_value']:.3g}"
            )
        elif k.startswith("CTR_") and "auc" in v:
            c = v["auc"]
            lo, hi = c["ci95"]
            print(f"{k}: AUC {c['mean']:.3f}±{c['std']:.3f} CI [{lo:.3f},{hi:.3f}]")


if __name__ == "__main__":
    main()
