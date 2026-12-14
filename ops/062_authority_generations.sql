-- No historical approval is manufactured. Missing generations start at zero;
-- grant mutations atomically advance the counter without resetting it.
CREATE TABLE IF NOT EXISTS px_authority_epochs (
    kind VARCHAR(24) NOT NULL, subject_id VARCHAR(64) NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0), PRIMARY KEY (kind, subject_id)
);
