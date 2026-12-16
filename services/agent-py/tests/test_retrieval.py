"""Embedding / 向量检索 / RRF 混合检索。单测用确定性的小假模型，不下载权重。"""

import hashlib
import math
from pathlib import Path
from typing import ClassVar

import pytest

from jobpulse_agent import retrieval, tools

VEC_MIGRATION = Path(__file__).resolve().parents[3] / "migrations" / "0004_job_embeddings.sql"


class FakeEmbedder:
    """词袋哈希到 8 维再归一化；'golang' 与 'go' 视为同义，用来体现向量检索能找到关键词找不到的。"""

    name = "fake-8"
    dim = 8
    SYN: ClassVar[dict[str, str]] = {"golang": "go"}

    def encode(self, texts, kind):
        assert kind in ("query", "passage")
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for word in t.lower().replace(",", " ").replace(".", " ").split():
                w = self.SYN.get(word, word)
                digest = hashlib.md5(w.encode(), usedforsecurity=False).hexdigest()
                v[int(digest, 16) % self.dim] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


def test_rrf_fuses_and_orders():
    fused = retrieval.rrf([["a", "b", "c"], ["c", "a", "d"]], k=60)
    assert fused[0] == "a"  # 1/61 + 1/62 最大
    assert set(fused) == {"a", "b", "c", "d"}
    assert fused.index("c") < fused.index("b")
    assert retrieval.rrf([]) == []


def test_job_text_and_e5_prefix():
    assert retrieval.job_text("T", "D", "R") == "T\nD\nR"
    assert retrieval.e5_prefix(["x"], "query") == ["query: x"]
    assert retrieval.e5_prefix(["x"], "passage") == ["passage: x"]


@pytest.fixture
def vec_conn(pg_conn):
    pg_conn.execute("DROP TABLE IF EXISTS job_embeddings")
    pg_conn.execute(VEC_MIGRATION.read_text())
    return pg_conn


def test_index_jobs_idempotent_and_vector_search(vec_conn):
    emb = FakeEmbedder()
    assert retrieval.index_jobs(vec_conn, emb) == 3  # 只给在线岗位建向量
    assert retrieval.index_jobs(vec_conn, emb) == 0  # 已有同模型向量则跳过
    hits = retrieval.vector_search(vec_conn, emb, "golang", limit=3)
    assert hits[0]["key"] == "tt:1"  # 'golang' 关键词检索命中不了，向量能命中 Go 岗位
    assert all(h["key"] != "bd:4" for h in hits)  # 只返回在线岗位
    assert set(hits[0]) >= {"key", "source", "title", "cities", "url", "score"}


def test_search_jobs_default_mode_unchanged_and_hybrid(vec_conn):
    emb = FakeEmbedder()
    retrieval.index_jobs(vec_conn, emb)
    assert tools.search_jobs(vec_conn, "golang") == []  # 默认仍是关键词
    vec = tools.search_jobs(
        vec_conn, "golang", tools.SearchOptions(mode="vector", embedder=emb, limit=2)
    )
    assert vec[0]["key"] == "tt:1"
    hyb = tools.search_jobs(
        vec_conn, "kafka", tools.SearchOptions(mode="hybrid", embedder=emb, source="bytedance")
    )
    assert [h["key"] for h in hyb] == ["bd:3"]
    with pytest.raises(ValueError):
        tools.search_jobs(vec_conn, "go", tools.SearchOptions(mode="vector"))  # 缺 embedder
    with pytest.raises(ValueError):
        tools.search_jobs(vec_conn, "go", tools.SearchOptions(mode="bogus"))
