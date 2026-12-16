CREATE TABLE IF NOT EXISTS px_download_receipts (
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    id VARCHAR(64) NOT NULL,
    source VARCHAR(24) NOT NULL CHECK (source IN ('chat','audit_export')),
    day_utc VARCHAR(10) NOT NULL,
    size_bytes BIGINT NOT NULL CHECK (size_bytes >= 0),
    proof VARCHAR(64) NOT NULL,
    expires_at VARCHAR(64) NOT NULL,
    acknowledged_at VARCHAR(64),
    PRIMARY KEY (tenant_id, id)
);
CREATE INDEX IF NOT EXISTS ix_px_download_receipt_day ON px_download_receipts(tenant_id, day_utc, source);
