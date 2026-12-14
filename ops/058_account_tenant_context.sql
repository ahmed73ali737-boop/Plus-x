-- Personal navigation only. Resource authorization never reads this preference.
CREATE TABLE IF NOT EXISTS px_account_tenant_contexts (
    user_id VARCHAR(64) PRIMARY KEY REFERENCES px_users(id),
    tenant_id VARCHAR(64) REFERENCES px_tenants(id), membership_stamp VARCHAR(64),
    revision INTEGER NOT NULL CHECK (revision > 0), changed_at VARCHAR(64) NOT NULL,
    CHECK ((tenant_id IS NULL AND membership_stamp IS NULL) OR
           (tenant_id IS NOT NULL AND membership_stamp IS NOT NULL))
);
