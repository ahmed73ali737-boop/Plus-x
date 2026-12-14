-- No backfill: existing rules remain manual until their owner explicitly opts in.
CREATE TABLE IF NOT EXISTS px_analytics_schedules (
    rule_id VARCHAR(64) PRIMARY KEY REFERENCES px_analytics_rules(id) ON DELETE CASCADE,
    owner_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    site_id VARCHAR(64) NOT NULL REFERENCES px_sites(id), tenant_id VARCHAR(64),
    scope_hash VARCHAR(64) NOT NULL, definition_hash VARCHAR(64) NOT NULL, credential_hash VARCHAR(64) NOT NULL,
    revision INTEGER NOT NULL, state VARCHAR(20) NOT NULL, interval_minutes INTEGER NOT NULL,
    consent_version INTEGER NOT NULL, consented_at VARCHAR(64) NOT NULL, consented_rule_revision INTEGER NOT NULL,
    updated_at VARCHAR(64) NOT NULL, next_due_at VARCHAR(64), last_due_at VARCHAR(64),
    last_attempted_at VARCHAR(64), last_evaluated_at VARCHAR(64), last_outcome VARCHAR(40),
    last_error_code VARCHAR(64), skipped_intervals INTEGER NOT NULL DEFAULT 0,
    request_key VARCHAR(64) NOT NULL, request_hash VARCHAR(64) NOT NULL,
    CHECK (revision > 0 AND consented_rule_revision > 0), CHECK (interval_minutes BETWEEN 15 AND 10080),
    CHECK (consent_version = 1), CHECK (state IN ('active','paused','cancelled','blocked','error')),
    CHECK ((state = 'active' AND next_due_at IS NOT NULL) OR (state <> 'active' AND next_due_at IS NULL)),
    CHECK (skipped_intervals >= 0)
);
CREATE INDEX IF NOT EXISTS px_analytics_schedules_due ON px_analytics_schedules(state,next_due_at,rule_id);
CREATE INDEX IF NOT EXISTS px_analytics_schedules_owner ON px_analytics_schedules(owner_id,site_id);
