CREATE TABLE IF NOT EXISTS px_tenant_chat_event_archives (
    tenant_id VARCHAR(64) NOT NULL,
    room_id VARCHAR(64) NOT NULL,
    archived BOOLEAN NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    changed_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (tenant_id, room_id),
    FOREIGN KEY (tenant_id, room_id) REFERENCES px_tenant_chat_event_rooms (tenant_id, room_id)
);
