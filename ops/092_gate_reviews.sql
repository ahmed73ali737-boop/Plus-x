-- Review acknowledgements are independent of admission and never move a guest.
CREATE TABLE IF NOT EXISTS px_gate_reviews (
    id VARCHAR(64) PRIMARY KEY,
    event_id VARCHAR(64) NOT NULL REFERENCES px_sites(id),
    device_id VARCHAR(64) NOT NULL,
    scan_id VARCHAR(64) NOT NULL,
    checkpoint VARCHAR(40) NOT NULL,
    direction VARCHAR(8) NOT NULL,
    status VARCHAR(32) NOT NULL,
    suffix VARCHAR(4) NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    reviewed_at VARCHAR(64),
    reviewed_by VARCHAR(64),
    CONSTRAINT px_gate_review_scan UNIQUE (event_id, device_id, scan_id, checkpoint)
);
CREATE INDEX IF NOT EXISTS px_gate_review_pending ON px_gate_reviews(event_id, reviewed_at, id);
