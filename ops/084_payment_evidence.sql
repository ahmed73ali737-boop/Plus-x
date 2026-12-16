CREATE UNIQUE INDEX IF NOT EXISTS px_invoice_scope ON px_tenant_invoices(tenant_id, id);
CREATE TABLE IF NOT EXISTS px_payment_evidence (
    tenant_id VARCHAR(64) NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    invoice_id VARCHAR(64) NOT NULL,
    request_key VARCHAR(140) NOT NULL,
    kind VARCHAR(12) NOT NULL CHECK (kind IN ('payment','refund')),
    amount_minor BIGINT NOT NULL CHECK (amount_minor BETWEEN 1 AND 9007199254740991),
    state VARCHAR(16) NOT NULL CHECK (state IN ('pending','approved','declined','withdrawn','void')),
    submission JSON NOT NULL,
    decision JSON,
    PRIMARY KEY (tenant_id, revision),
    UNIQUE (tenant_id, request_key),
    FOREIGN KEY (tenant_id, invoice_id) REFERENCES px_tenant_invoices(tenant_id, id)
);
CREATE INDEX IF NOT EXISTS px_payment_by_invoice ON px_payment_evidence(tenant_id,invoice_id,state);
CREATE UNIQUE INDEX IF NOT EXISTS px_payment_pending ON px_payment_evidence(tenant_id,invoice_id) WHERE state='pending';
CREATE TABLE IF NOT EXISTS px_manual_references (
    reference VARCHAR(140) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL,
    invoice_id VARCHAR(64) NOT NULL,
    FOREIGN KEY (tenant_id, invoice_id) REFERENCES px_tenant_invoices(tenant_id, id)
);
