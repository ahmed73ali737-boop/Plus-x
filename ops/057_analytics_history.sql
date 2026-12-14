-- Aggregate-only, actor-scoped local report history. No external delivery queue.
CREATE TABLE IF NOT EXISTS px_analytics_locks (
    owner_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    site_id VARCHAR(64) NOT NULL REFERENCES px_sites(id),
    revision BIGINT NOT NULL,
    PRIMARY KEY (owner_id, site_id)
);
CREATE TABLE IF NOT EXISTS px_analytics_snapshots (
    id VARCHAR(64) PRIMARY KEY,
    owner_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    site_id VARCHAR(64) NOT NULL REFERENCES px_sites(id),
    tenant_id VARCHAR(64), scope_hash VARCHAR(64) NOT NULL,
    title VARCHAR(100) NOT NULL, filters JSON NOT NULL,
    schema_version INTEGER NOT NULL, payload TEXT NOT NULL, sequence BIGINT NOT NULL,
    size_bytes INTEGER NOT NULL, created_at VARCHAR(64) NOT NULL, expires_at VARCHAR(64) NOT NULL,
    request_key VARCHAR(64) NOT NULL, request_hash VARCHAR(64) NOT NULL,
    UNIQUE (owner_id, site_id, request_key),
    CHECK (size_bytes > 0 AND size_bytes <= 524288), CHECK (sequence > 0)
);
CREATE INDEX IF NOT EXISTS px_analytics_snapshots_scope ON px_analytics_snapshots(owner_id, site_id, scope_hash, created_at);
CREATE INDEX IF NOT EXISTS px_analytics_snapshots_tenant ON px_analytics_snapshots(tenant_id);
CREATE TABLE IF NOT EXISTS px_analytics_rules (
    id VARCHAR(64) PRIMARY KEY,
    owner_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    site_id VARCHAR(64) NOT NULL REFERENCES px_sites(id),
    tenant_id VARCHAR(64), scope_hash VARCHAR(64) NOT NULL,
    title VARCHAR(100) NOT NULL, definition JSON NOT NULL, metric_id VARCHAR(64) NOT NULL,
    operator VARCHAR(8) NOT NULL, threshold JSON NOT NULL, filters JSON NOT NULL,
    window_hours INTEGER NOT NULL, cooldown_minutes INTEGER NOT NULL, minimum_count INTEGER NOT NULL,
    enabled BOOLEAN NOT NULL, revision INTEGER NOT NULL,
    created_at VARCHAR(64) NOT NULL, updated_at VARCHAR(64) NOT NULL,
    last_triggered_at VARCHAR(64), last_evaluation JSON,
    request_key VARCHAR(64) NOT NULL, request_hash VARCHAR(64) NOT NULL,
    UNIQUE (owner_id, site_id, request_key),
    CHECK (operator IN ('gt','gte','lt','lte')),
    CHECK (window_hours BETWEEN 1 AND 720),
    CHECK (cooldown_minutes BETWEEN 1 AND 10080),
    CHECK (minimum_count BETWEEN 5 AND 1000000),
    CHECK (revision > 0)
);
CREATE INDEX IF NOT EXISTS px_analytics_rules_scope ON px_analytics_rules(owner_id, site_id, scope_hash);
CREATE TABLE IF NOT EXISTS px_analytics_events (
    id VARCHAR(64) PRIMARY KEY,
    owner_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    site_id VARCHAR(64) NOT NULL REFERENCES px_sites(id),
    tenant_id VARCHAR(64), scope_hash VARCHAR(64) NOT NULL,
    rule_id VARCHAR(64) NOT NULL, title VARCHAR(100) NOT NULL, sequence BIGINT NOT NULL,
    definition JSON NOT NULL, evaluation JSON NOT NULL, created_at VARCHAR(64) NOT NULL,
    CHECK (sequence > 0)
);
CREATE INDEX IF NOT EXISTS px_analytics_events_scope ON px_analytics_events(owner_id, site_id, scope_hash, created_at);
