-- Declared subscriber identity and revocable read-only delegation; no financial migration.
CREATE TABLE IF NOT EXISTS px_billing_parties (
 tenant_id VARCHAR(64) PRIMARY KEY REFERENCES px_tenants(id), value JSON NOT NULL
);
CREATE TABLE IF NOT EXISTS px_billing_view_grants (
 tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
 user_id VARCHAR(64) NOT NULL REFERENCES px_users(id), value JSON NOT NULL,
 PRIMARY KEY (tenant_id,user_id)
);
CREATE TABLE IF NOT EXISTS px_billing_party_receipts (
 tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
 request_key VARCHAR(140) NOT NULL, value JSON NOT NULL,
 PRIMARY KEY (tenant_id,request_key)
);
