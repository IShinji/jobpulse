"""写数仓表 skill_trends（迁移 migrations/0005_skill_trends.sql）。

聚合结果很小（周 × 技能 × 方向，几千行），collect 到 driver 后用一条事务整表替换，
看板读者要么看到旧结果、要么看到新结果；免去 Spark JDBC 驱动 jar 的依赖。
"""

from __future__ import annotations

UPSERT = (
    "INSERT INTO skill_trends (week, skill, direction, new_jobs, active_jobs, source)"
    " VALUES (%s, %s, %s, %s, %s, %s)"
    " ON CONFLICT (week, skill, direction) DO UPDATE SET new_jobs = EXCLUDED.new_jobs,"
    " active_jobs = EXCLUDED.active_jobs, source = EXCLUDED.source, computed_at = now()"
)


def write_rows(cur, rows, source: str) -> None:
    """rows: (week, skill, direction, new_jobs, active_jobs)。调用方负责提交事务。"""
    cur.execute("DELETE FROM skill_trends")
    cur.executemany(UPSERT, [(*r, source) for r in rows])


def write_pg(dsn: str, rows, source: str) -> None:
    import psycopg

    with psycopg.connect(dsn) as con, con.cursor() as cur:
        write_rows(cur, rows, source)
