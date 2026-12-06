-- 岗位向量（M4 embedding 基线 / M5 混合 RAG）。需要 pgvector 扩展（compose 用 pgvector/pgvector:pg16）。
-- 维度不在列上写死：同一张表可存不同模型的向量（按 model 区分），检索时只比同模型的行。
-- 当前规模（数千～数万行）用精确扫描；上 HNSW 时按模型建表达式索引，如
--   CREATE INDEX ON job_embeddings USING hnsw ((embedding::vector(384)) vector_cosine_ops)
--   WHERE model = 'intfloat/multilingual-e5-small';
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS job_embeddings (
    key         TEXT NOT NULL REFERENCES jobs (key) ON DELETE CASCADE,
    model       TEXT NOT NULL,
    embedding   vector NOT NULL,
    text_hash   TEXT NOT NULL,             -- 生成向量时 标题+JD 的 md5，JD 变了就重算
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (key, model)
);
