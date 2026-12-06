-- M1 collector：内容哈希、fencing token、JobChanged outbox。
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS content_hash TEXT NOT NULL DEFAULT '';

-- 每个任务（<source>:page:<n>）已接受过的最大 fencing token；更小的 token 写入一律拒绝。
CREATE TABLE IF NOT EXISTS task_fences (
    task_key    TEXT PRIMARY KEY,
    token       BIGINT NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- outbox：与岗位写入同一事务落库，再由 collector 发布到 Kafka（至少一次，消费端按 event_id 幂等）。
CREATE TABLE IF NOT EXISTS job_events (
    event_id      TEXT PRIMARY KEY,
    job_key       TEXT NOT NULL,
    change_type   SMALLINT NOT NULL,          -- jobpulse.v1.JobChangeType
    payload       BYTEA NOT NULL,             -- 序列化后的 jobpulse.v1.JobChanged
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    published_at  TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS job_events_unpublished ON job_events (created_at) WHERE published_at IS NULL;
