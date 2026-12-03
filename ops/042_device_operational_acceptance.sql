-- Operator testimony is distinct from telemetry. Credentials are never stored here.
-- Existing device rows are enrolled lazily under the tenant/device lock order.
CREATE TABLE IF NOT EXISTS px_device_acceptance (
    device_id VARCHAR(64) PRIMARY KEY REFERENCES px_devices(id),
    revision INTEGER NOT NULL DEFAULT 0,
    generation INTEGER NOT NULL DEFAULT 0,
    evidence JSON,
    CONSTRAINT px_device_acceptance_revision CHECK (revision >= 0),
    CONSTRAINT px_device_acceptance_generation CHECK (generation >= 0)
);
CREATE TABLE IF NOT EXISTS px_device_operation_requests (
    device_id VARCHAR(64) NOT NULL REFERENCES px_devices(id),
    request_key VARCHAR(80) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    result JSON NOT NULL,
    PRIMARY KEY (device_id, request_key)
);
