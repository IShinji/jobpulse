"""技能趋势：周 × 技能 × 方向 的新增岗位数（首次出现）与在线岗位数。

- 首次出现：first_seen 落在该周（周一起，UTC）。
- 在线：该周与 [first_seen, last_seen] 有交集（岗位在该周至少被抓到过一次）。
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as sf
from pyspark.sql import types as st

from . import rules

JOB_SCHEMA = st.StructType(
    [
        st.StructField("key", st.StringType(), nullable=False),
        st.StructField("source", st.StringType()),
        st.StructField("title", st.StringType()),
        st.StructField("body", st.StringType()),
        st.StructField("first_seen", st.StringType()),
        st.StructField("last_seen", st.StringType()),
    ]
)


def make_spark(
    app: str = "jobpulse-skill-trends",
    shuffle_partitions: int = 8,
    driver_memory: str = "1g",
    cores: str = "*",
) -> SparkSession:
    _ = rules.ML_SRC  # 先导入 rules：把 ml-py 路径写进 PYTHONPATH，再拉起 JVM
    return (
        SparkSession.builder.master(f"local[{cores}]")
        .appName(app)
        .config("spark.driver.memory", driver_memory)
        .config("spark.sql.shuffle.partitions", str(shuffle_partitions))
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.ui.enabled", "false")
        .getOrCreate()
    )


def _parse(ts: str | None) -> dt.datetime | None:
    if not ts:
        return None
    return dt.datetime.fromisoformat(ts)


def week_starts(first_seen: str | None, last_seen: str | None) -> list[dt.date]:
    """参考实现（测试用）：岗位在线覆盖到的每个周一。Spark 里用内置 sequence 实现同一逻辑。"""
    a = _parse(first_seen)
    if a is None:
        return []
    b = _parse(last_seen) or a
    w = a.date() - dt.timedelta(days=a.weekday())
    end = b.date()
    out = []
    while w <= end:
        out.append(w)
        w += dt.timedelta(days=7)
    return out


def read_backup_rows(db: Path | str):
    """只读打开 tt-job-watch 的 SQLite 备份。

    JD = desc_ids/req_ids → paras 拼接（无 id 时用原文列）。
    """
    con = sqlite3.connect(f"file:{Path(db).resolve()}?mode=ro&immutable=1", uri=True)
    try:
        paras = {i: t or "" for i, t in con.execute("SELECT id, text FROM paras")}

        def join(ids: str | None, raw: str | None) -> str:
            if ids:
                return "".join(paras.get(int(x), "") for x in ids.split(",") if x.strip())
            return raw or ""

        q = (
            "SELECT key, source, title, description, requirement, first_seen, last_seen,"
            " desc_ids, req_ids FROM jobs"
        )
        for key, src, title, desc, req, fs, ls, dids, rids in con.execute(q):
            body = join(dids, desc) + "\n" + join(rids, req)
            yield (key, src or "", title or "", body, fs, ls)
    finally:
        con.close()


def load_backup(spark: SparkSession, db: Path | str, num_slices: int = 16) -> DataFrame:
    rows = list(read_backup_rows(db))
    return spark.createDataFrame(spark.sparkContext.parallelize(rows, num_slices), JOB_SCHEMA)


_TAG = st.StructType(
    [
        st.StructField("direction", st.StringType()),
        st.StructField("skills", st.ArrayType(st.StringType())),
    ]
)


@sf.udf(returnType=_TAG)
def _tag_udf(title, body):
    d, s = rules.tag(title, body)
    return (d, s)


def aggregate(jobs: DataFrame) -> DataFrame:
    fs = sf.to_timestamp("first_seen")
    ls = sf.coalesce(sf.to_timestamp("last_seen"), fs)
    first_week = sf.to_date(sf.date_trunc("week", fs))
    last_week = sf.to_date(sf.date_trunc("week", ls))
    tagged = (
        jobs.where(fs.isNotNull())
        .select(
            "key",
            _tag_udf("title", "body").alias("t"),
            first_week.alias("first_week"),
            sf.sequence(first_week, last_week, sf.expr("INTERVAL 1 WEEK")).alias("weeks"),
        )
        .select(
            "key",
            sf.col("t.direction").alias("direction"),
            sf.explode("t.skills").alias("skill"),
            "first_week",
            "weeks",
        )
    )
    return (
        tagged.select("skill", "direction", "first_week", sf.explode("weeks").alias("week"))
        .groupBy("week", "skill", "direction")
        .agg(
            sf.sum((sf.col("week") == sf.col("first_week")).cast("int")).alias("new_jobs"),
            sf.count(sf.lit(1)).alias("active_jobs"),
        )
        .orderBy("week", "skill", "direction")
    )
