CREATE TABLE IF NOT EXISTS px_tenant_closures (
 tenant_id VARCHAR(64) PRIMARY KEY REFERENCES px_tenants(id),
 revision INTEGER NOT NULL CHECK(revision>0),
 closed_at VARCHAR(64), retain_until VARCHAR(64),
 retention_days INTEGER CHECK(retention_days BETWEEN 1 AND 36500),
 legal_hold INTEGER NOT NULL DEFAULT 0 CHECK(legal_hold IN (0,1))
);
