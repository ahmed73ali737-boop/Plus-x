-- One independent, non-posting scenario per saved preview. No customer balance.
CREATE TABLE IF NOT EXISTS px_tenant_proration_trials (
    tenant_id VARCHAR(64) NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    preview_receipt VARCHAR(160) NOT NULL,
    action VARCHAR(12) NOT NULL CHECK (action IN ('simulate','reverse')),
    actor_id VARCHAR(64) NOT NULL,
    request_key VARCHAR(140) NOT NULL,
    snapshot JSON NOT NULL,
    PRIMARY KEY (tenant_id, revision),
    UNIQUE (tenant_id, request_key),
    UNIQUE (tenant_id, preview_receipt, action),
    FOREIGN KEY (tenant_id, preview_receipt) REFERENCES px_tenant_billing_receipts(tenant_id, request_key)
);
