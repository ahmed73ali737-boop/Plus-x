CREATE TABLE IF NOT EXISTS px_tenant_chat_event_reopen_delegates (
    tenant_id VARCHAR(64) NOT NULL,
    room_id VARCHAR(64) NOT NULL,
    archive_revision INTEGER NOT NULL CHECK (archive_revision > 0),
    owner_revision INTEGER NOT NULL CHECK (owner_revision > 0),
    user_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    joined_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (tenant_id, room_id),
    FOREIGN KEY (tenant_id, room_id) REFERENCES px_tenant_chat_event_archives (tenant_id, room_id)
);
