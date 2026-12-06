# 检索评测：关键词 vs 向量 vs 混合（Issue #7）

## 怎么复现
```sh
docker run -d --name jp-eval-pg -e POSTGRES_USER=jp -e POSTGRES_PASSWORD=jp -e POSTGRES_DB=jp \
  -p 127.0.0.1:3561:5432 pgvector/pgvector:pg16
gunzip -c jobs-2026-12-05.db.gz > /某个临时目录/jobs.db      # tt-job-watch 备份，只读打开，不进仓库
cd services/agent-py && uv sync --extra ml
uv run python ../../eval/retrieval/run_eval.py --backup /某个临时目录/jobs.db \
  --dsn postgresql://jp:jp@127.0.0.1:3561/jp                 # 会 DROP 该库的 jobs，只用一次性库
```
脚本输出写入 `eval/retrieval/results.json`（含逐条查询的指标），下表直接抄自该文件。

## 设置
- 语料：2026-12-05 备份里 `source = TikTok` 且在线的岗位，3,946 条（标题 + 职责 + 要求，经 `scripts/import-jobwatch` 重建）。
- 模型：`intfloat/multilingual-e5-small`（384 维，CPU，`query:` / `passage:` 前缀，max_seq_length 512）。本机 Apple Silicon 建 3,946 条向量 77.0 秒（单次，未重复测）。
- 三种模式都走 `tools.search_jobs(..., limit=20)`：keyword = 现有全文检索（`simple` 配置）+ ILIKE 兜底；vector = pgvector 余弦精确扫描；hybrid = 两路各取 100 条候选，RRF（k=60）融合。
- 查询集：`eval/retrieval/queries.json`，30 条 = 15 个岗位方向 × 中英各一条。英文查询刻意写成「需求描述」，不照抄标题词。
- 相关性标注：规则式、可复现——岗位**标题**匹配该查询的 `relevant_title` 正则（忽略大小写）即相关；每条查询相关集 21–503 条。没有人工逐条标注。
- 指标：recall@k = |前 k 条 ∩ 相关| / min(|相关|, k)（相关集常有上百条，裸 recall@10 没有区分度，所以按 k 封顶；这时它等于 P@k）；MRR 看第一条相关结果的位置；结果不足 k 条时缺的位按不相关计。

## 结果（30 条查询平均）
| 子集 | 模式 | R@1 | R@5 | R@10 | R@20 | MRR |
|---|---|---|---|---|---|---|
| 全部 | keyword | 0.267 | 0.247 | 0.200 | 0.133 | 0.296 |
| 全部 | vector | 0.433 | 0.407 | 0.500 | 0.530 | 0.536 |
| 全部 | hybrid | 0.400 | 0.407 | 0.503 | 0.528 | 0.515 |
| 英文 15 条 | keyword | 0.533 | 0.493 | 0.400 | 0.267 | 0.593 |
| 英文 15 条 | vector | 0.800 | 0.787 | 0.753 | 0.673 | 0.880 |
| 英文 15 条 | hybrid | 0.733 | 0.787 | 0.760 | 0.670 | 0.839 |
| 中文 15 条 | keyword | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| 中文 15 条 | vector | 0.067 | 0.027 | 0.247 | 0.387 | 0.192 |
| 中文 15 条 | hybrid | 0.067 | 0.027 | 0.247 | 0.387 | 0.192 |

## 解读（如实）
- 向量明显好于关键词。关键词低的主要原因是召回条数少：自然语言查询经 `websearch_to_tsquery` 变成全词 AND，30 条里 16 条一条都没返回（中文 13 条 + 英文 3 条；另 2 条中文有返回但都不相关），其余多数不足 20 条。
- **混合没有优于向量**：R@10 高 0.003，MRR 低 0.021（q01、q21 上关键词的少量命中把不相关结果顶到了前面）；中文上关键词没有结果，混合等于向量。
- 中文查询跨语言检索英文 JD 仍然弱（MRR 0.192），只有「物流供应链」一条做到 MRR 1.0。
- 局限：标注只看标题，标题没写方向但 JD 相关的岗位会被算作不相关；正则是我定的，换规则数字会变；只评了一个模型、一个数据源、一次运行。
