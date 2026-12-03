ALTER TABLE px_tenant_support_tickets ADD COLUMN IF NOT EXISTS priority VARCHAR(16) NOT NULL DEFAULT 'normal'
    CHECK (priority IN ('low','normal','high','urgent'));
ALTER TABLE px_tenant_support_tickets ADD COLUMN IF NOT EXISTS due_at VARCHAR(64);
ALTER TABLE px_tenant_support_events ADD COLUMN IF NOT EXISTS from_priority VARCHAR(16);
ALTER TABLE px_tenant_support_events ADD COLUMN IF NOT EXISTS to_priority VARCHAR(16);
ALTER TABLE px_tenant_support_events ADD COLUMN IF NOT EXISTS from_due_at VARCHAR(64);
ALTER TABLE px_tenant_support_events ADD COLUMN IF NOT EXISTS to_due_at VARCHAR(64);
CREATE INDEX IF NOT EXISTS px_support_tenant_due ON px_tenant_support_tickets (tenant_id, due_at);
