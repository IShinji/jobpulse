"""向量检索与混合检索：本地 embedding（默认 intfloat/multilingual-e5-small，CPU）+ pgvector + RRF。

Embedder 协议：属性 name（模型名，入库区分）、方法 encode(texts, kind) -> list[list[float]]，
kind 为 "query" / "passage"，返回 L2 归一化向量。单测用假模型，生产用 E5Embedder。
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from typing import Any, Protocol

from psycopg.rows import dict_row

DEFAULT_MODEL = "intfloat/multilingual-e5-small"
RRF_K = 60


class Embedder(Protocol):
    name: str

    def encode(self, texts: Sequence[str], kind: str) -> list[list[float]]: ...


def e5_prefix(texts: Iterable[str], kind: str) -> list[str]:
    """E5 系列要求查询加 'query: '、文档加 'passage: '。"""
    return [f"{kind}: {t}" for t in texts]


def job_text(title: str, description: str, requirement: str) -> str:
    return "\n".join([title or "", description or "", requirement or ""])


class E5Embedder:
    """sentence-transformers 加载的本地 E5 模型（可选依赖组 ml）。权重进 HF 缓存，不进仓库。"""

    def __init__(self, model: str = DEFAULT_MODEL, batch_size: int = 32, max_seq_length: int = 512):
        from sentence_transformers import SentenceTransformer  # 延迟导入：默认安装不需要 torch

        self.name = model
        self.batch_size = batch_size
        self._m = SentenceTransformer(model, device="cpu")
        self._m.max_seq_length = max_seq_length

    def encode(self, texts: Sequence[str], kind: str) -> list[list[float]]:
        vecs = self._m.encode(
            e5_prefix(texts, kind),
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [v.tolist() for v in vecs]


def _vec_literal(v: Sequence[float]) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in v) + "]"


def index_jobs(conn, embedder: Embedder, batch: int = 64, online_only: bool = True) -> int:
    """给缺向量或 JD 已变的岗位生成向量并 upsert，返回本次写入条数（幂等）。"""
    sql = """
        SELECT j.key, j.title, j.description, j.requirement
        FROM jobs j
        LEFT JOIN job_embeddings e ON e.key = j.key AND e.model = %(m)s
        WHERE (NOT %(online)s OR j.online)
          AND (e.key IS NULL
               OR e.text_hash <> md5(concat_ws(E'\\n', j.title, j.description, j.requirement)))
        ORDER BY j.key
    """
    with conn.cursor() as cur:
        rows = cur.execute(sql, {"m": embedder.name, "online": online_only}).fetchall()
    n = 0
    for i in range(0, len(rows), batch):
        chunk = rows[i : i + batch]
        texts = [job_text(t, d, r) for _, t, d, r in chunk]
        vecs = embedder.encode(texts, "passage")
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO job_embeddings (key, model, embedding, text_hash)"
                " VALUES (%s, %s, %s::vector, %s)"
                " ON CONFLICT (key, model) DO UPDATE SET embedding = EXCLUDED.embedding,"
                " text_hash = EXCLUDED.text_hash, updated_at = now()",
                [
                    (k, embedder.name, _vec_literal(v), hashlib.md5(t.encode()).hexdigest())
                    for (k, *_), v, t in zip(chunk, vecs, texts, strict=True)
                ],
            )
        n += len(chunk)
    return n


def vector_search(
    conn,
    embedder: Embedder,
    query: str,
    source: str | None = None,
    city: str | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """按余弦相似度检索在线岗位（score = 1 - cosine distance）。"""
    limit = max(1, min(int(limit), 200))
    (qv,) = embedder.encode([query], "query")
    sql = """
        SELECT j.key, j.source, j.title, j.cities, j.url,
               1 - (e.embedding <=> %(qv)s::vector) AS score
        FROM job_embeddings e JOIN jobs j ON j.key = e.key
        WHERE e.model = %(m)s AND j.online
          AND (%(source)s::text IS NULL OR j.source = %(source)s)
          AND (%(city)s::text IS NULL OR %(city)s = ANY(j.cities))
        ORDER BY e.embedding <=> %(qv)s::vector, j.key
        LIMIT %(limit)s
    """
    params = {
        "qv": _vec_literal(qv),
        "m": embedder.name,
        "source": source,
        "city": city,
        "limit": limit,
    }
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(sql, params).fetchall()
    return [dict(r) | {"score": float(r["score"])} for r in rows]


def rrf(rankings: Sequence[Sequence[str]], k: int = RRF_K) -> list[str]:
    """Reciprocal Rank Fusion：score(d) = Σ 1/(k + rank)，rank 从 1 起；同分按首次出现顺序。"""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, key in enumerate(ranking, start=1):
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
    return sorted(scores, key=lambda key: -scores[key])
