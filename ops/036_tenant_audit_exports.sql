-- Private asynchronous snapshots. No retention policy for original audit evidence.
CREATE TABLE IF NOT EXISTS px_tenant_audit_exports (
 id VARCHAR(64) PRIMARY KEY,
 tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
 requester_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
 request_key VARCHAR(100) NOT NULL,
 filters JSON NOT NULL,
 ttl_seconds INTEGER NOT NULL,
 state VARCHAR(16) NOT NULL CHECK (state IN ('queued','running','complete','failed','cancelled','expired')),
 created_at VARCHAR(64) NOT NULL,
 expires_at VARCHAR(64) NOT NULL,
 attempt INTEGER NOT NULL,
 lease_token VARCHAR(64), lease_until VARCHAR(64), artifact VARCHAR(160),
 count BIGINT, size_bytes BIGINT, sha256 VARCHAR(64), error VARCHAR(80),
 CONSTRAINT px_audit_export_request UNIQUE(tenant_id,requester_id,request_key)
);
CREATE INDEX IF NOT EXISTS px_audit_export_claim ON px_tenant_audit_exports(state,lease_until,created_at);
CREATE INDEX IF NOT EXISTS px_audit_export_tenant ON px_tenant_audit_exports(tenant_id,created_at);
CREATE TABLE IF NOT EXISTS px_tenant_audit_export_quota(id INTEGER PRIMARY KEY);
