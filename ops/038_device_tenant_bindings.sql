-- Bind existing devices only through the explicit resource cutover transaction.
-- Missing bindings must never be inferred from a newly assigned resource tenant.
CREATE TABLE IF NOT EXISTS px_device_tenant_bindings (
    device_id VARCHAR(64) PRIMARY KEY REFERENCES px_devices(id),
    tenant_id VARCHAR(64) REFERENCES px_tenants(id),
    event_id VARCHAR(64)
);
