-- Explicit-period local contracts. No payment provider is enabled by migration.
BEGIN;
CREATE TABLE IF NOT EXISTS px_tenant_subscriptions (
 tenant_id VARCHAR(64) PRIMARY KEY REFERENCES px_tenants(id), value JSON NOT NULL
);
CREATE TABLE IF NOT EXISTS px_tenant_billing_receipts (
 tenant_id VARCHAR(64) REFERENCES px_tenants(id), request_key VARCHAR(160), value JSON NOT NULL,
 PRIMARY KEY (tenant_id, request_key)
);
CREATE TABLE IF NOT EXISTS px_tenant_invoices (
 id VARCHAR(64) PRIMARY KEY, tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id), value JSON NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_px_tenant_invoices_tenant_id ON px_tenant_invoices(tenant_id);
CREATE TABLE IF NOT EXISTS px_tenant_quota_reservations (
 tenant_id VARCHAR(64) REFERENCES px_tenants(id), resource VARCHAR(16), resource_key VARCHAR(160),
 PRIMARY KEY (tenant_id, resource, resource_key)
);
CREATE TABLE IF NOT EXISTS px_tenant_settlement_references (
 reference VARCHAR(140) PRIMARY KEY, invoice_id VARCHAR(64) NOT NULL UNIQUE REFERENCES px_tenant_invoices(id)
);
COMMIT;
