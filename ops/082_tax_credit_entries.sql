CREATE TABLE IF NOT EXISTS px_tenant_tax_credit_entries (
    tenant_id VARCHAR(64) NOT NULL,
    draft_revision INTEGER NOT NULL,
    sequence INTEGER NOT NULL CHECK (sequence > 0),
    request_key VARCHAR(140) NOT NULL,
    actor_id VARCHAR(64) NOT NULL,
    snapshot TEXT NOT NULL,
    PRIMARY KEY (tenant_id, draft_revision, sequence),
    UNIQUE (tenant_id, request_key),
    FOREIGN KEY (tenant_id, draft_revision) REFERENCES px_tenant_tax_drafts(tenant_id, revision)
);
