CREATE TABLE IF NOT EXISTS px_tenant_support_policies (
    tenant_id VARCHAR(64) PRIMARY KEY REFERENCES px_tenants(id),
    revision INTEGER NOT NULL CHECK (revision > 0),
    config TEXT NOT NULL,
    updated_at VARCHAR(64) NOT NULL
);
CREATE TABLE IF NOT EXISTS px_tenant_support_policy_operations (
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    actor_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    request_key VARCHAR(96) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    result TEXT NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (tenant_id,actor_id,request_key)
);
