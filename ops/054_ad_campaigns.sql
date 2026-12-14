-- Local site display campaigns only. Bindings survive archive and snapshots are append-only.
CREATE TABLE IF NOT EXISTS px_ad_campaigns (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    site_id VARCHAR(64) NOT NULL REFERENCES px_sites(id),
    record_code VARCHAR(64) NOT NULL,
    name VARCHAR(160) NOT NULL,
    state VARCHAR(20) NOT NULL,
    revision INTEGER NOT NULL,
    draft JSON NOT NULL,
    contributors JSON NOT NULL,
    created_by VARCHAR(64) NOT NULL REFERENCES px_users(id),
    created_at VARCHAR(64) NOT NULL,
    updated_at VARCHAR(64) NOT NULL,
    submitted_revision INTEGER,
    approved_revision INTEGER,
    reason_code VARCHAR(32) NOT NULL,
    CONSTRAINT px_ad_campaign_binding UNIQUE (site_id, record_code),
    CONSTRAINT px_ad_campaign_scope UNIQUE (tenant_id, site_id, id),
    CONSTRAINT px_ad_campaign_state CHECK (state IN ('draft','submitted','rejected','approved','scheduled','paused','revoked','ended','archived')),
    CONSTRAINT px_ad_campaign_revision CHECK (revision > 0),
    CONSTRAINT px_ad_campaign_submit_revision CHECK (submitted_revision IS NULL OR submitted_revision <= revision),
    CONSTRAINT px_ad_campaign_approve_revision CHECK (approved_revision IS NULL OR approved_revision <= revision)
);
CREATE INDEX IF NOT EXISTS px_ad_campaign_queue ON px_ad_campaigns(tenant_id, site_id, state, id);

CREATE TABLE IF NOT EXISTS px_ad_campaign_snapshots (
    campaign_id VARCHAR(64) NOT NULL REFERENCES px_ad_campaigns(id),
    revision INTEGER NOT NULL,
    payload JSON NOT NULL,
    snapshot_hash VARCHAR(64) NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (campaign_id, revision),
    CONSTRAINT px_ad_snapshot_revision CHECK (revision > 0)
);
CREATE TABLE IF NOT EXISTS px_ad_campaign_approvals (
    campaign_id VARCHAR(64) NOT NULL,
    revision INTEGER NOT NULL,
    approved_by VARCHAR(64) NOT NULL REFERENCES px_users(id),
    authority JSON NOT NULL,
    snapshot_hash VARCHAR(64) NOT NULL,
    approved_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (campaign_id, revision),
    CONSTRAINT px_ad_approval_snapshot FOREIGN KEY (campaign_id, revision) REFERENCES px_ad_campaign_snapshots(campaign_id, revision)
);
CREATE TABLE IF NOT EXISTS px_ad_campaign_receipts (
    tenant_id VARCHAR(64) NOT NULL,
    site_id VARCHAR(64) NOT NULL,
    user_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    membership_stamp VARCHAR(64) NOT NULL,
    request_key VARCHAR(96) NOT NULL,
    campaign_id VARCHAR(64) NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    action VARCHAR(20) NOT NULL,
    result JSON NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (tenant_id, site_id, user_id, membership_stamp, request_key),
    CONSTRAINT px_ad_receipt_scope FOREIGN KEY (tenant_id, site_id, campaign_id) REFERENCES px_ad_campaigns(tenant_id, site_id, id)
);
CREATE TABLE IF NOT EXISTS px_ad_campaign_events (
    campaign_id VARCHAR(64) NOT NULL REFERENCES px_ad_campaigns(id),
    revision INTEGER NOT NULL,
    actor_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    action VARCHAR(20) NOT NULL,
    from_state VARCHAR(20),
    to_state VARCHAR(20) NOT NULL,
    reason_code VARCHAR(32) NOT NULL,
    snapshot_revision INTEGER,
    snapshot_hash VARCHAR(64),
    created_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (campaign_id, revision),
    CONSTRAINT px_ad_event_revision CHECK (revision > 0)
);
