CREATE TABLE IF NOT EXISTS px_notification_counters (
	tenant_id VARCHAR(64) NOT NULL, 
	user_id VARCHAR(64) NOT NULL, 
	member_stamp VARCHAR(64) NOT NULL, 
	sequence INTEGER NOT NULL, 
	PRIMARY KEY (tenant_id, user_id), 
	CHECK (sequence >= 0), 
	FOREIGN KEY(tenant_id) REFERENCES px_tenants (id), 
	FOREIGN KEY(user_id) REFERENCES px_users (id)
);

CREATE TABLE IF NOT EXISTS px_notification_preferences (
	tenant_id VARCHAR(64) NOT NULL, 
	user_id VARCHAR(64) NOT NULL, 
	category VARCHAR(16) NOT NULL, 
	member_stamp VARCHAR(64) NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	revision INTEGER NOT NULL, 
	PRIMARY KEY (tenant_id, user_id, category), 
	CHECK (category IN ('support','billing')), 
	CHECK (revision > 0), 
	FOREIGN KEY(tenant_id) REFERENCES px_tenants (id), 
	FOREIGN KEY(user_id) REFERENCES px_users (id)
);

CREATE TABLE IF NOT EXISTS px_tenant_notifications (
	id VARCHAR(64) NOT NULL, 
	tenant_id VARCHAR(64) NOT NULL, 
	user_id VARCHAR(64) NOT NULL, 
	member_stamp VARCHAR(64) NOT NULL, 
	sequence INTEGER NOT NULL, 
	event_key VARCHAR(160) NOT NULL, 
	category VARCHAR(16) NOT NULL, 
	kind VARCHAR(32) NOT NULL, 
	target_id VARCHAR(64) NOT NULL, 
	authority VARCHAR(16) NOT NULL, 
	owner_revision INTEGER, 
	created_at VARCHAR(64) NOT NULL, 
	read_at VARCHAR(64), 
	revoked BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (tenant_id, user_id, member_stamp, event_key), 
	UNIQUE (tenant_id, user_id, member_stamp, sequence), 
	CHECK (category IN ('support','billing')), 
	CHECK (authority IN ('owner','requester','assignee')), 
	CHECK (sequence > 0), 
	FOREIGN KEY(tenant_id) REFERENCES px_tenants (id), 
	FOREIGN KEY(user_id) REFERENCES px_users (id)
);

CREATE INDEX IF NOT EXISTS px_notification_inbox ON px_tenant_notifications (tenant_id, user_id, member_stamp, sequence);
