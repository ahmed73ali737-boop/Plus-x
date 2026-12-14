-- No historical consent is invented. Explicit acceptance commits with its submission.
CREATE TABLE IF NOT EXISTS px_legal_consent_receipts (
    id VARCHAR(64) PRIMARY KEY,
    submission_id VARCHAR(64) NOT NULL REFERENCES px_submissions(id),
    source_site_id VARCHAR(64) NOT NULL REFERENCES px_sites(id),
    policy_site_id VARCHAR(64) NOT NULL REFERENCES px_sites(id),
    tenant_id VARCHAR(64), content_version INTEGER NOT NULL, policy_version INTEGER NOT NULL,
    policy_hash VARCHAR(64) NOT NULL, policy_snapshot JSON NOT NULL,
    kind VARCHAR(16) NOT NULL, source VARCHAR(16) NOT NULL,
    visitor_id VARCHAR(64) NOT NULL, session_id VARCHAR(64) NOT NULL,
    language VARCHAR(8) NOT NULL, received_at VARCHAR(64) NOT NULL,
    UNIQUE (submission_id, policy_site_id), CHECK (content_version > 0 AND policy_version > 0),
    CHECK (kind IN ('survey','poll','feedback','profile','follow')),
    CHECK (source IN ('web','qr','kiosk')), CHECK (language IN ('ar','en'))
);
CREATE INDEX IF NOT EXISTS px_legal_consent_site_receipt ON px_legal_consent_receipts(policy_site_id, received_at, id);
