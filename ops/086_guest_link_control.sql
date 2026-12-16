CREATE TABLE IF NOT EXISTS px_guest_link_terms (
    pair_key VARCHAR(64) NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    valid_days INTEGER NOT NULL CHECK (valid_days IN (1,7,30,90)),
    expires_at VARCHAR(64) NOT NULL,
    PRIMARY KEY(pair_key,revision),
    FOREIGN KEY(pair_key,revision) REFERENCES px_guest_link_choices(pair_key,revision)
);
CREATE TABLE IF NOT EXISTS px_guest_withdrawal_receipts (
    request_hash VARCHAR(64) PRIMARY KEY,
    processed_at VARCHAR(64) NOT NULL
);
