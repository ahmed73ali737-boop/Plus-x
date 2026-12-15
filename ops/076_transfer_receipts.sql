CREATE TABLE IF NOT EXISTS px_download_transfers (
 tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
 source VARCHAR(24) NOT NULL, day_utc VARCHAR(10) NOT NULL,
 sent_bytes BIGINT NOT NULL CHECK(sent_bytes>=0),
 completed BIGINT NOT NULL CHECK(completed>=0),
 interrupted BIGINT NOT NULL CHECK(interrupted>=0),
 PRIMARY KEY(tenant_id,source,day_utc)
);
CREATE TABLE IF NOT EXISTS px_analytics_handoffs (
 event_id VARCHAR(64) PRIMARY KEY REFERENCES px_analytics_events(id) ON DELETE CASCADE,
 state VARCHAR(20) NOT NULL CHECK(state IN ('sending','accepted','retry_required')),
 attempt INTEGER NOT NULL CHECK(attempt>0),
 updated_at VARCHAR(64) NOT NULL
);
