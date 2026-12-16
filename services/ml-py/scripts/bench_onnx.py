"""Issue #15：e5-small 在本机 CPU 上 PyTorch fp32 vs ONNX Runtime fp32 vs ORT 动态 int8。

用法（备份只读、模型与 ONNX 文件放仓库外的临时目录）：
  uv sync --extra onnx
  HF_HUB_OFFLINE=1 uv run python scripts/bench_onnx.py --backup /临时目录/jobs.db \
    --queries ../../eval/retrieval/queries.json --workdir /临时目录/onnx
每个配置的延迟/内存在独立子进程里测（峰值 RSS 不互相污染），轮流跑 --runs 轮取中位数；
质量 = 与 PyTorch fp32 的逐条余弦 + 30 条查询在全量语料上的 R@k / NDCG@10。
汇总写 results/onnx.json。
"""

from __future__ import annotations

import argparse
import importlib
import json
import platform
import re
import resource
import statistics
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModel, AutoTokenizer

from jobpulse_ml.data import read_jobs
from jobpulse_ml.metrics import mrr, ndcg_at_k, recall_at_k
from jobpulse_ml.onnx_infer import (
    OrtEncoder,
    cosine_agreement,
    export_encoder,
    latency_stats,
    quantize_int8,
)
from jobpulse_ml.proc import run_child
from jobpulse_ml.twotower import TwoTower

MODEL = "intfloat/multilingual-e5-small"
CONFIGS = ("torch_fp32", "ort_fp32", "ort_int8")
KS = (1, 5, 10, 20)


def body(j: dict) -> str:
    return (j["description"] + "\n" + j["requirement"]).strip()


def load_encoder(cfg: str, workdir: Path, max_length: int):
    tok = AutoTokenizer.from_pretrained(MODEL)
    if cfg == "torch_fp32":
        tt = TwoTower(AutoModel.from_pretrained(MODEL), tok, max_length).eval()
        return lambda xs, kind, bs=64: tt.encode(list(xs), kind, bs).numpy(), torch
    f = workdir / ("e5.onnx" if cfg == "ort_fp32" else "e5.int8.onnx")
    enc = OrtEncoder(f, tok, max_length)
    return lambda xs, kind, bs=64: enc.encode(list(xs), kind, bs), None


def child(a) -> None:
    """单个配置：单条查询延迟、批量 passage 延迟与吞吐、峰值 RSS。"""
    data = json.loads(Path(a.texts).read_text())
    enc, _ = load_encoder(a.child, Path(a.workdir), a.max_length)
    rss_loaded = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    qs, ps = data["queries"], data["passages"]
    for q in qs[:10]:
        enc([q], "query")
    single = []
    for q in qs:
        t = time.perf_counter()
        enc([q], "query")
        single.append((time.perf_counter() - t) * 1e3)
    bs = a.batch_size
    enc(ps[:bs], "passage", bs)
    batch = []
    t0 = time.perf_counter()
    for i in range(0, len(ps), bs):
        t = time.perf_counter()
        enc(ps[i : i + bs], "passage", bs)
        batch.append((time.perf_counter() - t) * 1e3)
    wall = time.perf_counter() - t0
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss  # macOS 单位是字节
    print(
        json.dumps(
            {
                "single_ms": latency_stats(single),
                "batch_ms": latency_stats(batch),
                "throughput_per_s": len(ps) / wall,
                "peak_rss_mb": rss / 2**20,
                "rss_after_load_mb": rss_loaded / 2**20,
            }
        )
    )


def rank(qv, dv, keys, queries):
    order = np.argsort(-(qv @ dv.T), axis=1)[:, :100]
    per = []
    for (_, rel), o in zip(queries, order, strict=True):
        ranked = [keys[i] for i in o]
        m = {f"R@{k}": recall_at_k(ranked, rel, k) for k in KS}
        m["NDCG@10"] = ndcg_at_k(ranked, rel, 10)
        m["MRR"] = mrr(ranked, rel)
        per.append(m)
    return {k: float(np.mean([p[k] for p in per])) for k in per[0]}, order


def _med(runs: dict[str, list[dict]], c: str, *ks: str):
    vals = []
    for x in runs[c]:
        v = x
        for k in ks:
            v = v[k]
        vals.append(v)
    return statistics.median(vals)


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backup")
    ap.add_argument("--queries")
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--source", default="TikTok")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--max-length", type=int, default=256)
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--n-single", type=int, default=200)
    ap.add_argument("--n-passages", type=int, default=512)
    ap.add_argument("--out", default="results/onnx.json")
    ap.add_argument("--child")
    ap.add_argument("--texts")
    return ap.parse_args()


