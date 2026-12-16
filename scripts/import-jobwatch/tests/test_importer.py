import os
import sqlite3
from pathlib import Path

import importer
import psycopg
import pytest

SCHEMA = """
CREATE TABLE jobs (
    key TEXT PRIMARY KEY, source TEXT, id TEXT, code TEXT, title TEXT,
    city TEXT, state TEXT, country TEXT, category TEXT, recruit_type TEXT,
    description TEXT, requirement TEXT, url TEXT,
    first_seen TEXT, last_seen TEXT, online INTEGER, baseline INTEGER DEFAULT 0,
    pub INTEGER DEFAULT 1, ref TEXT DEFAULT '', ref_url TEXT DEFAULT '',
    raw TEXT DEFAULT '', published_at TEXT DEFAULT '', cities TEXT DEFAULT '',
    desc_ids TEXT DEFAULT '', req_ids TEXT DEFAULT '');
CREATE TABLE paras (id INTEGER PRIMARY KEY, text TEXT);
"""


@pytest.fixture
def backup(tmp_path):
    db = tmp_path / "jobs.db"
    con = sqlite3.connect(db)
    con.executescript(SCHEMA)
    con.executemany(
        "INSERT INTO paras(id, text) VALUES (?, ?)",
        [
            (1, "About us.\n"),
            (2, "\n"),
            (3, "Responsibilities:\n"),
            (4, "Build things.\n"),
            (5, "Requirements:\n"),
            (6, "Go or Rust."),
        ],
    )
    con.executemany(
        "INSERT INTO jobs(key, source, id, code, title, city, state, country,"
        " category, recruit_type, description, requirement, url, first_seen,"
        " last_seen, online, published_at, cities, desc_ids, req_ids)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            (
                "TikTok:100",
                "TikTok",
                "100",
                "A1",
                "Backend Engineer",
                "San Jose",
                "CA",
                "US",
                "R&D",
                "Full-time",
                "",
                "",
                "https://example.org/j/100",
                "2026-09-24T06:33:46.429Z",
                "2026-12-05T12:00:00.824Z",
                1,
                "2026-09-18T03:38:12.998Z",
                '["San Jose","Seattle"]',
                "1,2,3,4",
                "5,2,6",
            ),
            # 段落 ID 顺序与 paras.id 顺序不同、且有重复：必须按列表顺序拼接
            (
                "TikTok:101",
                "TikTok",
                "101",
                "",
                "Frontend",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                "",
                0,
                "",
                "",
                "4,1,4",
                "",
            ),
            # 没有 desc_ids 的旧记录：回退到 description 列
            (
                "Microsoft:7",
                "Microsoft",
                "7",
                "",
                "SDE",
                "",
                "",
                "",
                "",
                "",
                "legacy desc",
                "legacy req",
                "",
                "",
                "",
                0,
                "",
                "",
                "",
                "",
            ),
        ],
    )
    con.commit()
    con.close()
    return db


def by_key(rows):
    return {r["key"]: r for r in rows}


def test_rebuilds_full_jd_in_id_order(backup):
    rows = by_key(importer.read_backup(backup))
    j = rows["TikTok:100"]
    assert j["description"] == "About us.\n\nResponsibilities:\nBuild things.\n"
    assert j["requirement"] == "Requirements:\n\nGo or Rust."


def test_respects_list_order_and_duplicates(backup):
    rows = by_key(importer.read_backup(backup))
    assert rows["TikTok:101"]["description"] == "Build things.\nAbout us.\nBuild things.\n"
    assert rows["TikTok:101"]["requirement"] == ""


def test_falls_back_to_legacy_columns(backup):
    rows = by_key(importer.read_backup(backup))
    assert rows["Microsoft:7"]["description"] == "legacy desc"
    assert rows["Microsoft:7"]["requirement"] == "legacy req"


def test_maps_metadata(backup):
    j = by_key(importer.read_backup(backup))["TikTok:100"]
    assert j["source_job_id"] == "100"
    assert j["cities"] == ["San Jose", "Seattle"]
    assert j["online"] is True
    assert j["published_at"] == "2026-09-18T03:38:12.998Z"
    assert by_key(importer.read_backup(backup))["TikTok:101"]["published_at"] is None


def test_missing_paragraph_raises(backup):
    con = sqlite3.connect(backup)
    con.execute("UPDATE jobs SET desc_ids='1,999' WHERE key='TikTok:101'")
    con.commit()
    con.close()
    with pytest.raises(importer.MissingParagraphError):
        list(importer.read_backup(backup))


def test_opens_backup_read_only(backup):
    before = backup.stat().st_mtime_ns, backup.read_bytes()
    list(importer.read_backup(backup))
    assert (backup.stat().st_mtime_ns, backup.read_bytes()) == before
    assert not Path(str(backup) + "-wal").exists()


@pytest.mark.skipif(
    not os.environ.get("JOBPULSE_PG_DSN"), reason="需要 JOBPULSE_PG_DSN（make up 后）"
)
def test_load_into_postgres_is_idempotent(backup):
    dsn = os.environ["JOBPULSE_PG_DSN"]
    with psycopg.connect(dsn) as con:
        con.execute("DROP SCHEMA IF EXISTS import_test CASCADE")
        con.execute("CREATE SCHEMA import_test")
    try:
        for _ in range(2):
            n = importer.load(importer.read_backup(backup), dsn, schema="import_test")
            assert n == 3
        with psycopg.connect(dsn) as con:
            rows = con.execute(
                "SELECT key, description, cities FROM import_test.jobs ORDER BY key"
            ).fetchall()
        assert len(rows) == 3
        assert rows[1] == (
            "TikTok:100",
            "About us.\n\nResponsibilities:\nBuild things.\n",
            ["San Jose", "Seattle"],
        )
    finally:
        with psycopg.connect(dsn) as con:
            con.execute("DROP SCHEMA import_test CASCADE")
