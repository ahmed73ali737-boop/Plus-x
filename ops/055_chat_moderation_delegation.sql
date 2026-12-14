-- Report-specific temporary review. No historical consent, message, attachment,
-- action, or financial record is rewritten or erased by this migration.
CREATE TABLE IF NOT EXISTS px_tenant_chat_moderation_consents (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL,
    report_id VARCHAR(64) NOT NULL,
    kind VARCHAR(16) NOT NULL,
    appeal_revision INTEGER NOT NULL DEFAULT 0,
    actor_id VARCHAR(64) NOT NULL,
    actor_stamp VARCHAR(64) NOT NULL,
    version VARCHAR(64) NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    request_key VARCHAR(96) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    result_revision INTEGER NOT NULL,
    FOREIGN KEY (tenant_id, report_id) REFERENCES px_tenant_chat_reports(tenant_id, id),
    UNIQUE (tenant_id, actor_id, request_key),
    UNIQUE (tenant_id, report_id, result_revision),
    CHECK (kind IN ('report','appeal')),
    CHECK (version IN ('reported-message-v1','reported-message-v2')),
    CHECK ((kind = 'report' AND appeal_revision = 0) OR (kind = 'appeal' AND appeal_revision > 0)),
    CHECK (result_revision > 0)
);

CREATE TABLE IF NOT EXISTS px_tenant_chat_reviewer_grants (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL,
    report_id VARCHAR(64) NOT NULL,
    scope VARCHAR(16) NOT NULL,
    reviewer_id VARCHAR(64) NOT NULL,
    reviewer_stamp VARCHAR(64) NOT NULL,
    granted_by VARCHAR(64) NOT NULL,
    grantor_stamp VARCHAR(64) NOT NULL,
    owner_revision INTEGER NOT NULL,
    consent_revision INTEGER NOT NULL,
    appeal_revision INTEGER NOT NULL DEFAULT 0,
    appeal_consent_revision INTEGER NOT NULL DEFAULT 0,
    created_at VARCHAR(64) NOT NULL,
    expires_at VARCHAR(64) NOT NULL,
    request_key VARCHAR(96) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    result_revision INTEGER NOT NULL,
    revoked_at VARCHAR(64),
    revoked_by VARCHAR(64),
    revoked_by_stamp VARCHAR(64),
    revoked_owner_revision INTEGER,
    revoke_request_key VARCHAR(96),
    revoke_request_hash VARCHAR(64),
    revoke_result_revision INTEGER,
    FOREIGN KEY (tenant_id, report_id) REFERENCES px_tenant_chat_reports(tenant_id, id),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, granted_by, request_key),
    UNIQUE (tenant_id, revoked_by, revoke_request_key),
    CHECK (scope IN ('report','appeal')),
    CHECK (owner_revision > 0),
    CHECK (consent_revision > 0),
    CHECK (result_revision > 0),
    CHECK (expires_at > created_at),
    CHECK ((scope = 'report' AND appeal_revision = 0 AND appeal_consent_revision = 0)
        OR (scope = 'appeal' AND appeal_revision > 0 AND appeal_consent_revision > 0))
);

CREATE TABLE IF NOT EXISTS px_tenant_chat_moderation_action_access (
    action_id VARCHAR(64) PRIMARY KEY REFERENCES px_tenant_chat_moderation_actions(id),
    tenant_id VARCHAR(64) NOT NULL,
    actor_stamp VARCHAR(64) NOT NULL,
    actor_role VARCHAR(16) NOT NULL,
    owner_revision INTEGER NOT NULL,
    grant_id VARCHAR(64),
    consent_revision INTEGER NOT NULL,
    appeal_revision INTEGER NOT NULL DEFAULT 0,
    reviewer_shared BOOLEAN NOT NULL DEFAULT FALSE,
    FOREIGN KEY (tenant_id, grant_id) REFERENCES px_tenant_chat_reviewer_grants(tenant_id, id),
    CHECK (actor_role IN ('owner','reviewer','author')),
    CHECK (owner_revision > 0),
    CHECK (consent_revision > 0),
    CHECK (appeal_revision >= 0)
);

CREATE INDEX IF NOT EXISTS px_chat_moderation_consent_latest
    ON px_tenant_chat_moderation_consents(tenant_id, report_id, kind, appeal_revision, result_revision);
CREATE INDEX IF NOT EXISTS px_chat_reviewer_queue
    ON px_tenant_chat_reviewer_grants(tenant_id, reviewer_id, expires_at, report_id);
CREATE INDEX IF NOT EXISTS px_chat_report_grants
    ON px_tenant_chat_reviewer_grants(tenant_id, report_id, created_at);
