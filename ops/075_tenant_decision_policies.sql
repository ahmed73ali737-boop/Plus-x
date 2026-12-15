-- Owner decision history. Existing tenants start without a policy.
CREATE TABLE IF NOT EXISTS px_tenant_decision_policies (
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    area VARCHAR(24) NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    request_key VARCHAR(140) NOT NULL,
    actor_id VARCHAR(64) NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    snapshot TEXT NOT NULL,
    PRIMARY KEY (tenant_id, area, revision),
    UNIQUE (tenant_id, request_key)
);
