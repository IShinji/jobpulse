"""在 tt-job-watch 备份上跑近重复检测统计（只读打开，数据不入库）。

用法：uv run python scripts/near_dup_report.py <解压后的 jobs.db> [--online-only]
"""

import argparse
import random
import sqlite3
import time
from collections import Counter

import simcore


def exact_jaccard(a: str, b: str) -> float:
    x, y = set(simcore.shingle_hashes(a)), set(simcore.shingle_hashes(b))
    return len(x & y) / len(x | y) if x | y else 1.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("--online-only", action="store_true")
    ap.add_argument("--min-chars", type=int, default=200)
    ap.add_argument("--threshold", type=float, default=0.8)
    ap.add_argument("--samples", type=int, default=10)
    args = ap.parse_args()

    conn = sqlite3.connect(f"file:{args.db}?mode=ro&immutable=1", uri=True)
    select_jobs = (
        "SELECT key, source, coalesce(title,''), coalesce(desc_ids,''), coalesce(req_ids,'')"
        " FROM jobs"
    )
    query = select_jobs + " WHERE online=1" if args.online_only else select_jobs
    # tt-job-watch 把 JD 拆成段落去重存放：jobs.desc_ids / req_ids 是 paras.id 的逗号列表。
    paras = dict(conn.execute("SELECT id, text FROM paras"))

    def rebuild(ids: str) -> str:
        return "\n".join(paras.get(int(x), "") for x in ids.split(",") if x.strip().isdigit())

    rows = [
        (key, source, title, rebuild(d) + "\n" + rebuild(r))
        for key, source, title, d, r in conn.execute(query)
    ]
    rows = [r for r in rows if len(r[3].strip()) >= args.min_chars]
    texts = [r[3] for r in rows]
    print(f"文档数（JD 文本 >= {args.min_chars} 字符）：{len(texts)}")
    exact = sum(c * (c - 1) // 2 for c in Counter(texts).values() if c > 1)
    print(f"文本完全相同的对：{exact}")

    t0 = time.perf_counter()
    sh = simcore.simhash_texts(texts)
    t1 = time.perf_counter()
    sh_pairs = simcore.simhash_pairs(sh, 3)
    t2 = time.perf_counter()
    print(f"SimHash：签名 {t1 - t0:.2f}s，配对 {t2 - t1:.2f}s，汉明距离 <=3 的对：{len(sh_pairs)}")

    t0 = time.perf_counter()
    mh = simcore.minhash_texts(texts, num_perm=128)
    t1 = time.perf_counter()
    mh_pairs = simcore.lsh_pairs(mh, 32, 4, args.threshold)
    t2 = time.perf_counter()
    print(
        f"MinHash(128)+LSH(32×4)：签名 {t1 - t0:.2f}s，配对 {t2 - t1:.2f}s，"
        f"估计 Jaccard >= {args.threshold} 的对：{len(mh_pairs)}"
    )
    non_exact = [p for p in mh_pairs if texts[p[0]] != texts[p[1]]]
    print(f"  其中文本不完全相同（真正的“近”重复）：{len(non_exact)}")
    same_title = sum(rows[i][2] == rows[j][2] for i, j in non_exact)
    print(f"  非完全相同对里标题相同：{same_title}")
    both = set(map(tuple, sh_pairs)) & set(map(tuple, mh_pairs))
    print(f"两种方法共同发现：{len(both)}")

    random.seed(42)
    print(f"\n抽查 {args.samples} 个非完全相同的 MinHash 对（精确 3-gram Jaccard）：")
    for i, j in random.sample(non_exact, min(args.samples, len(non_exact))):
        print(
            f"  J={exact_jaccard(texts[i], texts[j]):.3f} | {rows[i][1]}:{rows[i][2][:50]} "
            f"<> {rows[j][1]}:{rows[j][2][:50]} | len {len(texts[i])}/{len(texts[j])}"
        )


if __name__ == "__main__":
    main()
