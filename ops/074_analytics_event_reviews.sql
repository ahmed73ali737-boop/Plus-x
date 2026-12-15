-- Keep evaluation data and the original retention clock intact.
ALTER TABLE px_analytics_events
    ADD COLUMN IF NOT EXISTS review_revision INTEGER NOT NULL DEFAULT 0 CHECK (review_revision >= 0),
    ADD COLUMN IF NOT EXISTS review_state VARCHAR(16) NOT NULL DEFAULT 'open'
        CHECK (review_state IN ('open','acknowledged','snoozed')),
    ADD COLUMN IF NOT EXISTS reviewed_at VARCHAR(64),
    ADD COLUMN IF NOT EXISTS remind_at VARCHAR(64);
