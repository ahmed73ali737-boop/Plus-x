CREATE TABLE IF NOT EXISTS px_tenants (
    id VARCHAR(64) PRIMARY KEY, owner_user_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    request_key VARCHAR(80) NOT NULL, name VARCHAR(160) NOT NULL, created_at VARCHAR(64) NOT NULL,
    CONSTRAINT px_tenants_creation_key UNIQUE(owner_user_id, request_key)
);
CREATE TABLE IF NOT EXISTS px_tenant_memberships (
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id), user_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    joined_at VARCHAR(64) NOT NULL, PRIMARY KEY (tenant_id, user_id)
);
CREATE INDEX IF NOT EXISTS px_tenant_memberships_user ON px_tenant_memberships(user_id,tenant_id);
CREATE TABLE IF NOT EXISTS px_tenant_invitations (
    id VARCHAR(64) PRIMARY KEY, tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    token_digest VARCHAR(64) NOT NULL UNIQUE, expires_at VARCHAR(64) NOT NULL,
    accepted_by VARCHAR(64) REFERENCES px_users(id), revoked_at VARCHAR(64)
);
CREATE INDEX IF NOT EXISTS px_tenant_invitations_tenant ON px_tenant_invitations(tenant_id);
