"""检索评测：关键词 vs 向量 vs 混合（RRF），报告 recall@k / MRR / P@10。

用法（在 services/agent-py 目录，已 `uv sync --extra ml`）：
  uv run python ../../eval/retrieval/run_eval.py --backup /临时目录/jobs.db \
      --dsn postgresql://USER:PASS@localhost:PORT/DB [--source TikTok] [--model ...]
注意：会 DROP 该库里的 jobs / job_embeddings，只对一次性评测库使用。备份只读打开。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from importlib import import_module
import time
from pathlib import Path

import psycopg
from jobpulse_agent import retrieval, tools

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "import-jobwatch"))

importer = import_module("importer")

MODES = ("keyword", "vector", "hybrid")
KS = (1, 5, 10, 20)


def metrics(ranked: list[str], rel: set[str]) -> dict[str, float]:
    """recall@k 按 min(|相关|, k) 归一（相关集常有上百条，裸 recall@10 没有区分度）。"""
    out = {}
    for k in KS:
        out[f"recall@{k}"] = len(set(ranked[:k]) & rel) / min(len(rel), k)
    out["P@10"] = len(set(ranked[:10]) & rel) / 10
    rr = next((1.0 / i for i, key in enumerate(ranked, 1) if key in rel), 0.0)
    out["MRR"] = rr
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backup", type=Path, required=True)
    ap.add_argument("--dsn", required=True)
    ap.add_argument("--source", default="TikTok")
    ap.add_argument("--model", default=retrieval.DEFAULT_MODEL)
    ap.add_argument(
        "--queries", type=Path, default=Path(__file__).with_name("queries.json")
    )
    ap.add_argument(
        "--out", type=Path, default=Path(__file__).with_name("results.json")
    )
    args = ap.parse_args()

    with psycopg.connect(args.dsn, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS job_embeddings, jobs CASCADE")
    rows = (
        r
        for r in importer.read_backup(args.backup)
        if r["source"] == args.source and r["online"]
    )
    n_jobs = importer.load(rows, args.dsn)

    queries = json.loads(args.queries.read_text())["queries"]
    emb = retrieval.E5Embedder(args.model)
    with psycopg.connect(args.dsn, autocommit=True) as conn:
        conn.execute((ROOT / "migrations" / "0004_job_embeddings.sql").read_text())
        t0 = time.perf_counter()
        n_vec = retrieval.index_jobs(conn, emb)
        index_s = time.perf_counter() - t0
        titles = dict(
            conn.execute("SELECT key, title FROM jobs WHERE online").fetchall()
        )

        per_query, agg = [], {m: {} for m in MODES}
        for q in queries:
            pat = re.compile(q["relevant_title"], re.I)
            rel = {k for k, t in titles.items() if pat.search(t)}
            row = {
                "id": q["id"],
                "lang": q["lang"],
                "query": q["query"],
                "n_rel": len(rel),
            }
            for m in MODES:
                hits = tools.search_jobs(
                    conn, q["query"], limit=20, mode=m, embedder=emb
                )
                row[m] = metrics([h["key"] for h in hits], rel)
                row[m]["n_hits"] = len(hits)
            per_query.append(row)

    groups = {"all": per_query} | {
        lang: [r for r in per_query if r["lang"] == lang] for lang in ("en", "zh")
    }
    for name, rs in groups.items():
        for m in MODES:
            agg[m][name] = {
                key: round(sum(r[m][key] for r in rs) / len(rs), 4) for key in rs[0][m]
            }
    result = {
        "source": args.source,
        "backup": args.backup.name,
        "model": args.model,
        "n_jobs": n_jobs,
        "n_embedded": n_vec,
        "index_seconds": round(index_s, 1),
        "n_queries": len(queries),
        "summary": agg,
        "per_query": per_query,
    }
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    cols = [f"recall@{k}" for k in KS] + ["P@10", "MRR"]
    for name in groups:
        print(f"\n[{name}] | mode | " + " | ".join(cols) + " |")
        for m in MODES:
            print(
                f"| {m} | " + " | ".join(f"{agg[m][name][c]:.3f}" for c in cols) + " |"
            )
    print(f"\njobs={n_jobs} embedded={n_vec} index={index_s:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
