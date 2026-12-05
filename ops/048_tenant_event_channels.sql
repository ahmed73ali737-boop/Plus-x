CREATE TABLE IF NOT EXISTS px_event_channel_consents (
	tenant_id VARCHAR(64) NOT NULL,
	user_id VARCHAR(64) NOT NULL,
	channel VARCHAR(16) NOT NULL,
	enabled BOOLEAN NOT NULL,
	generation VARCHAR(64) NOT NULL,
	member_stamp VARCHAR(64) NOT NULL,
	updated_at VARCHAR(64) NOT NULL,
	PRIMARY KEY (tenant_id, user_id, channel),
	CHECK (channel IN ('email','sms','whatsapp')),
	FOREIGN KEY(tenant_id) REFERENCES px_tenants (id),
	FOREIGN KEY(user_id) REFERENCES px_users (id)
);

CREATE TABLE IF NOT EXISTS px_event_channel_policies (
	tenant_id VARCHAR(64) NOT NULL,
	category VARCHAR(16) NOT NULL,
	channel VARCHAR(16) NOT NULL,
	enabled BOOLEAN NOT NULL,
	revision INTEGER NOT NULL,
	generation VARCHAR(64) NOT NULL,
	provider_ref VARCHAR(64),
	template_ref VARCHAR(64),
	PRIMARY KEY (tenant_id, category, channel),
	CHECK (category IN ('support','billing')),
	CHECK (channel IN ('email','sms','whatsapp')),
	CHECK (revision > 0),
	FOREIGN KEY(tenant_id) REFERENCES px_tenants (id)
);

CREATE TABLE IF NOT EXISTS px_event_channel_intents (
	id VARCHAR(64) NOT NULL,
	tenant_id VARCHAR(64) NOT NULL,
	notification_id VARCHAR(64) NOT NULL,
	user_id VARCHAR(64) NOT NULL,
	member_stamp VARCHAR(64) NOT NULL,
	category VARCHAR(16) NOT NULL,
	kind VARCHAR(32) NOT NULL,
	target_id VARCHAR(64) NOT NULL,
	channel VARCHAR(16) NOT NULL,
	provider_ref VARCHAR(64) NOT NULL,
	template_ref VARCHAR(64) NOT NULL,
	policy_generation VARCHAR(64) NOT NULL,
	consent_generation VARCHAR(64) NOT NULL,
	preference_revision INTEGER NOT NULL,
	state VARCHAR(24) NOT NULL,
	attempts INTEGER NOT NULL,
	available_at VARCHAR(64) NOT NULL,
	created_at VARCHAR(64) NOT NULL,
	lease_token VARCHAR(64),
	lease_until VARCHAR(64),
	PRIMARY KEY (id),
	UNIQUE (notification_id, channel),
	CHECK (attempts >= 0 AND attempts <= 5),
	FOREIGN KEY(tenant_id) REFERENCES px_tenants (id),
	FOREIGN KEY(notification_id) REFERENCES px_tenant_notifications (id),
	FOREIGN KEY(user_id) REFERENCES px_users (id)
);

CREATE TABLE IF NOT EXISTS px_event_channel_attempts (
	id VARCHAR(64) NOT NULL,
	intent_id VARCHAR(64) NOT NULL,
	number INTEGER NOT NULL,
	started_at VARCHAR(64) NOT NULL,
	finished_at VARCHAR(64),
	outcome VARCHAR(24) NOT NULL,
	receipt_ref VARCHAR(160),
	PRIMARY KEY (id),
	UNIQUE (intent_id, number),
	FOREIGN KEY(intent_id) REFERENCES px_event_channel_intents (id)
);

CREATE TABLE IF NOT EXISTS px_event_channel_receipts (
	id VARCHAR(64) NOT NULL,
	intent_id VARCHAR(64) NOT NULL,
	number INTEGER NOT NULL,
	checked_at VARCHAR(64) NOT NULL,
	outcome VARCHAR(24) NOT NULL,
	receipt_ref VARCHAR(160) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (intent_id, number),
	CHECK (number > 0 AND number <= 20),
	FOREIGN KEY(intent_id) REFERENCES px_event_channel_intents (id)
);

CREATE INDEX IF NOT EXISTS px_event_channel_queue ON px_event_channel_intents (tenant_id, state, available_at);
