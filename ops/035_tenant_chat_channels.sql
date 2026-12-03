-- Tenant-private chat and transactional provider outbox. No provider is activated.

CREATE TABLE IF NOT EXISTS px_tenant_chat_rooms (
	id VARCHAR(64) NOT NULL, 
	tenant_id VARCHAR(64) NOT NULL, 
	name VARCHAR(160) NOT NULL, 
	creator_id VARCHAR(64) NOT NULL, 
	request_key VARCHAR(96) NOT NULL, 
	request_hash VARCHAR(64) NOT NULL, 
	sequence INTEGER DEFAULT '0' NOT NULL, 
	created_at VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (tenant_id, id), 
	UNIQUE (tenant_id, creator_id, request_key), 
	CHECK (sequence >= 0), 
	FOREIGN KEY(tenant_id) REFERENCES px_tenants (id), 
	FOREIGN KEY(creator_id) REFERENCES px_users (id)
)

;

CREATE TABLE IF NOT EXISTS px_tenant_chat_participants (
	tenant_id VARCHAR(64) NOT NULL, 
	room_id VARCHAR(64) NOT NULL, 
	user_id VARCHAR(64) NOT NULL, 
	joined_at VARCHAR(64) NOT NULL, 
	last_read_sequence INTEGER DEFAULT '0' NOT NULL, 
	PRIMARY KEY (tenant_id, room_id, user_id), 
	FOREIGN KEY(tenant_id, room_id) REFERENCES px_tenant_chat_rooms (tenant_id, id), 
	CHECK (last_read_sequence >= 0), 
	FOREIGN KEY(user_id) REFERENCES px_users (id)
)

;

CREATE TABLE IF NOT EXISTS px_tenant_chat_messages (
	id VARCHAR(64) NOT NULL, 
	tenant_id VARCHAR(64) NOT NULL, 
	room_id VARCHAR(64) NOT NULL, 
	author_id VARCHAR(64) NOT NULL, 
	sequence INTEGER NOT NULL, 
	body TEXT NOT NULL, 
	request_key VARCHAR(96) NOT NULL, 
	created_at VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id, room_id) REFERENCES px_tenant_chat_rooms (tenant_id, id), 
	UNIQUE (room_id, sequence), 
	UNIQUE (room_id, author_id, request_key), 
	UNIQUE (tenant_id, id), 
	CHECK (sequence > 0), 
	FOREIGN KEY(author_id) REFERENCES px_users (id)
)

;

CREATE TABLE IF NOT EXISTS px_tenant_channels (
	tenant_id VARCHAR(64) NOT NULL, 
	channel VARCHAR(16) NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	provider_ref VARCHAR(64), 
	PRIMARY KEY (tenant_id, channel), 
	CHECK (channel IN ('email','sms','whatsapp')), 
	FOREIGN KEY(tenant_id) REFERENCES px_tenants (id)
)

;

CREATE TABLE IF NOT EXISTS px_tenant_channel_outbox (
	id VARCHAR(64) NOT NULL, 
	tenant_id VARCHAR(64) NOT NULL, 
	message_id VARCHAR(64) NOT NULL, 
	channel VARCHAR(16) NOT NULL, 
	provider_ref VARCHAR(64) NOT NULL, 
	state VARCHAR(16) DEFAULT 'pending' NOT NULL, 
	attempts INTEGER DEFAULT '0' NOT NULL, 
	lease_token VARCHAR(64), 
	lease_until VARCHAR(64), 
	available_at VARCHAR(64) NOT NULL, 
	created_at VARCHAR(64) NOT NULL, 
	delivered_at VARCHAR(64), 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id, message_id) REFERENCES px_tenant_chat_messages (tenant_id, id), 
	UNIQUE (message_id, channel), 
	CHECK (state IN ('pending','claimed','delivered'))
)

;
CREATE INDEX IF NOT EXISTS px_chat_outbox_pending ON px_tenant_channel_outbox (state, available_at);
