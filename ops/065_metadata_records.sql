-- Local tenant metadata runtime. No credential, billing, device or provider effects.
CREATE TABLE IF NOT EXISTS px_metadata_record_counters (
    tenant_id VARCHAR(64) NOT NULL,
    definition_id VARCHAR(64) NOT NULL,
    last_number BIGINT NOT NULL,
    PRIMARY KEY (tenant_id, definition_id),
    FOREIGN KEY (tenant_id, definition_id) REFERENCES px_metadata_definitions(tenant_id, id),
    CONSTRAINT px_metadata_counter_positive CHECK (last_number >= 0)
);
CREATE TABLE IF NOT EXISTS px_metadata_records (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    definition_id VARCHAR(64) NOT NULL,
    definition_version INTEGER NOT NULL,
    number BIGINT NOT NULL,
    title VARCHAR(200) NOT NULL,
    "values" JSON NOT NULL,
    state VARCHAR(64) NOT NULL,
    revision INTEGER NOT NULL,
    creator_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    assignee_id VARCHAR(64) REFERENCES px_users(id),
    contributors JSON NOT NULL,
    archived INTEGER NOT NULL,
    pending_id VARCHAR(64),
    created_at VARCHAR(64) NOT NULL,
    updated_at VARCHAR(64) NOT NULL,
    CONSTRAINT px_metadata_record_scope UNIQUE (tenant_id, id),
    CONSTRAINT px_metadata_record_number UNIQUE (tenant_id, definition_id, number),
    CONSTRAINT px_metadata_record_schema_version FOREIGN KEY (tenant_id, definition_id, definition_version)
        REFERENCES px_metadata_definition_versions(tenant_id, definition_id, version),
    CONSTRAINT px_metadata_record_positive CHECK (number > 0 AND revision > 0 AND definition_version > 0),
    CONSTRAINT px_metadata_record_archive CHECK (archived IN (0,1))
);
CREATE INDEX IF NOT EXISTS px_metadata_record_listing ON px_metadata_records(tenant_id, definition_id, state, created_at);
CREATE INDEX IF NOT EXISTS px_metadata_record_creator ON px_metadata_records(tenant_id, creator_id, id);
CREATE INDEX IF NOT EXISTS px_metadata_record_assignee ON px_metadata_records(tenant_id, assignee_id, id);
CREATE TABLE IF NOT EXISTS px_metadata_record_events (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL,
    record_id VARCHAR(64) NOT NULL,
    revision INTEGER NOT NULL,
    kind VARCHAR(24) NOT NULL,
    actor_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    at VARCHAR(64) NOT NULL,
    text TEXT NOT NULL,
    from_state VARCHAR(64),
    to_state VARCHAR(64),
    CONSTRAINT px_metadata_record_event_revision UNIQUE (tenant_id, record_id, revision),
    FOREIGN KEY (tenant_id, record_id) REFERENCES px_metadata_records(tenant_id, id),
    CONSTRAINT px_metadata_event_positive CHECK (revision > 0)
);
CREATE INDEX IF NOT EXISTS px_metadata_record_history ON px_metadata_record_events(tenant_id, record_id, revision);
CREATE TABLE IF NOT EXISTS px_metadata_record_pending (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL,
    record_id VARCHAR(64) NOT NULL,
    record_revision INTEGER NOT NULL,
    definition_revision INTEGER NOT NULL,
    live_version INTEGER NOT NULL,
    schema_hash VARCHAR(64) NOT NULL,
    record_hash VARCHAR(64) NOT NULL,
    transition_key VARCHAR(64) NOT NULL,
    transition_hash VARCHAR(64) NOT NULL,
    transition_payload JSON NOT NULL,
    proposer_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    reviewer_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    proposer_authority VARCHAR(64) NOT NULL,
    reviewer_authority VARCHAR(64) NOT NULL,
    status VARCHAR(20) NOT NULL,
    reason TEXT NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    expires_at VARCHAR(64) NOT NULL,
    decided_at VARCHAR(64),
    decided_by VARCHAR(64) REFERENCES px_users(id),
    decision_reason TEXT,
    FOREIGN KEY (tenant_id, record_id) REFERENCES px_metadata_records(tenant_id, id),
    CONSTRAINT px_metadata_pending_status CHECK (status IN ('pending','approved','rejected','cancelled','expired','invalidated')),
    CONSTRAINT px_metadata_pending_positive CHECK (record_revision > 0 AND definition_revision > 0 AND live_version > 0)
);
CREATE INDEX IF NOT EXISTS px_metadata_pending_record ON px_metadata_record_pending(tenant_id, record_id, status);
CREATE UNIQUE INDEX IF NOT EXISTS px_metadata_pending_one ON px_metadata_record_pending(tenant_id, record_id) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS px_metadata_pending_reviewer ON px_metadata_record_pending(tenant_id, reviewer_id, status);
CREATE TABLE IF NOT EXISTS px_metadata_record_receipts (
    tenant_id VARCHAR(64) NOT NULL,
    actor_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    request_key VARCHAR(96) NOT NULL,
    membership_stamp VARCHAR(128) NOT NULL,
    authority_fingerprint VARCHAR(64) NOT NULL,
    record_id VARCHAR(64) NOT NULL,
    action VARCHAR(24) NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    result JSON NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (tenant_id, actor_id, request_key),
    FOREIGN KEY (tenant_id, record_id) REFERENCES px_metadata_records(tenant_id, id)
);
