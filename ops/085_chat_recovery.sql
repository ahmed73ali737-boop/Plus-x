CREATE TABLE IF NOT EXISTS px_chat_recovery (
    tenant_id VARCHAR(64) NOT NULL,
    room_id VARCHAR(64) NOT NULL,
    id VARCHAR(64) NOT NULL UNIQUE,
    revision INTEGER NOT NULL CHECK (revision > 0),
    owner_revision INTEGER NOT NULL CHECK (owner_revision > 0),
    archive_revision INTEGER NOT NULL CHECK (archive_revision > 0),
    scope_hash VARCHAR(64) NOT NULL,
    approvals JSON NOT NULL,
    state VARCHAR(16) NOT NULL CHECK (state IN ('collecting','ready','approved','declined','paused')),
    changed_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (tenant_id,room_id),
    FOREIGN KEY (tenant_id,room_id) REFERENCES px_tenant_chat_event_archives(tenant_id,room_id)
);
CREATE INDEX IF NOT EXISTS px_chat_recovery_queue ON px_chat_recovery(tenant_id,owner_revision,state,id);
