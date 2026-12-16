"""读 tt-job-watch 备份（只读、immutable）：JD 正文由 desc_ids / req_ids 指向 paras 拼成。"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING

from jobpulse_ml.seeded import SeededRandom

if TYPE_CHECKING:
    from collections.abc import Iterator


def _open(db: Path | str) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{Path(db).resolve()}?mode=ro&immutable=1", uri=True)


def _join(ids: str, paras: dict[int, str]) -> str:
    return "".join(paras.get(int(x), "") for x in ids.split(",") if x.strip())


def read_jobs(
    db: Path | str, source: str | None = None, *, online_only: bool = True
) -> Iterator[dict]:
    con = _open(db)
    try:
        paras = {i: t or "" for i, t in con.execute("SELECT id, text FROM paras")}
        rows = con.execute(
            "SELECT key, source, title, category, recruit_type, description, requirement,"
            " online, cities, city, desc_ids, req_ids FROM jobs ORDER BY key"
        )
        for key, src, title, cat, rtype, desc, req, online, cities, city, dids, rids in rows:
            if source is not None and src != source:
                continue
            if online_only and not online:
                continue
            try:
                cl = json.loads(cities) if cities else ([city] if city else [])
            except json.JSONDecodeError:
                cl = [city] if city else []
            yield {
                "key": key,
                "source": src or "",
                "title": title or "",
                "category": cat or "",
                "recruit_type": rtype or "",
                "description": _join(dids, paras) if dids else (desc or ""),
                "requirement": _join(rids, paras) if rids else (req or ""),
                "cities": cl if isinstance(cl, list) else [],
                "online": bool(online),
            }
    finally:
        con.close()


def click_stats(db: Path | str) -> dict:
    """如实统计 link_clicks：行数、点击数、去重岗位；表里有没有用户/会话/曝光字段。"""
    con = _open(db)
    try:
        cols = [r[1] for r in con.execute("PRAGMA table_info(link_clicks)")]
        rows, clicks, jobs = con.execute(
            "SELECT count(*), coalesce(sum(clicks),0), count(DISTINCT key) FROM link_clicks"
        ).fetchone()
        by_kind = {
            k: {"rows": r, "clicks": c, "distinct_jobs": j}
            for k, r, c, j in con.execute(
                "SELECT kind, count(*), sum(clicks), count(DISTINCT key) FROM link_clicks"
                " GROUP BY kind"
            )
        }
        dates = con.execute("SELECT min(date), max(date) FROM link_clicks").fetchone()
    finally:
        con.close()
    low = {c.lower() for c in cols}
    return {
        "columns": cols,
        "rows": rows,
        "clicks": clicks,
        "distinct_jobs": jobs,
        "by_kind": by_kind,
        "date_range": list(dates),
        "has_user_or_session": bool(low & {"user", "user_id", "uid", "session", "session_id"}),
        "has_impressions": bool(low & {"impressions", "shows", "views", "exposure"}),
    }


_LEVEL = re.compile(r"\b(senior|sr\.?|junior|jr\.?|staff|principal|lead|intern|ii|iii|iv|i)\b")


def title_group(title: str) -> str:
    """同模板岗位归一：去掉 ' - 团队' 后缀、括号、职级词、数字与标点。"""
    t = title.lower()
    t = re.split(r"\s[-–—|]\s|,", t)[0]
    t = re.sub(r"[\(（\[].*?[\)）\]]", " ", t)
    t = _LEVEL.sub(" ", t)
    t = re.sub(r"[\d\W_]+", " ", t)
    return " ".join(t.split())


def group_split(jobs: list[dict], test_frac: float, seed: int) -> tuple[list[dict], list[dict]]:
    """按 title_group 分组随机切分：同模板岗位只出现在一侧，防止模板泄漏。"""
    groups = sorted({title_group(j["title"]) for j in jobs})
    SeededRandom(seed).shuffle(groups)
    test_groups = set(groups[: max(1, round(len(groups) * test_frac))])
    tr = [j for j in jobs if title_group(j["title"]) not in test_groups]
    te = [j for j in jobs if title_group(j["title"]) in test_groups]
    return tr, te
