-- Explicit opt-in settings and immutable source events; no provider activation.
CREATE TABLE IF NOT EXISTS px_subscription_reminder_settings (
 tenant_id VARCHAR(64) PRIMARY KEY REFERENCES px_tenants(id),
 revision INTEGER NOT NULL CHECK (revision > 0), enabled BOOLEAN NOT NULL,
 value JSON NOT NULL
);
CREATE TABLE IF NOT EXISTS px_subscription_reminder_settings_receipts (
 tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id), request_key VARCHAR(140) NOT NULL,
 value JSON NOT NULL, PRIMARY KEY (tenant_id, request_key)
);
CREATE TABLE IF NOT EXISTS px_subscription_reminder_events (
 tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id), event_key VARCHAR(100) NOT NULL,
 created_at VARCHAR(64) NOT NULL, value JSON NOT NULL, PRIMARY KEY (tenant_id, event_key)
);
CREATE TABLE IF NOT EXISTS px_subscription_reminder_attempts (
 id VARCHAR(64) PRIMARY KEY, tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
 created_at VARCHAR(64) NOT NULL, value JSON NOT NULL
);
CREATE INDEX IF NOT EXISTS px_subscription_reminder_attempt_history ON px_subscription_reminder_attempts(tenant_id, id);
