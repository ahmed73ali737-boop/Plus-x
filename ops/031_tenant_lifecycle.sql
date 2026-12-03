-- Lifecycle revision is independent of handover/ownership receipts.
ALTER TABLE px_tenant_ownerships ADD COLUMN IF NOT EXISTS state VARCHAR(16) NOT NULL DEFAULT 'active' CHECK (state IN ('active','suspended'));
ALTER TABLE px_tenant_ownerships ADD COLUMN IF NOT EXISTS state_revision INTEGER NOT NULL DEFAULT 1 CHECK (state_revision > 0);
