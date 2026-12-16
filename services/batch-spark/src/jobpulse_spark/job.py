"""命令行入口：读备份 → Spark 聚合 → 写 Parquet / Postgres，打印一行 JSON 计数与耗时。

  uv run python -m jobpulse_spark.job --backup jobs.db [--parquet out/] [--pg]
--pg 时连接串取环境变量 DATABASE_URL。
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from .sink import write_pg
from .trends import aggregate, load_backup, make_spark


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backup", required=True, help="解压后的 tt-job-watch SQLite 备份")
    ap.add_argument("--source", default="", help="写进 skill_trends.source 的批次标识")
    ap.add_argument("--parquet", help="可选：聚合结果写 Parquet 目录")
    ap.add_argument("--pg", action="store_true", help="写 Postgres（DATABASE_URL）")
    ap.add_argument("--partitions", type=int, default=8, help="spark.sql.shuffle.partitions")
    ap.add_argument("--driver-memory", default="1g")
    ap.add_argument("--cores", default="*", help="local[N] 的 N（Python worker 并发数）")
    a = ap.parse_args(argv)

    t0 = time.perf_counter()
    spark = make_spark(
        shuffle_partitions=a.partitions, driver_memory=a.driver_memory, cores=a.cores
    )
    t1 = time.perf_counter()
    jobs = load_backup(spark, a.backup).cache()
    n_jobs = jobs.count()
    t2 = time.perf_counter()
    agg = aggregate(jobs)
    rows = [tuple(r) for r in agg.collect()]
    t3 = time.perf_counter()
    if a.parquet:
        agg.write.mode("overwrite").parquet(a.parquet)
    if a.pg:
        write_pg(os.environ["DATABASE_URL"], rows, a.source or Path(a.backup).name)
    t4 = time.perf_counter()
    spark.stop()
    print(
        json.dumps(
            {
                "jobs": n_jobs,
                "trend_rows": len(rows),
                "weeks": len({r[0] for r in rows}),
                "spark_start_s": round(t1 - t0, 2),
                "load_s": round(t2 - t1, 2),
                "aggregate_s": round(t3 - t2, 2),
                "write_s": round(t4 - t3, 2),
                "total_s": round(t4 - t0, 2),
            }
        )
    )


if __name__ == "__main__":
    main()
