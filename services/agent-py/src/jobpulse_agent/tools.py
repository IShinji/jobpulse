"""Agent 工具：搜岗位 / 读 JD / 技能趋势。关键词检索版 RAG（全文检索 + ILIKE 兜底）。"""

from __future__ import annotations

import re
from typing import Any

from psycopg.rows import dict_row

from . import retrieval

_DOC = "coalesce(title,'') || ' ' || coalesce(description,'') || ' ' || coalesce(requirement,'')"


def _like(text: str) -> str:
    return "%" + re.sub(r"([\\%_])", r"\\\1", text) + "%"


SEARCH_MODES = ("keyword", "vector", "hybrid")


def search_jobs(
    conn,
    query: str,
    source: str | None = None,
    city: str | None = None,
    limit: int = 10,
    mode: str = "keyword",
    embedder=None,
) -> list[dict[str, Any]]:
    """在线岗位检索。mode：keyword（默认，全文 + ILIKE 兜底）/ vector / hybrid（RRF 融合）。

    vector / hybrid 需要传 embedder（见 retrieval.Embedder）。
    """
    if mode not in SEARCH_MODES:
        raise ValueError(f"未知检索模式 {mode!r}，可选 {SEARCH_MODES}")
    if mode != "keyword" and embedder is None:
        raise ValueError(f"{mode} 检索需要 embedder")
    limit = max(1, min(int(limit), 50))
    if mode == "vector":
        return retrieval.vector_search(conn, embedder, query, source, city, limit)
    if mode == "hybrid":
        depth = max(limit * 5, 50)  # 两路各取更深的候选再融合
        kw = _keyword_search(conn, query, source, city, depth)
        vec = retrieval.vector_search(conn, embedder, query, source, city, depth)
        by_key = {h["key"]: h for h in vec} | {h["key"]: h for h in kw}
        fused = retrieval.rrf([[h["key"] for h in kw], [h["key"] for h in vec]])
        return [by_key[k] for k in fused[:limit]]
    return _keyword_search(conn, query, source, city, limit)


def _keyword_search(conn, query, source, city, limit) -> list[dict[str, Any]]:
    sql = f"""
        SELECT key, source, title, cities, url,
               ts_rank(to_tsvector('simple', {_DOC}),
                       websearch_to_tsquery('simple', %(q)s)) AS rank
        FROM jobs
        WHERE online
          AND (to_tsvector('simple', {_DOC}) @@ websearch_to_tsquery('simple', %(q)s)
               OR {_DOC} ILIKE %(like)s)
          AND (%(source)s::text IS NULL OR source = %(source)s)
          AND (%(city)s::text IS NULL OR %(city)s = ANY(cities))
        ORDER BY rank DESC, key
        LIMIT %(limit)s
    """
    params = {"q": query, "like": _like(query), "source": source, "city": city, "limit": limit}
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(sql, params).fetchall()
    return [
        {k: r[k] for k in ("key", "source", "title", "cities", "url")} | {"rank": float(r["rank"])}
        for r in rows
    ]


def read_jd(conn, key: str) -> dict[str, Any] | None:
    """按岗位 key 读 JD 全文。"""
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(
            "SELECT key, source, title, cities, description, requirement, url, online"
            " FROM jobs WHERE key = %s",
            (key,),
        ).fetchone()
    return dict(row) if row else None


def skill_trends(conn, skills: list[str], source: str | None = None) -> list[dict[str, Any]]:
    """统计每个技能词在在线岗位 JD 中出现的岗位数（按词边界匹配，大小写不敏感），降序。"""
    out = []
    with conn.cursor() as cur:
        for skill in skills:
            pattern = "(^|[^a-z0-9])" + re.sub(r"([^A-Za-z0-9 ])", r"\\\1", skill) + "([^a-z0-9]|$)"
            (n,) = cur.execute(
                f"SELECT count(*) FROM jobs WHERE online AND ({_DOC}) ~* %s"
                " AND (%s::text IS NULL OR source = %s)",
                (pattern, source, source),
            ).fetchone()
            out.append({"skill": skill, "jobs": int(n)})
    out.sort(key=lambda r: (-r["jobs"], r["skill"]))
    return out


TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "search_jobs",
        "description": "按关键词检索在线岗位，返回 key/标题/城市/url。",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "source": {"type": "string"},
                "city": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "required": ["query"],
        },
    },
    {
        "name": "read_jd",
        "description": "按岗位 key 读取 JD 全文（职责 + 要求）。",
        "parameters": {
            "type": "object",
            "properties": {"key": {"type": "string"}},
            "required": ["key"],
        },
    },
    {
        "name": "skill_trends",
        "description": "统计给定技能词在在线岗位中出现的岗位数。",
        "parameters": {
            "type": "object",
            "properties": {
                "skills": {"type": "array", "items": {"type": "string"}},
                "source": {"type": "string"},
            },
            "required": ["skills"],
        },
    },
]
