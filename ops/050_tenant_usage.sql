-- Opt-in usage evidence. Existing resources and historical invoices are untouched.
CREATE TABLE IF NOT EXISTS px_tenant_usage_ledger (
 tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
 metric VARCHAR(32) NOT NULL,
 operation_key VARCHAR(64) NOT NULL,
 period_key VARCHAR(64) NOT NULL,
 amount BIGINT NOT NULL,
 state VARCHAR(16) NOT NULL,
 created_at VARCHAR(64) NOT NULL,
 updated_at VARCHAR(64) NOT NULL,
 snapshot JSON NOT NULL,
 PRIMARY KEY (tenant_id,metric,operation_key,period_key),
 CHECK (metric IN ('chat_messages','export_jobs','storage_bytes')),
 CHECK (state IN ('reserved','consumed','released')),
 CHECK (amount > 0 AND amount <= 9007199254740991)
);
CREATE INDEX IF NOT EXISTS px_tenant_usage_period ON px_tenant_usage_ledger (tenant_id,metric,period_key,state);
