CREATE TABLE IF NOT EXISTS px_faq_catalogs (
 scope_key VARCHAR(80) PRIMARY KEY,tenant_id VARCHAR(64) REFERENCES px_tenants(id),
 revision INTEGER NOT NULL,draft JSON NOT NULL,published JSON NOT NULL,published_revision INTEGER NOT NULL,
 published_at VARCHAR(64),CHECK(revision >= 0 AND published_revision >= 0 AND published_revision <= revision)
);
CREATE TABLE IF NOT EXISTS px_faq_receipts (
 scope_key VARCHAR(80) NOT NULL REFERENCES px_faq_catalogs(scope_key),request_key VARCHAR(96) NOT NULL,
 fingerprint VARCHAR(64) NOT NULL,revision INTEGER NOT NULL,PRIMARY KEY(scope_key,request_key)
);
