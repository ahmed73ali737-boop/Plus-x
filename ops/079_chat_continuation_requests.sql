CREATE TABLE IF NOT EXISTS px_chat_continuation_requests (
    tenant_id VARCHAR(64) NOT NULL,
    room_id VARCHAR(64) NOT NULL,
    user_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    id VARCHAR(64) NOT NULL UNIQUE,
    joined_at VARCHAR(64) NOT NULL,
    owner_revision INTEGER NOT NULL CHECK(owner_revision > 0),
    archive_revision INTEGER NOT NULL CHECK(archive_revision > 0),
    revision INTEGER NOT NULL CHECK(revision > 0),
    requested BOOLEAN NOT NULL,
    accepted BOOLEAN NOT NULL DEFAULT FALSE,
    changed_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (tenant_id, room_id, user_id),
    FOREIGN KEY (tenant_id, room_id) REFERENCES px_tenant_chat_event_archives(tenant_id, room_id)
);
CREATE INDEX IF NOT EXISTS ix_px_continuation_page ON px_chat_continuation_requests(tenant_id,owner_revision,id);
