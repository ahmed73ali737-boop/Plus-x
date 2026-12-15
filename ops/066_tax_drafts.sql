-- Isolated non-posting simulations. Existing tenants start without a policy.
CREATE TABLE IF NOT EXISTS px_tenant_tax_drafts (
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    revision INTEGER NOT NULL CHECK (revision > 0),
    request_key VARCHAR(140) NOT NULL,
    actor_id VARCHAR(64) NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    snapshot TEXT NOT NULL,
    PRIMARY KEY (tenant_id, revision),
    UNIQUE (tenant_id, request_key)
);
