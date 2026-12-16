CREATE TABLE IF NOT EXISTS px_settlement_events (
    tenant_id VARCHAR(64) NOT NULL,
    invoice_id VARCHAR(64) NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    request_key VARCHAR(140) NOT NULL,
    command_hash VARCHAR(64) NOT NULL,
    actor_id VARCHAR(64) NOT NULL,
    owner_revision INTEGER NOT NULL,
    action VARCHAR(16) NOT NULL CHECK (action IN ('submit','reverse','approve','decline','withdraw')),
    active_revision INTEGER,
    created_at VARCHAR(64) NOT NULL,
    receipt JSON NOT NULL,
    PRIMARY KEY (tenant_id, invoice_id, revision),
    UNIQUE (tenant_id, request_key),
    FOREIGN KEY (tenant_id, invoice_id) REFERENCES px_tenant_invoices(tenant_id, id)
);
