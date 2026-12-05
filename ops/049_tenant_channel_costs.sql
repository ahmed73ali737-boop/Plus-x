-- Additive operator cost evidence; no provider charges or rewrites.

CREATE TABLE IF NOT EXISTS px_channel_cost_rates (
	id VARCHAR(64) NOT NULL,
	tenant_id VARCHAR(64) NOT NULL,
	provider_ref VARCHAR(64) NOT NULL,
	channel VARCHAR(16) NOT NULL,
	currency VARCHAR(3) NOT NULL,
	minor_unit_exponent INTEGER NOT NULL,
	price_minor BIGINT NOT NULL,
	per_units INTEGER NOT NULL,
	version INTEGER NOT NULL,
	created_at VARCHAR(64) NOT NULL,
	created_by VARCHAR(64) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (tenant_id, provider_ref, channel, currency, version),
	CHECK (price_minor >= 0 AND price_minor <= 1000000000),
	CHECK (per_units >= 1 AND per_units <= 1000000),
	CHECK (version > 0),
	FOREIGN KEY(tenant_id) REFERENCES px_tenants (id)
);

CREATE TABLE IF NOT EXISTS px_channel_cost_usage (
	id VARCHAR(64) NOT NULL,
	tenant_id VARCHAR(64) NOT NULL,
	kind VARCHAR(8) NOT NULL,
	attempt_id VARCHAR(64) NOT NULL,
	provider_ref VARCHAR(64) NOT NULL,
	channel VARCHAR(16) NOT NULL,
	external_ref VARCHAR(160) NOT NULL,
	transport_receipt_ref VARCHAR(160),
	rate_id VARCHAR(64) NOT NULL,
	currency VARCHAR(3) NOT NULL,
	minor_unit_exponent INTEGER NOT NULL,
	units INTEGER NOT NULL,
	expected_minor BIGINT NOT NULL,
	revision INTEGER NOT NULL,
	created_at VARCHAR(64) NOT NULL,
	created_by VARCHAR(64) NOT NULL,
	initial_fingerprint VARCHAR(64) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (tenant_id, kind, attempt_id),
	CHECK (kind IN ('chat','event')),
	CHECK (units >= 1 AND units <= 1000000),
	CHECK (expected_minor >= 0 AND expected_minor <= 1000000000000),
	FOREIGN KEY(tenant_id) REFERENCES px_tenants (id),
	FOREIGN KEY(rate_id) REFERENCES px_channel_cost_rates (id)
);

CREATE INDEX IF NOT EXISTS px_channel_cost_usage_page ON px_channel_cost_usage (tenant_id, created_at, id);

CREATE TABLE IF NOT EXISTS px_channel_cost_history (
	usage_id VARCHAR(64) NOT NULL,
	revision INTEGER NOT NULL,
	rate_id VARCHAR(64) NOT NULL,
	currency VARCHAR(3) NOT NULL,
	minor_unit_exponent INTEGER NOT NULL,
	units INTEGER NOT NULL,
	expected_minor BIGINT NOT NULL,
	reason VARCHAR(240) NOT NULL,
	external_ref VARCHAR(160) NOT NULL,
	recorded_at VARCHAR(64) NOT NULL,
	recorded_by VARCHAR(64) NOT NULL,
	PRIMARY KEY (usage_id, revision),
	FOREIGN KEY(usage_id) REFERENCES px_channel_cost_usage (id),
	FOREIGN KEY(rate_id) REFERENCES px_channel_cost_rates (id)
);

CREATE TABLE IF NOT EXISTS px_channel_cost_invoices (
	id VARCHAR(64) NOT NULL,
	tenant_id VARCHAR(64) NOT NULL,
	provider_ref VARCHAR(64) NOT NULL,
	invoice_ref VARCHAR(160) NOT NULL,
	currency VARCHAR(3) NOT NULL,
	minor_unit_exponent INTEGER NOT NULL,
	total_minor BIGINT NOT NULL,
	fingerprint VARCHAR(64) NOT NULL,
	created_at VARCHAR(64) NOT NULL,
	created_by VARCHAR(64) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (tenant_id, provider_ref, invoice_ref),
	CHECK (total_minor >= 0 AND total_minor <= 1000000000000),
	FOREIGN KEY(tenant_id) REFERENCES px_tenants (id)
);

CREATE INDEX IF NOT EXISTS px_channel_cost_invoice_page ON px_channel_cost_invoices (tenant_id, created_at, id);

CREATE TABLE IF NOT EXISTS px_channel_cost_invoice_lines (
	invoice_id VARCHAR(64) NOT NULL,
	line_ref VARCHAR(160) NOT NULL,
	external_ref VARCHAR(160) NOT NULL,
	channel VARCHAR(16) NOT NULL,
	usage_id VARCHAR(64),
	units INTEGER NOT NULL,
	amount_minor BIGINT NOT NULL,
	PRIMARY KEY (invoice_id, line_ref),
	CHECK (units >= 1 AND units <= 1000000),
	CHECK (amount_minor >= 0 AND amount_minor <= 1000000000000),
	FOREIGN KEY(invoice_id) REFERENCES px_channel_cost_invoices (id),
	FOREIGN KEY(usage_id) REFERENCES px_channel_cost_usage (id)
);

CREATE INDEX IF NOT EXISTS px_channel_cost_claim_reference ON px_channel_cost_invoice_lines (external_ref, invoice_id);

CREATE TABLE IF NOT EXISTS px_channel_cost_mappings (
	invoice_id VARCHAR(64) NOT NULL,
	line_ref VARCHAR(160) NOT NULL,
	revision INTEGER NOT NULL,
	usage_id VARCHAR(64),
	reason VARCHAR(240) NOT NULL,
	recorded_by VARCHAR(64) NOT NULL,
	recorded_at VARCHAR(64) NOT NULL,
	PRIMARY KEY (invoice_id, line_ref, revision),
	FOREIGN KEY(invoice_id, line_ref) REFERENCES px_channel_cost_invoice_lines (invoice_id, line_ref),
	CHECK (revision > 0),
	FOREIGN KEY(usage_id) REFERENCES px_channel_cost_usage (id)
);
