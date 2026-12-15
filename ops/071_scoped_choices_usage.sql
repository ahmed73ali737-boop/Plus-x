CREATE TABLE IF NOT EXISTS px_guest_link_choices (
    pair_key VARCHAR(64) NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    decision VARCHAR(12) NOT NULL CHECK (decision IN ('grant','withdraw')),
    created_at VARCHAR(64) NOT NULL,
    PRIMARY KEY(pair_key,revision)
);
CREATE TABLE IF NOT EXISTS px_tenant_download_totals (
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    source VARCHAR(24) NOT NULL,
    day_utc VARCHAR(10) NOT NULL,
    bytes_admitted BIGINT NOT NULL CHECK (bytes_admitted >= 0),
    requests BIGINT NOT NULL CHECK (requests > 0),
    PRIMARY KEY(tenant_id, source, day_utc)
);
