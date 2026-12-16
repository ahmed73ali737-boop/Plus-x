CREATE TABLE IF NOT EXISTS px_trial_bank_register (
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    revision INTEGER NOT NULL CHECK (revision > 0),
    request_key VARCHAR(140) NOT NULL,
    actor_id VARCHAR(64) NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    reversed_revision INTEGER,
    snapshot JSON NOT NULL,
    PRIMARY KEY (tenant_id, revision),
    UNIQUE (tenant_id, request_key),
    UNIQUE (tenant_id, reversed_revision),
    CHECK (reversed_revision IS NULL OR (reversed_revision > 0 AND reversed_revision < revision)),
    FOREIGN KEY (tenant_id, reversed_revision) REFERENCES px_trial_bank_register(tenant_id, revision)
);
CREATE TABLE IF NOT EXISTS px_trial_bank_claims (
    tenant_id VARCHAR(64) NOT NULL,
    digest VARCHAR(64) NOT NULL,
    revision INTEGER NOT NULL,
    PRIMARY KEY (tenant_id, digest),
    FOREIGN KEY (tenant_id, revision) REFERENCES px_trial_bank_register(tenant_id, revision)
);
CREATE INDEX IF NOT EXISTS ix_px_trial_bank_claims_revision ON px_trial_bank_claims(tenant_id, revision);