def _run_children(a: argparse.Namespace, wd: Path, tf: Path) -> dict[str, list[dict]]:
    """每个配置在独立子进程里跑 a.runs 轮，收集子进程最后一行 JSON。"""
    runs: dict[str, list[dict]] = {c: [] for c in CONFIGS}
    for r in range(a.runs):
        for c in CONFIGS:  # 轮流跑，减少负载漂移对某一配置的系统性偏差
            cmd = [sys.executable, __file__, "--child", c, "--workdir", str(wd), "--texts", str(tf)]
            cmd += ["--max-length", str(a.max_length), "--batch-size", str(a.batch_size)]
            out = run_child(cmd, capture=True)
            runs[c].append(json.loads(out.strip().splitlines()[-1]))
            print(f"run {r} {c}: {runs[c][-1]}", file=sys.stderr)
    return runs


def _perf_summary(runs: dict[str, list[dict]], sizes: dict[str, float]) -> dict:
    return {
        c: {
            "single_p50_ms": _med(runs, c, "single_ms", "p50"),
            "single_p95_ms": _med(runs, c, "single_ms", "p95"),
            "batch_p50_ms": _med(runs, c, "batch_ms", "p50"),
            "batch_p95_ms": _med(runs, c, "batch_ms", "p95"),
            "throughput_per_s": _med(runs, c, "throughput_per_s"),
            "peak_rss_mb": _med(runs, c, "peak_rss_mb"),
            "model_mb": sizes[c],
        }
        for c in CONFIGS
    }


def main() -> None:
    a = _parse_args()
    wd = Path(a.workdir)
    if a.child:
        child(a)
        return

    onnxruntime = importlib.import_module("onnxruntime")  # 可选依赖（extra onnx）

    wd.mkdir(parents=True, exist_ok=True)
    export_encoder(AutoModel.from_pretrained(MODEL), wd / "e5.onnx")
    quantize_int8(wd / "e5.onnx", wd / "e5.int8.onnx")
    sizes = {
        "torch_fp32": sum(
            p.numel() * p.element_size() for p in AutoModel.from_pretrained(MODEL).parameters()
        )
        / 2**20,
        "ort_fp32": (wd / "e5.onnx").stat().st_size / 2**20,
        "ort_int8": (wd / "e5.int8.onnx").stat().st_size / 2**20,
    }

    jobs = [j for j in read_jobs(a.backup, source=a.source) if body(j)]
    docs = [j["title"] + "\n" + body(j) for j in jobs]
    keys = [j["key"] for j in jobs]
    qs = json.loads(Path(a.queries).read_text())["queries"]
    queries = [
        (
            q["query"],
            {j["key"] for j in jobs if re.search(q["relevant_title"], j["title"], re.IGNORECASE)},
        )
        for q in qs
    ]
    # 延迟用的文本：单条 = 30 条查询 + 岗位标题（短文本）；批量 = 固定前 N 篇 JD（截到 max_length）
    single = [q for q, _ in queries] + [j["title"] for j in jobs]
    texts = {"queries": single[: a.n_single], "passages": docs[: a.n_passages]}
    tf = wd / "texts.json"
    tf.write_text(json.dumps(texts, ensure_ascii=False))

    runs = _run_children(a, wd, tf)

    perf = _perf_summary(runs, sizes)

    # 质量：全量语料各编码一次（推理是确定性的）
    quality = {}
    ref_d = ref_q = None
    for c in CONFIGS:
        enc, _ = load_encoder(c, wd, a.max_length)
        t = time.perf_counter()
        dv = enc(docs, "passage")
        secs = time.perf_counter() - t
        qv = enc([q for q, _ in queries], "query")
        m, order = rank(qv, dv, keys, queries)
        quality[c] = {"metrics": m, "corpus_encode_s": secs}
        if c == "torch_fp32":
            ref_d, ref_q, ref_order = dv, qv, order
        else:
            quality[c]["cos_docs"] = cosine_agreement(ref_d, dv)
            quality[c]["cos_queries"] = cosine_agreement(ref_q, qv)
            quality[c]["top10_overlap"] = float(
                np.mean(
                    [
                        len(set(x[:10]) & set(y[:10])) / 10
                        for x, y in zip(ref_order, order, strict=True)
                    ]
                )
            )
        print(f"quality {c}: {quality[c]}", file=sys.stderr)

    res = {
        "machine": {
            "cpu": subprocess.run(
                ["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip(),
            "platform": platform.platform(),
            "torch": torch.__version__,
            "torch_threads": torch.get_num_threads(),
            "onnxruntime": onnxruntime.__version__,
            "uptime_before": a_uptime,
        },
        "settings": {
            "model": MODEL,
            "max_length": a.max_length,
            "batch_size": a.batch_size,
            "n_single": len(texts["queries"]),
            "n_passages": len(texts["passages"]),
            "runs": a.runs,
            "corpus_docs": len(docs),
            "queries": len(queries),
        },
        "perf_median": perf,
        "runs": runs,
        "quality": quality,
    }
    res["machine"]["uptime_after"] = subprocess.run(
        ["/usr/bin/uptime"], capture_output=True, text=True, check=False
    ).stdout.strip()
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps(perf, indent=1))


a_uptime = subprocess.run(
    ["/usr/bin/uptime"], capture_output=True, text=True, check=False
).stdout.strip()

if __name__ == "__main__":
    main()
