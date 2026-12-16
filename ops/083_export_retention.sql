CREATE TABLE IF NOT EXISTS px_export_retention (
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    job_id VARCHAR(64) PRIMARY KEY REFERENCES px_tenant_audit_exports(id),
    policy_revision INTEGER NOT NULL CHECK (policy_revision > 0),
    preserve_until VARCHAR(64) NOT NULL
);
CREATE INDEX IF NOT EXISTS px_export_retention_scope ON px_export_retention(tenant_id, preserve_until);
