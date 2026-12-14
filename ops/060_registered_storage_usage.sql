-- Opt-in registered-v2 storage. No legacy asset attribution or usage backfill.
-- The original usage ledger and historical plan definitions remain unchanged.
CREATE TABLE IF NOT EXISTS px_registered_public_media (
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    sha256 VARCHAR(64) NOT NULL,
    asset_name VARCHAR(72) NOT NULL,
    size_bytes BIGINT NOT NULL,
    media_type VARCHAR(8) NOT NULL,
    created_by VARCHAR(64) NOT NULL REFERENCES px_users(id),
    created_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (tenant_id, sha256),
    CONSTRAINT px_registered_media_size CHECK (size_bytes > 0 AND size_bytes <= 4194304),
    CONSTRAINT px_registered_media_type CHECK (media_type IN ('image','video'))
);
CREATE TABLE IF NOT EXISTS px_registered_media_sites (
    tenant_id VARCHAR(64) NOT NULL,
    sha256 VARCHAR(64) NOT NULL,
    site_id VARCHAR(64) NOT NULL REFERENCES px_sites(id),
    created_by VARCHAR(64) NOT NULL REFERENCES px_users(id),
    created_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (tenant_id, sha256, site_id),
    CONSTRAINT px_media_site_registration FOREIGN KEY (tenant_id, sha256) REFERENCES px_registered_public_media(tenant_id, sha256)
);
CREATE INDEX IF NOT EXISTS px_registered_media_site ON px_registered_media_sites(site_id, tenant_id);
CREATE TABLE IF NOT EXISTS px_registered_media_receipts (
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    site_id VARCHAR(64) NOT NULL REFERENCES px_sites(id),
    user_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    membership_stamp VARCHAR(64) NOT NULL,
    request_key VARCHAR(96) NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    result JSON NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (tenant_id, site_id, user_id, membership_stamp, request_key)
);
CREATE TABLE IF NOT EXISTS px_tenant_export_byte_usage (
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    metric VARCHAR(32) NOT NULL,
    operation_key VARCHAR(64) NOT NULL,
    period_key VARCHAR(64) NOT NULL,
    amount BIGINT NOT NULL,
    state VARCHAR(16) NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    updated_at VARCHAR(64) NOT NULL,
    snapshot JSON NOT NULL,
    PRIMARY KEY (tenant_id, metric, operation_key, period_key),
    CONSTRAINT px_export_byte_metric CHECK (metric = 'export_bytes'),
    CONSTRAINT px_export_byte_state CHECK (state IN ('reserved','consumed','released')),
    CONSTRAINT px_export_byte_amount CHECK (amount > 0 AND amount <= 9007199254740991)
);
CREATE INDEX IF NOT EXISTS px_export_byte_period ON px_tenant_export_byte_usage(tenant_id, period_key, state);
CREATE TABLE IF NOT EXISTS px_registered_storage_reservations (
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    export_id VARCHAR(64) NOT NULL REFERENCES px_tenant_audit_exports(id),
    size_bytes BIGINT NOT NULL,
    state VARCHAR(16) NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    updated_at VARCHAR(64) NOT NULL,
    receipt JSON NOT NULL,
    PRIMARY KEY (tenant_id, export_id),
    CONSTRAINT px_storage_reservation_bytes CHECK (size_bytes > 0 AND size_bytes <= 9007199254740991),
    CONSTRAINT px_storage_reservation_state CHECK (state IN ('reserved','published','released'))
);
CREATE INDEX IF NOT EXISTS px_registered_storage_pending ON px_registered_storage_reservations(tenant_id, state);
