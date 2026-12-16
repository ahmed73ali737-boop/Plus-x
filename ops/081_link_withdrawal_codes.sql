CREATE TABLE IF NOT EXISTS px_link_withdrawal_codes (
    pair_key VARCHAR(64) NOT NULL,
    revision INTEGER NOT NULL,
    code_hash VARCHAR(64) NOT NULL UNIQUE,
    issued_at VARCHAR(64) NOT NULL,
    PRIMARY KEY (pair_key, revision),
    FOREIGN KEY (pair_key, revision) REFERENCES px_guest_link_choices(pair_key, revision)
);
