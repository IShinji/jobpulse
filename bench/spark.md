# Spark 批：技能趋势聚合实测（Issue #10）

作业：`services/batch-spark`，`python -m jobpulse_spark.job`（PySpark 4.3.0，local 模式）。
读 tt-job-watch SQLite 备份（只读，JD 由 desc_ids/req_ids → paras 拼出）→ Python UDF 打标签
（复用 ml-py 的 `skills.extract_skills` 与 `classify.classify`）→ 按 周 × 技能 × 方向 聚合
`new_jobs`（first_seen 落在该周）与 `active_jobs`（该周与 [first_seen, last_seen] 有交集）。

## 环境
- 2026-12-06，macOS arm64，16 核 / 128 GB；Java：temurin 25（Spark 4.3 在 Java 25 上单测与全量作业都跑通，未改用 17/21；CI 用 21）。
- **机器很忙**：测量时本机还有其他 agent 在编译/测试，`uptime` 1 分钟负载 36–78（16 核），耗时数字偏保守、波动大，只作量级参考。
- 数据：2026-12-05 备份，解压后 185 MB SQLite，**56,984 个岗位**（含已下线），首次出现跨 11 周（周一起，UTC）；输出 **3,626 行**。
- 峰值内存：脚本每 0.5 秒对作业进程树（uv → python driver → JVM → python worker）求 RSS 之和，取最大值。

## 结果

| 并发 local[N] | shuffle 分区 | driver 内存 | 写 PG | 峰值 RSS（进程树） | 总耗时 | 其中聚合 | 运行前负载 |
|---|---|---|---|---|---|---|---|
| `*`（16） | 8 | 1g | 否 | 3,661 MB | 28.9 s | 21.2 s | 52.9 |
| 4 | 4 | 1g | 否 | 2,101 MB | 35.0 s | 28.8 s | 54.0 |
| 2 | 2 | 1g | 否 | 2,294 MB | 54.7 s | 48.3 s | 36.0 |
| 4 | 8 | 1g | 是（本机 Postgres 容器） | 2,474 MB | 52.9 s | 44.0 s | 77.7 |

各行的 Spark 启动约 3–4 s，读备份 + 建 DataFrame 约 3.5–4.4 s，写 PG（一条事务整表替换 3,626 行）1.1 s。

## 解读
- 瓶颈是 Python UDF（每个岗位跑 ~40 个技能正则 + 方向规则），聚合本身（sequence/explode/groupBy）很轻；
  并发从 16 降到 4，内存省约 1.5 GB（每个 Python worker 约 100+ MB），耗时只多约 20%。
  小内存机器上建议 `--cores 4 --partitions 4`。
- 2 并发的峰值反而略高于 4，差异在采样与 JVM 堆增长的噪声范围内，未深究为「更少并发更省内存」的结论；也没有做多次重复取中位数。
- 第一周（2026-09-21）的 `new_jobs` 是 tt-job-watch 开始跟踪时的存量回填，不代表该周真实新增；看板默认展示 `active_jobs`。

## 复现
```
gunzip -c ~/jobwatch-backups/jobs-2026-12-05.db.gz > /tmp/<目录>/jobs.db
cd services/batch-spark
uv run python -m jobpulse_spark.job --backup /tmp/<目录>/jobs.db --cores 4 --partitions 4 [--pg]
```
`--pg` 需先应用 `migrations/0001_jobs.sql`、`0005_skill_trends.sql`，连接串取 `DATABASE_URL`。
峰值内存的采样脚本未入库（简单的 `ps -o rss` 进程树轮询）。
