CREATE TABLE IF NOT EXISTS px_tenant_service_settings (
 tenant_id VARCHAR(64) PRIMARY KEY REFERENCES px_tenants(id),
 revision INTEGER NOT NULL CHECK(revision>0),
 payment_mode VARCHAR(24) NOT NULL CHECK(payment_mode IN ('manual','external_draft')),
 provider_id VARCHAR(64), credential_ref VARCHAR(64),
 desired_currency VARCHAR(3) NOT NULL,
 default_retention_days INTEGER NOT NULL CHECK(default_retention_days BETWEEN 1 AND 36500)
);
CREATE TABLE IF NOT EXISTS px_tenant_service_settings_receipts (
 tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
 request_key VARCHAR(140) NOT NULL, fingerprint VARCHAR(64) NOT NULL,
 revision INTEGER NOT NULL,
 PRIMARY KEY(tenant_id,request_key)
);
