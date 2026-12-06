-- M2 订阅/通知服务：用户、订阅规则、通知、消费去重、通知 outbox。
CREATE TABLE IF NOT EXISTS users (
    user_id        UUID PRIMARY KEY,
    email          TEXT NOT NULL UNIQUE,
    password_hash  TEXT NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 字段之间 AND、列表内 OR、空列表 = 不限（同 jobpulse.v1.SubscriptionFilter）。
CREATE TABLE IF NOT EXISTS subscriptions (
    subscription_id  UUID PRIMARY KEY,
    user_id          UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    sources          TEXT[] NOT NULL DEFAULT '{}',
    keywords         TEXT[] NOT NULL DEFAULT '{}',
    cities           TEXT[] NOT NULL DEFAULT '{}',
    categories       TEXT[] NOT NULL DEFAULT '{}',
    channel          SMALLINT NOT NULL,          -- jobpulse.v1.NotificationChannel
    target           TEXT NOT NULL DEFAULT '',   -- 邮箱或 webhook URL
    active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS subscriptions_active ON subscriptions (active) WHERE active;
CREATE INDEX IF NOT EXISTS subscriptions_user ON subscriptions (user_id);

-- 消费端幂等：同一 event_id 只处理一次（与通知写入同一事务）。
CREATE TABLE IF NOT EXISTS processed_events (
    event_id      TEXT PRIMARY KEY,
    processed_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS notifications (
    notification_id  UUID PRIMARY KEY,
    subscription_id  UUID NOT NULL REFERENCES subscriptions(subscription_id) ON DELETE CASCADE,
    user_id          UUID NOT NULL,
    channel          SMALLINT NOT NULL,
    event_id         TEXT NOT NULL,
    job_key          TEXT NOT NULL,
    change_type      SMALLINT NOT NULL,          -- jobpulse.v1.JobChangeType
    status           SMALLINT NOT NULL,          -- jobpulse.v1.NotificationStatus
    attempts         INT NOT NULL DEFAULT 0,
    last_error       TEXT NOT NULL DEFAULT '',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at          TIMESTAMPTZ,
    UNIQUE (subscription_id, event_id)
);
CREATE INDEX IF NOT EXISTS notifications_user ON notifications (user_id, created_at DESC);

-- outbox：与通知同一事务落库，再由 relay 发到 Kafka（至少一次，投递端按 notification_id 幂等）。
CREATE TABLE IF NOT EXISTS notification_outbox (
    id            BIGSERIAL PRIMARY KEY,
    topic         TEXT NOT NULL,
    msg_key       TEXT NOT NULL,
    payload       BYTEA NOT NULL,                -- 序列化后的 jobpulse.v1.Notification
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    published_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS notification_outbox_unpublished ON notification_outbox (id) WHERE published_at IS NULL;
