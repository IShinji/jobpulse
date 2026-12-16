"""numpy / 纯 Python 基线，与 Google Benchmark 同参数（n×d float32，top-10）。

用法：uv run python bench/bench_numpy.py
"""

import re
import time

import numpy as np
import simcore


def best_us(fn, reps=30):
    fn()
    ts = []
    for _ in range(reps):
        t0 = time.perf_counter()
        fn()
        ts.append(time.perf_counter() - t0)
    return min(ts) * 1e6, float(np.median(ts)) * 1e6


def np_topk(data, q, k=10):
    s = data @ q
    idx = np.argpartition(-s, k)[:k]
    return idx[np.argsort(-s[idx])]


def main():
    print(f"numpy {np.__version__}")
    rng = np.random.default_rng(1)
    for n, d in [(10000, 384), (100000, 384), (10000, 768)]:
        data = rng.standard_normal((n, d), dtype=np.float32)
        q = rng.standard_normal(d, dtype=np.float32)
        for name, fn in [
            ("numpy", lambda data=data, q=q: np_topk(data, q)),
            (
                "simcore.scalar(py)",
                lambda data=data, q=q: simcore.topk(data, q, 10, backend="scalar"),
            ),
            ("simcore.neon(py)", lambda data=data, q=q: simcore.topk(data, q, 10, backend="neon")),
        ]:
            b, m = best_us(fn)
            print(f"topk n={n} d={d} {name:20s} min={b:9.1f}us median={m:9.1f}us")

    words = [
        "engineer",
        "distributed",
        "systems",
        "python",
        "c++",
        "go",
        "kafka",
        "team",
        "build",
        "scale",
        "data",
        "ml",
        "experience",
        "years",
        "design",
        "storage",
    ]
    text = " ".join(words[i % 16] for i in range(0, 400 * 7, 7))

    def py_simhash():
        ws = re.findall(r"[a-z0-9]+", text.lower())
        acc = [0] * 64
        for i in range(len(ws) - 2):
            h = hash(" ".join(ws[i : i + 3])) & ((1 << 64) - 1)
            for b in range(64):
                acc[b] += 1 if (h >> b) & 1 else -1
        return sum(1 << b for b in range(64) if acc[b] > 0)

    for name, fn in [
        ("pure-python", py_simhash),
        ("simcore(py)", lambda: simcore.simhash_text(text)),
    ]:
        b, m = best_us(fn, reps=200)
        print(f"simhash 400 words {name:20s} min={b:9.1f}us median={m:9.1f}us")


if __name__ == "__main__":
    main()
