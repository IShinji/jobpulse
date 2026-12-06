"""从备份抽样评估集：按 source 分层随机抽 N 条，输出 key/title/category/规则标签（JSONL）。

用法：uv run python scripts/sample_classify.py <jobs.db> <out.jsonl> [N] [seed] [排除的 gold.json]
输出含 JD 文本，只放仓库外（scratchpad），不进仓库。
"""

import json
import random
import sys
from collections import defaultdict

from jobpulse_ml.classify import classify
from jobpulse_ml.data import read_jobs

db, out = sys.argv[1], sys.argv[2]
n = int(sys.argv[3]) if len(sys.argv) > 3 else 180
seed = int(sys.argv[4]) if len(sys.argv) > 4 else 12
exclude = set(json.load(open(sys.argv[5]))) if len(sys.argv) > 5 else set()
by_src = defaultdict(list)
for j in read_jobs(db):
    if j["key"] not in exclude:
        by_src[j["source"]].append(j)
rng = random.Random(seed)
total = sum(len(v) for v in by_src.values())
picked = []
for src in sorted(by_src):
    v = by_src[src]
    k = max(3, round(n * len(v) / total))
    picked += rng.sample(v, min(k, len(v)))
with open(out, "w") as f:
    for j in picked:
        body = j["description"] + "\n" + j["requirement"]
        f.write(
            json.dumps(
                {
                    "key": j["key"],
                    "source": j["source"],
                    "title": j["title"],
                    "category": j["category"],
                    "rule": classify(j["title"], body),
                    "body": body[:600],
                },
                ensure_ascii=False,
            )
            + "\n"
        )
print(total, {s: len(v) for s, v in by_src.items()}, len(picked))
