-- 0006：简历（应用层 AES-GCM 密文）与只追加的敏感数据访问审计。
CREATE TABLE IF NOT EXISTS resumes (
    user_id     UUID PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    content_enc TEXT NOT NULL,          -- v1:<keyId>:<base64(iv||ct)>，明文不落库
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS access_audit (
    id              BIGSERIAL PRIMARY KEY,
    actor_id        UUID NOT NULL,       -- 谁
    subject_user_id UUID NOT NULL,       -- 访问了哪个用户的数据（不设外键：用户删了审计也要留）
    action          TEXT NOT NULL CHECK (action IN ('READ', 'WRITE', 'DELETE')),
    resource        TEXT NOT NULL,
    at              TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS access_audit_subject_idx ON access_audit (subject_user_id, id DESC);

CREATE OR REPLACE FUNCTION access_audit_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'access_audit is append-only';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS access_audit_no_mutation ON access_audit;
CREATE TRIGGER access_audit_no_mutation BEFORE UPDATE OR DELETE OR TRUNCATE ON access_audit
    FOR EACH STATEMENT EXECUTE FUNCTION access_audit_append_only();
