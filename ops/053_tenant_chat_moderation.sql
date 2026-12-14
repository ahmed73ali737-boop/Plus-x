-- Consented, message-specific review. Original messages, files and delivery history remain intact.
CREATE TABLE IF NOT EXISTS px_tenant_chat_reports (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL,
    room_id VARCHAR(64) NOT NULL,
    message_id VARCHAR(64) NOT NULL,
    reporter_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    reporter_stamp VARCHAR(64) NOT NULL,
    author_id VARCHAR(64) NOT NULL,
    body_snapshot TEXT NOT NULL,
    message_created_at VARCHAR(64) NOT NULL,
    reason_code VARCHAR(32) NOT NULL,
    reason TEXT NOT NULL,
    consent_version VARCHAR(64) NOT NULL,
    consented_at VARCHAR(64) NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    request_key VARCHAR(96) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    state VARCHAR(16) NOT NULL DEFAULT 'pending',
    revision INTEGER NOT NULL DEFAULT 1,
    decision_reason_code VARCHAR(32),
    decision_reason TEXT,
    decided_at VARCHAR(64),
    decided_by VARCHAR(64),
    appeal_reason TEXT,
    appealed_at VARCHAR(64),
    FOREIGN KEY (tenant_id, room_id) REFERENCES px_tenant_chat_rooms(tenant_id, id),
    FOREIGN KEY (tenant_id, message_id) REFERENCES px_tenant_chat_messages(tenant_id, id),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, reporter_id, request_key),
    UNIQUE (tenant_id, message_id, reporter_id, reporter_stamp),
    CHECK (state IN ('pending','hidden','appealed','dismissed','restored')),
    CHECK (revision > 0)
);

CREATE TABLE IF NOT EXISTS px_tenant_chat_visibility (
    tenant_id VARCHAR(64) NOT NULL,
    message_id VARCHAR(64) NOT NULL,
    room_id VARCHAR(64) NOT NULL,
    report_id VARCHAR(64) NOT NULL,
    hidden BOOLEAN NOT NULL,
    revision INTEGER NOT NULL,
    changed_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (tenant_id, message_id),
    FOREIGN KEY (tenant_id, message_id) REFERENCES px_tenant_chat_messages(tenant_id, id),
    FOREIGN KEY (tenant_id, room_id) REFERENCES px_tenant_chat_rooms(tenant_id, id),
    FOREIGN KEY (tenant_id, report_id) REFERENCES px_tenant_chat_reports(tenant_id, id),
    CHECK (revision > 0)
);

CREATE TABLE IF NOT EXISTS px_tenant_chat_moderation_rooms (
    tenant_id VARCHAR(64) NOT NULL,
    room_id VARCHAR(64) NOT NULL,
    revision INTEGER NOT NULL,
    PRIMARY KEY (tenant_id, room_id),
    FOREIGN KEY (tenant_id, room_id) REFERENCES px_tenant_chat_rooms(tenant_id, id),
    CHECK (revision > 0)
);

CREATE TABLE IF NOT EXISTS px_tenant_chat_moderation_actions (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL,
    room_id VARCHAR(64) NOT NULL,
    message_id VARCHAR(64) NOT NULL,
    report_id VARCHAR(64) NOT NULL,
    actor_id VARCHAR(64) NOT NULL,
    action VARCHAR(16) NOT NULL,
    reason_code VARCHAR(32) NOT NULL,
    reason TEXT NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    request_key VARCHAR(96) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    result_state VARCHAR(16) NOT NULL,
    result_revision INTEGER NOT NULL,
    result_visibility_revision INTEGER NOT NULL,
    result_hidden BOOLEAN NOT NULL,
    room_revision INTEGER,
    FOREIGN KEY (tenant_id, report_id) REFERENCES px_tenant_chat_reports(tenant_id, id),
    FOREIGN KEY (tenant_id, message_id) REFERENCES px_tenant_chat_messages(tenant_id, id),
    FOREIGN KEY (tenant_id, room_id) REFERENCES px_tenant_chat_rooms(tenant_id, id),
    UNIQUE (tenant_id, actor_id, request_key),
    UNIQUE (tenant_id, room_id, room_revision),
    CHECK (action IN ('hide','dismiss','restore','uphold','appeal'))
);

CREATE INDEX IF NOT EXISTS px_chat_reports_queue ON px_tenant_chat_reports(tenant_id, state, created_at, id);
CREATE INDEX IF NOT EXISTS px_chat_moderation_changes ON px_tenant_chat_moderation_actions(tenant_id, room_id, room_revision);
