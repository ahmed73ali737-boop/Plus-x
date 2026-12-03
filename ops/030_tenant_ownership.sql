-- Legacy px_tenants.owner_user_id/request_key remain the immutable creation receipt.
-- Authorization moves to current ownership; all writes lock this row first.
CREATE TABLE IF NOT EXISTS px_tenant_ownerships (
    tenant_id VARCHAR(64) PRIMARY KEY REFERENCES px_tenants(id),
    user_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    revision INTEGER NOT NULL CHECK (revision > 0)
);
INSERT INTO px_tenant_ownerships (tenant_id,user_id,revision)
SELECT id,owner_user_id,1 FROM px_tenants WHERE true
ON CONFLICT (tenant_id) DO NOTHING;
CREATE TABLE IF NOT EXISTS px_tenant_ownership_transfers (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    from_user_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    to_user_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    target_joined_at VARCHAR(64) NOT NULL,
    owner_revision INTEGER NOT NULL CHECK (owner_revision > 0),
    request_key VARCHAR(80) NOT NULL,
    expires_at VARCHAR(64) NOT NULL, created_at VARCHAR(64) NOT NULL,
    accepted_at VARCHAR(64), cancelled_at VARCHAR(64),
    CONSTRAINT px_tenant_transfer_request UNIQUE (tenant_id,from_user_id,request_key),
    CHECK (from_user_id <> to_user_id)
);
CREATE INDEX IF NOT EXISTS px_tenant_transfers_tenant ON px_tenant_ownership_transfers(tenant_id);
