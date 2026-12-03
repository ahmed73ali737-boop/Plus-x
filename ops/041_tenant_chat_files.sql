-- Private chat attachment metadata; bytes are never placed in public media.

CREATE TABLE IF NOT EXISTS px_tenant_chat_files (
	id VARCHAR(64) NOT NULL,
	tenant_id VARCHAR(64) NOT NULL,
	room_id VARCHAR(64) NOT NULL,
	message_id VARCHAR(64) NOT NULL,
	author_id VARCHAR(64) NOT NULL,
	request_key VARCHAR(96) NOT NULL,
	filename VARCHAR(160) NOT NULL,
	media_type VARCHAR(32) NOT NULL,
	size INTEGER NOT NULL,
	sha256 VARCHAR(64) NOT NULL,
	storage_key VARCHAR(64) NOT NULL,
	created_at VARCHAR(64) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(tenant_id, room_id) REFERENCES px_tenant_chat_rooms (tenant_id, id),
	FOREIGN KEY(tenant_id, message_id) REFERENCES px_tenant_chat_messages (tenant_id, id),
	UNIQUE (message_id, author_id, request_key),
	CHECK (size > 0 AND size <= 2097152),
	UNIQUE (storage_key)
)

;
CREATE INDEX IF NOT EXISTS px_chat_files_room ON px_tenant_chat_files (tenant_id, room_id, id);
