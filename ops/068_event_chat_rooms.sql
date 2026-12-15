CREATE TABLE IF NOT EXISTS px_tenant_chat_event_rooms (
    tenant_id VARCHAR(64) NOT NULL,
    room_id VARCHAR(64) NOT NULL,
    event_id VARCHAR(64) NOT NULL,
    PRIMARY KEY (tenant_id, room_id),
    FOREIGN KEY (tenant_id, room_id) REFERENCES px_tenant_chat_rooms (tenant_id, id)
);
