CREATE TABLE IF NOT EXISTS px_tenant_chat_successors (
    tenant_id VARCHAR(64) NOT NULL,
    source_room_id VARCHAR(64) NOT NULL,
    target_room_id VARCHAR(64) NOT NULL,
    archive_revision INTEGER NOT NULL CHECK (archive_revision > 0),
    created_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (tenant_id, source_room_id),
    UNIQUE (tenant_id, target_room_id),
    CHECK (source_room_id <> target_room_id),
    FOREIGN KEY (tenant_id, source_room_id) REFERENCES px_tenant_chat_event_archives (tenant_id, room_id),
    FOREIGN KEY (tenant_id, target_room_id) REFERENCES px_tenant_chat_event_rooms (tenant_id, room_id)
);
