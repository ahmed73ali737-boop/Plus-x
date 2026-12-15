-- Isolated synthetic receipts. Never consulted by subscription or settlement logic.
CREATE TABLE IF NOT EXISTS px_tenant_payment_trials (
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    revision INTEGER NOT NULL CHECK (revision > 0),
    actor_id VARCHAR(64) NOT NULL,
    request_key VARCHAR(140) NOT NULL,
    snapshot JSON NOT NULL,
    PRIMARY KEY (tenant_id, revision),
    UNIQUE (tenant_id, request_key)
);
