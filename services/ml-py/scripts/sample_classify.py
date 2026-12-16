"""从备份抽样评估集：按 source 分层随机抽 N 条，输出 key/title/category/规则标签（JSONL）。

用法：uv run python scripts/sample_classify.py <jobs.db> <out.jsonl> [N] [seed] [排除的 gold.json]
输出含 JD 文本，只放仓库外（scratchpad），不进仓库。
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

from jobpulse_ml.classify import classify
from jobpulse_ml.data import read_jobs
from jobpulse_ml.seeded import SeededRandom

db, out = sys.argv[1], sys.argv[2]


def _arg(i, default, cast=str):
    return cast(sys.argv[i]) if len(sys.argv) > i else default


n = _arg(3, 180, int)
seed = _arg(4, 12, int)
exclude_path = _arg(5, None)
exclude = set(json.loads(Path(exclude_path).read_text())) if exclude_path else set()
MIN_PER_SOURCE = 3
by_src = defaultdict(list)
for j in read_jobs(db):
    if j["key"] not in exclude:
        by_src[j["source"]].append(j)
rng = SeededRandom(seed)
total = sum(len(v) for v in by_src.values())
picked = []
for src in sorted(by_src):
    v = by_src[src]
    k = max(MIN_PER_SOURCE, round(n * len(v) / total))
    picked += rng.sample(v, min(k, len(v)))
with Path(out).open("w") as f:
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
