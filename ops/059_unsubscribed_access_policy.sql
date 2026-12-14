-- Policy publication alone never changes tenant access. Each transition requires
-- its own current impact preview and an immutable internal notice receipt.
CREATE TABLE IF NOT EXISTS px_unsubscribed_policy_drafts (
    id VARCHAR(16) PRIMARY KEY, revision INTEGER NOT NULL CHECK (revision > 0),
    definition JSON NOT NULL, state VARCHAR(16) NOT NULL,
    author_id VARCHAR(64) NOT NULL REFERENCES px_users(id), submitted_by VARCHAR(64) REFERENCES px_users(id),
    updated_at VARCHAR(64) NOT NULL, review_reason TEXT,
    CHECK (state IN ('draft','submitted','approved','rejected'))
);
CREATE TABLE IF NOT EXISTS px_unsubscribed_policy_versions (
    version INTEGER PRIMARY KEY CHECK (version > 0), definition JSON NOT NULL,
    draft_revision INTEGER NOT NULL, author_id VARCHAR(64) NOT NULL, submitted_by VARCHAR(64) NOT NULL,
    approved_by VARCHAR(64) NOT NULL, published_at VARCHAR(64) NOT NULL, request_key VARCHAR(140) NOT NULL,
    reason TEXT NOT NULL, UNIQUE (approved_by, request_key),
    CHECK (approved_by <> author_id AND approved_by <> submitted_by)
);
CREATE TABLE IF NOT EXISTS px_unsubscribed_transitions (
    tenant_id VARCHAR(64) PRIMARY KEY REFERENCES px_tenants(id), revision INTEGER NOT NULL CHECK (revision > 0),
    version INTEGER NOT NULL REFERENCES px_unsubscribed_policy_versions(version), definition JSON NOT NULL,
    noticed_at VARCHAR(64) NOT NULL, grace_until VARCHAR(64) NOT NULL, actor_id VARCHAR(64) NOT NULL,
    notice_channel VARCHAR(32) NOT NULL
);
CREATE TABLE IF NOT EXISTS px_unsubscribed_transition_receipts (
    id VARCHAR(64) PRIMARY KEY, tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    actor_id VARCHAR(64) NOT NULL, request_key VARCHAR(140) NOT NULL, request_hash VARCHAR(64) NOT NULL,
    response JSON NOT NULL, created_at VARCHAR(64) NOT NULL, UNIQUE (tenant_id, actor_id, request_key)
);
