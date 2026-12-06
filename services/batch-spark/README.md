# services/batch-spark

M3 批处理：技能趋势聚合（周 × 技能 × 方向）→ 数仓表 `skill_trends`（`migrations/0005_skill_trends.sql`）→ 看板 `/api/trends`。

- 数据源：tt-job-watch SQLite 备份（只读）。技能词典与方向分类直接导入 `services/ml-py/src/jobpulse_ml`（纯标准库），不复制。
- 指标：`new_jobs` = 该周首次出现；`active_jobs` = 该周在线（被抓到过）。
- 写库：聚合结果几千行，collect 后一条事务整表替换（不依赖 Spark JDBC 驱动）；`--parquet` 可另存 Parquet。
- 实测：见 `bench/spark.md`。

```
uv sync
uv run pytest -q            # 小数据 local Spark（需 Java 17+）
uv run python -m jobpulse_spark.job --backup jobs.db --cores 4 --partitions 4 [--pg] [--parquet out/]
```
