import os
from pathlib import Path

import psycopg
import pytest

MIGRATION = Path(__file__).resolve().parents[3] / "migrations" / "0001_jobs.sql"

JOBS = [
    (
        "tt:1",
        "tiktok",
        "1",
        "Backend Engineer - Go",
        ["San Jose"],
        "Build distributed services in Go and Kafka.",
        "3+ years Go, Kafka, Postgres.",
        "https://jobs.example.org/tt/1",
        True,
    ),
    (
        "tt:2",
        "tiktok",
        "2",
        "Frontend Engineer",
        ["Seattle"],
        "Build web apps with React and TypeScript.",
        "React, TypeScript.",
        "https://jobs.example.org/tt/2",
        True,
    ),
    (
        "bd:3",
        "bytedance",
        "3",
        "Data Engineer",
        ["San Jose"],
        "Pipelines with Spark and Kafka.",
        "Python, Spark, Kafka.",
        "https://jobs.example.org/bd/3",
        True,
    ),
    (
        "bd:4",
        "bytedance",
        "4",
        "Old Go Role",
        ["Austin"],
        "Legacy Go services.",
        "Go.",
        "https://jobs.example.org/bd/4",
        False,
    ),
]


@pytest.fixture
def pg_conn():
    dsn = os.environ.get("JOBPULSE_PG_DSN")
    if not dsn:
        pytest.skip("需要 JOBPULSE_PG_DSN（make up 或 CI 的 postgres service）")
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS jobs CASCADE")
        conn.execute(MIGRATION.read_text())
        for k, src, sid, title, cities, desc, req, url, online in JOBS:
            conn.execute(
                "INSERT INTO jobs (key, source, source_job_id, title, cities, description,"
                " requirement, url, online, last_seen_at) VALUES"
                " (%s,%s,%s,%s,%s,%s,%s,%s,%s, now())",
                (k, src, sid, title, cities, desc, req, url, online),
            )
        yield conn
