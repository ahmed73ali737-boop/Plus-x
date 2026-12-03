-- Install first; run tools/tenant_ownership_apply.py with an approved complete
-- plan and the exact preflight fingerprint to activate enforcement atomically.
CREATE TABLE IF NOT EXISTS px_resource_ownerships (
    kind VARCHAR(16) NOT NULL CHECK (kind IN ('event','agency','organization')),
    resource_id VARCHAR(64) NOT NULL,
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    PRIMARY KEY (kind, resource_id)
);
CREATE TABLE IF NOT EXISTS px_resource_cutover (
    id VARCHAR(16) PRIMARY KEY CHECK (id = 'active'),
    snapshot_plan_sha256 VARCHAR(64) NOT NULL,
    plan_sha256 VARCHAR(64) NOT NULL,
    applied_at VARCHAR(64) NOT NULL
);
