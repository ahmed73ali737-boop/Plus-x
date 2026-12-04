-- Explicit owner-consented intentions only. No worker or provider activation.
CREATE TABLE IF NOT EXISTS px_tenant_renewals (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    request_key VARCHAR(140) NOT NULL,
    status VARCHAR(16) NOT NULL,
    value JSON NOT NULL,
    CONSTRAINT px_tenant_renewal_request UNIQUE (tenant_id, request_key)
);
CREATE INDEX IF NOT EXISTS px_tenant_renewals_tenant ON px_tenant_renewals(tenant_id);
