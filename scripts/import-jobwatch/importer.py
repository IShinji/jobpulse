"""把 tt-job-watch 的 SQLite 备份导入 JobPulse 的 Postgres jobs 表。

- 备份以只读 + immutable 方式打开，绝不写入。
- JD 全文由 jobs.desc_ids / req_ids（paras.id 的逗号列表）按列表顺序拼接 paras.text 重建；
  每段自带换行，直接拼接即可。没有 ID 列表的旧记录回退到 description / requirement 列。

用法：
    python importer.py <backup.db> --dsn postgresql://user:pass@localhost:15432/jobpulse
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

import psycopg
from psycopg import sql

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

MIGRATION = Path(__file__).resolve().parents[2] / "migrations" / "0001_jobs.sql"

COLUMNS = (
    "key",
    "source",
    "source_job_id",
    "code",
    "title",
    "cities",
    "state",
    "country",
    "category",
    "recruit_type",
    "description",
    "requirement",
    "url",
    "published_at",
    "first_seen_at",
    "last_seen_at",
    "online",
)


class MissingParagraphError(Exception):
    """desc_ids / req_ids 引用了 paras 中不存在的 ID。"""


def _open_readonly(db: Path) -> sqlite3.Connection:
    uri = f"file:{Path(db).resolve()}?mode=ro&immutable=1"
    return sqlite3.connect(uri, uri=True)


def _join(ids: str, paras: dict[int, str], key: str) -> str:
    out = []
    for item in ids.split(","):
        raw = item.strip()
        if not raw:
            continue
        pid = int(raw)
        if pid not in paras:
            raise MissingParagraphError(f"{key}: paras.id={pid} 不存在")
        out.append(paras[pid])
    return "".join(out)


def _cities(cities: str, city: str) -> list[str]:
    if cities:
        try:
            val = json.loads(cities)
            if isinstance(val, list):
                return [str(c) for c in val]
        except json.JSONDecodeError:
            pass
    return [city] if city else []


def read_backup(db: Path) -> Iterator[dict]:
    con = _open_readonly(db)
    try:
        paras = {pid: text or "" for pid, text in con.execute("SELECT id, text FROM paras")}
        cur = con.execute(
            "SELECT key, source, id, code, title, city, state, country, category,"
            " recruit_type, description, requirement, url, first_seen, last_seen,"
            " online, published_at, cities, desc_ids, req_ids FROM jobs ORDER BY key"
        )
        for (
            key,
            source,
            sid,
            code,
            title,
            city,
            state,
            country,
            category,
            rtype,
            desc,
            req,
            url,
            first_seen,
            last_seen,
            online,
            published_at,
            cities,
            desc_ids,
            req_ids,
        ) in cur:
            yield {
                "key": key,
                "source": source or "",
                "source_job_id": sid or "",
                "code": code or "",
                "title": title or "",
                "cities": _cities(cities or "", city or ""),
                "state": state or "",
                "country": country or "",
                "category": category or "",
                "recruit_type": rtype or "",
                "description": _join(desc_ids, paras, key) if desc_ids else (desc or ""),
                "requirement": _join(req_ids, paras, key) if req_ids else (req or ""),
                "url": url or "",
                "published_at": published_at or None,
                "first_seen_at": first_seen or None,
                "last_seen_at": last_seen or None,
                "online": bool(online),
            }
    finally:
        con.close()


def load(rows: Iterable[dict], dsn: str, schema: str = "public") -> int:
    """建表（幂等）后用 COPY 进临时表，再 upsert 进 jobs。返回写入条数。"""
    with psycopg.connect(dsn) as con:
        con.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        con.execute(MIGRATION.read_text())
        con.execute("CREATE TEMP TABLE jobs_stage (LIKE jobs INCLUDING DEFAULTS) ON COMMIT DROP")
        cols = sql.SQL(", ").join(map(sql.Identifier, COLUMNS))
        n = 0
        with con.cursor() as cur:
            with cur.copy(sql.SQL("COPY jobs_stage ({}) FROM STDIN").format(cols)) as cp:
                for r in rows:
                    cp.write_row([r[c] for c in COLUMNS])
                    n += 1
            updates = sql.SQL(", ").join(
                sql.SQL("{0} = EXCLUDED.{0}").format(sql.Identifier(c))
                for c in COLUMNS
                if c != "key"
            )
            cur.execute(
                sql.SQL(
                    "INSERT INTO jobs ({cols}) SELECT {cols} FROM jobs_stage "
                    "ON CONFLICT (key) DO UPDATE SET {updates}, imported_at = now()"
                ).format(cols=cols, updates=updates)
            )
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("backup", type=Path)
    ap.add_argument("--dsn", required=True)
    ap.add_argument("--schema", default="public")
    args = ap.parse_args(argv)
    t0 = time.monotonic()
    n = load(read_backup(args.backup), args.dsn, args.schema)
    print(f"imported {n} jobs in {time.monotonic() - t0:.1f}s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
