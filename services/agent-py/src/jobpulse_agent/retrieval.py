"""向量检索与混合检索：本地 embedding（默认 intfloat/multilingual-e5-small，CPU）+ pgvector + RRF。

Embedder 协议：属性 name（模型名，入库区分）、方法 encode(texts, kind) -> list[list[float]]，
kind 为 "query" / "passage"，返回 L2 归一化向量。单测用假模型，生产用 E5Embedder。
"""

from __future__ import annotations

import hashlib
import importlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from psycopg.rows import dict_row

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence

DEFAULT_MODEL = "intfloat/multilingual-e5-small"
EMBED_MODEL_ENV = "JOBPULSE_EMBED_MODEL"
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

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        name: str | None = None,
        batch_size: int = 32,
        max_seq_length: int = 512,
    ):
        # 延迟导入：默认安装不需要 torch（可选依赖组 ml）
        model_cls = importlib.import_module("sentence_transformers").SentenceTransformer

        # 本地目录（ml-py 微调产出的 HF 格式）没有 sentence-transformers 配置时，
        # SentenceTransformer 自动补 mean pooling，与 ml-py TwoTower 的池化一致。
        self.name = name or model
        self.batch_size = batch_size
        self._m = model_cls(model, device="cpu")
        self._m.max_seq_length = max_seq_length

    def encode(self, texts: Sequence[str], kind: str) -> list[list[float]]:
        vecs = self._m.encode(
            e5_prefix(texts, kind),
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [v.tolist() for v in vecs]


def embedder_from_env(
    env: Mapping[str, str] | None = None, loader: Callable[..., Embedder] = E5Embedder
) -> Embedder:
    """JOBPULSE_EMBED_MODEL：不设 = 基座 E5；HF 模型名原样传；以 / . ~ 开头视为本地微调目录。

    本地目录缺失或不是 HF 模型目录时直接报错，不静默回退到基座（否则会把两种向量混在一起比较）。
    入库的 model 名用 local:<目录名>，不带本机绝对路径。
    """
    env = os.environ if env is None else env
    spec = (env.get(EMBED_MODEL_ENV) or "").strip()
    if not spec:
        return loader(DEFAULT_MODEL, None)
    if not spec.startswith(("/", ".", "~")):
        return loader(spec, None)
    p = Path(spec).expanduser()
    if not p.is_dir():
        raise FileNotFoundError(
            f"{EMBED_MODEL_ENV}={spec} 目录不存在；用 services/ml-py/scripts/run_ranking.py"
            " --save-model 产出微调编码器"
        )
    if not (p / "config.json").is_file():
        raise FileNotFoundError(f"{EMBED_MODEL_ENV}={spec} 缺 config.json，不是 HF 模型目录")
    return loader(str(p.resolve()), f"local:{p.name}")


def _vec_literal(v: Sequence[float]) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in v) + "]"


def index_jobs(conn, embedder: Embedder, batch: int = 64, *, online_only: bool = True) -> int:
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
                    (
                        k,
                        embedder.name,
                        _vec_literal(v),
                        hashlib.md5(t.encode(), usedforsecurity=False).hexdigest(),
                    )
                    for (k, *_), v, t in zip(chunk, vecs, texts, strict=True)
                ],
            )
        n += len(chunk)
    return n


@dataclass(frozen=True)
class Scope:
    """检索的过滤范围：来源 / 城市，None 表示不限。"""

    source: str | None = None
    city: str | None = None


def vector_search(
    conn,
    embedder: Embedder,
    query: str,
    scope: Scope | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """按余弦相似度检索在线岗位（score = 1 - cosine distance）。"""
    scope = scope or Scope()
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
        "source": scope.source,
        "city": scope.city,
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
