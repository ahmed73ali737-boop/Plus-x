CREATE TABLE IF NOT EXISTS px_tenant_support_automation (
 tenant_id VARCHAR(64) NOT NULL PRIMARY KEY REFERENCES px_tenants(id),
 revision INTEGER NOT NULL CHECK (revision > 0),
 enabled INTEGER NOT NULL CHECK (enabled IN (0,1)),
 config TEXT NOT NULL, updated_at VARCHAR(64) NOT NULL,
 last_checked_at VARCHAR(64), last_processed INTEGER,
 last_attempt_at VARCHAR(64), last_error INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS px_support_automation_queue ON px_tenant_support_automation (enabled,last_attempt_at,tenant_id);
CREATE TABLE IF NOT EXISTS px_tenant_support_escalations (
 tenant_id VARCHAR(64) NOT NULL, ticket_id VARCHAR(64) NOT NULL, due_at VARCHAR(64) NOT NULL,
 config_revision INTEGER NOT NULL, created_at VARCHAR(64) NOT NULL,
 PRIMARY KEY (tenant_id,ticket_id,due_at),
 FOREIGN KEY (tenant_id,ticket_id) REFERENCES px_tenant_support_tickets(tenant_id,id)
);
