-- 岗位主表：由 tt-job-watch 备份导入，之后由 collector 写入。
CREATE TABLE IF NOT EXISTS jobs (
    key            TEXT PRIMARY KEY,          -- <source>:<来源岗位 ID>，沿用 tt-job-watch 的键
    source         TEXT NOT NULL,
    source_job_id  TEXT NOT NULL,
    code           TEXT NOT NULL DEFAULT '',
    title          TEXT NOT NULL DEFAULT '',
    cities         TEXT[] NOT NULL DEFAULT '{}',
    state          TEXT NOT NULL DEFAULT '',
    country        TEXT NOT NULL DEFAULT '',
    category       TEXT NOT NULL DEFAULT '',
    recruit_type   TEXT NOT NULL DEFAULT '',
    description    TEXT NOT NULL DEFAULT '',  -- JD 全文：职责
    requirement    TEXT NOT NULL DEFAULT '',  -- JD 全文：要求
    url            TEXT NOT NULL DEFAULT '',
    published_at   TIMESTAMPTZ,
    first_seen_at  TIMESTAMPTZ,
    last_seen_at   TIMESTAMPTZ,
    online         BOOLEAN NOT NULL DEFAULT FALSE,
    imported_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS jobs_source_online ON jobs (source, online);
CREATE INDEX IF NOT EXISTS jobs_last_seen ON jobs (last_seen_at);
