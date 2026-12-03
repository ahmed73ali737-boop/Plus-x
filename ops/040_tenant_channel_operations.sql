-- Durable per-recipient notification operations; additive, no transport activation.
BEGIN;

CREATE TABLE IF NOT EXISTS px_channel_consents (
	tenant_id VARCHAR(64) NOT NULL, 
	user_id VARCHAR(64) NOT NULL, 
	channel VARCHAR(16) NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	generation VARCHAR(64) NOT NULL, 
	member_stamp VARCHAR(64) NOT NULL, 
	updated_at VARCHAR(64) NOT NULL, 
	PRIMARY KEY (tenant_id, user_id, channel), 
	FOREIGN KEY(tenant_id) REFERENCES px_tenants (id), 
	FOREIGN KEY(user_id) REFERENCES px_users (id)
)

;

CREATE TABLE IF NOT EXISTS px_channel_intents (
	id VARCHAR(64) NOT NULL, 
	outbox_id VARCHAR(64) NOT NULL, 
	tenant_id VARCHAR(64) NOT NULL, 
	user_id VARCHAR(64) NOT NULL, 
	room_id VARCHAR(64) NOT NULL, 
	message_id VARCHAR(64) NOT NULL, 
	channel VARCHAR(16) NOT NULL, 
	provider_ref VARCHAR(64) NOT NULL, 
	member_stamp VARCHAR(64) NOT NULL, 
	consent_generation VARCHAR(64) NOT NULL, 
	state VARCHAR(24) NOT NULL, 
	attempts INTEGER NOT NULL, 
	available_at VARCHAR(64) NOT NULL, 
	lease_token VARCHAR(64), 
	lease_until VARCHAR(64), 
	created_at VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (outbox_id, user_id), 
	FOREIGN KEY(outbox_id) REFERENCES px_tenant_channel_outbox (id), 
	FOREIGN KEY(tenant_id) REFERENCES px_tenants (id), 
	FOREIGN KEY(user_id) REFERENCES px_users (id)
)

;
CREATE INDEX IF NOT EXISTS px_channel_intents_queue ON px_channel_intents (tenant_id, state, available_at);

CREATE TABLE IF NOT EXISTS px_channel_attempts (
	id VARCHAR(64) NOT NULL, 
	intent_id VARCHAR(64) NOT NULL, 
	number INTEGER NOT NULL, 
	started_at VARCHAR(64) NOT NULL, 
	finished_at VARCHAR(64), 
	outcome VARCHAR(24) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (intent_id, number), 
	FOREIGN KEY(intent_id) REFERENCES px_channel_intents (id)
)

;
COMMIT;
