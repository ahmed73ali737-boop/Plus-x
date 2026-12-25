-- Metadata & tenant governance extensions: departments, custom business roles,
-- private record attachments, bulk schema version migrations, computed fields,
-- and parallel timed approval workflows. Local tenant scope only; never alters
-- platform credentials, native user roles, financial ledgers, or external services.

CREATE TABLE IF NOT EXISTS px_tenant_departments (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    code VARCHAR(48) NOT NULL,
    name_ar VARCHAR(120) NOT NULL,
    name_en VARCHAR(120) NOT NULL,
    parent_id VARCHAR(64),
    head_user_id VARCHAR(64) REFERENCES px_users(id),
    active INTEGER NOT NULL,
    created_by VARCHAR(64) NOT NULL REFERENCES px_users(id),
    created_at VARCHAR(64) NOT NULL,
    updated_at VARCHAR(64) NOT NULL,
    CONSTRAINT px_tenant_dept_code UNIQUE (tenant_id, code),
    CONSTRAINT px_tenant_dept_active CHECK (active IN (0, 1))
);
CREATE INDEX IF NOT EXISTS px_tenant_dept_tenant ON px_tenant_departments(tenant_id, active, code);

CREATE TABLE IF NOT EXISTS px_tenant_business_roles (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    code VARCHAR(48) NOT NULL,
    name_ar VARCHAR(120) NOT NULL,
    name_en VARCHAR(120) NOT NULL,
    department_id VARCHAR(64),
    capabilities JSON NOT NULL,
    active INTEGER NOT NULL,
    created_by VARCHAR(64) NOT NULL REFERENCES px_users(id),
    created_at VARCHAR(64) NOT NULL,
    updated_at VARCHAR(64) NOT NULL,
    CONSTRAINT px_tenant_brole_code UNIQUE (tenant_id, code),
    CONSTRAINT px_tenant_brole_active CHECK (active IN (0, 1))
);
CREATE INDEX IF NOT EXISTS px_tenant_brole_tenant ON px_tenant_business_roles(tenant_id, active, code);

CREATE TABLE IF NOT EXISTS px_tenant_business_role_assignments (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    role_id VARCHAR(64) NOT NULL REFERENCES px_tenant_business_roles(id),
    user_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    department_id VARCHAR(64),
    assigned_by VARCHAR(64) NOT NULL REFERENCES px_users(id),
    assigned_at VARCHAR(64) NOT NULL,
    revoked_at VARCHAR(64),
    revoked_by VARCHAR(64) REFERENCES px_users(id)
);
CREATE INDEX IF NOT EXISTS px_tenant_brole_assign_scope ON px_tenant_business_role_assignments(tenant_id, user_id, revoked_at);
CREATE INDEX IF NOT EXISTS px_tenant_brole_assign_role ON px_tenant_business_role_assignments(tenant_id, role_id, revoked_at);

CREATE TABLE IF NOT EXISTS px_metadata_record_attachments (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    record_id VARCHAR(64) NOT NULL,
    field_key VARCHAR(64) NOT NULL,
    filename VARCHAR(160) NOT NULL,
    content_type VARCHAR(120) NOT NULL,
    size_bytes BIGINT NOT NULL,
    sha256 VARCHAR(64) NOT NULL,
    storage_key VARCHAR(120) NOT NULL,
    uploaded_by VARCHAR(64) NOT NULL REFERENCES px_users(id),
    uploaded_at VARCHAR(64) NOT NULL,
    deleted_at VARCHAR(64),
    deleted_by VARCHAR(64) REFERENCES px_users(id),
    FOREIGN KEY (tenant_id, record_id) REFERENCES px_metadata_records(tenant_id, id),
    CONSTRAINT px_metadata_attach_size CHECK (size_bytes > 0)
);
CREATE INDEX IF NOT EXISTS px_metadata_attach_record ON px_metadata_record_attachments(tenant_id, record_id, deleted_at);

CREATE TABLE IF NOT EXISTS px_metadata_schema_migrations (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    definition_id VARCHAR(64) NOT NULL,
    from_version INTEGER NOT NULL,
    to_version INTEGER NOT NULL,
    status VARCHAR(20) NOT NULL,
    field_mapping JSON NOT NULL,
    defaults JSON NOT NULL,
    record_snapshots JSON NOT NULL,
    migrated_count INTEGER NOT NULL,
    reason TEXT NOT NULL,
    created_by VARCHAR(64) NOT NULL REFERENCES px_users(id),
    created_at VARCHAR(64) NOT NULL,
    rolled_back_by VARCHAR(64) REFERENCES px_users(id),
    rolled_back_at VARCHAR(64),
    rollback_reason TEXT,
    FOREIGN KEY (tenant_id, definition_id) REFERENCES px_metadata_definitions(tenant_id, id),
    CONSTRAINT px_metadata_mig_status CHECK (status IN ('committed', 'rolled_back')),
    CONSTRAINT px_metadata_mig_versions CHECK (from_version > 0 AND to_version > 0 AND from_version <> to_version)
);
CREATE INDEX IF NOT EXISTS px_metadata_mig_def ON px_metadata_schema_migrations(tenant_id, definition_id, created_at);

CREATE TABLE IF NOT EXISTS px_metadata_computed_fields (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    definition_id VARCHAR(64) NOT NULL,
    field_key VARCHAR(48) NOT NULL,
    label_ar VARCHAR(120) NOT NULL,
    label_en VARCHAR(120) NOT NULL,
    expression VARCHAR(400) NOT NULL,
    precision INTEGER NOT NULL,
    unit VARCHAR(32) NOT NULL,
    active INTEGER NOT NULL,
    created_by VARCHAR(64) NOT NULL REFERENCES px_users(id),
    created_at VARCHAR(64) NOT NULL,
    updated_at VARCHAR(64) NOT NULL,
    FOREIGN KEY (tenant_id, definition_id) REFERENCES px_metadata_definitions(tenant_id, id),
    CONSTRAINT px_metadata_comp_key UNIQUE (tenant_id, definition_id, field_key),
    CONSTRAINT px_metadata_comp_active CHECK (active IN (0, 1)),
    CONSTRAINT px_metadata_comp_prec CHECK (precision >= 0 AND precision <= 6)
);
CREATE INDEX IF NOT EXISTS px_metadata_comp_def ON px_metadata_computed_fields(tenant_id, definition_id, active);

CREATE TABLE IF NOT EXISTS px_metadata_workflow_policies (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    definition_id VARCHAR(64) NOT NULL,
    transition_key VARCHAR(64) NOT NULL,
    mode VARCHAR(24) NOT NULL,
    min_approvals INTEGER NOT NULL,
    branches JSON NOT NULL,
    sla_hours INTEGER NOT NULL,
    escalate_to_user_id VARCHAR(64) REFERENCES px_users(id),
    escalate_to_role_id VARCHAR(64),
    active INTEGER NOT NULL,
    created_by VARCHAR(64) NOT NULL REFERENCES px_users(id),
    created_at VARCHAR(64) NOT NULL,
    updated_at VARCHAR(64) NOT NULL,
    FOREIGN KEY (tenant_id, definition_id) REFERENCES px_metadata_definitions(tenant_id, id),
    CONSTRAINT px_metadata_wfp_mode CHECK (mode IN ('quorum', 'unanimous', 'parallel_branches')),
    CONSTRAINT px_metadata_wfp_bounds CHECK (min_approvals >= 1 AND sla_hours >= 1 AND sla_hours <= 720),
    CONSTRAINT px_metadata_wfp_active CHECK (active IN (0, 1))
);
CREATE INDEX IF NOT EXISTS px_metadata_wfp_def ON px_metadata_workflow_policies(tenant_id, definition_id, active);

CREATE TABLE IF NOT EXISTS px_metadata_workflow_runs (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    record_id VARCHAR(64) NOT NULL,
    policy_id VARCHAR(64) NOT NULL REFERENCES px_metadata_workflow_policies(id),
    transition_key VARCHAR(64) NOT NULL,
    mode VARCHAR(24) NOT NULL,
    status VARCHAR(20) NOT NULL,
    required_approvals INTEGER NOT NULL,
    branches JSON NOT NULL,
    approvals_count INTEGER NOT NULL,
    rejections_count INTEGER NOT NULL,
    due_at VARCHAR(64) NOT NULL,
    escalated_at VARCHAR(64),
    escalated_to VARCHAR(64),
    initiator_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    reason TEXT NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    closed_at VARCHAR(64),
    FOREIGN KEY (tenant_id, record_id) REFERENCES px_metadata_records(tenant_id, id),
    CONSTRAINT px_metadata_wfr_status CHECK (status IN ('open', 'approved', 'rejected', 'escalated', 'cancelled'))
);
CREATE INDEX IF NOT EXISTS px_metadata_wfr_record ON px_metadata_workflow_runs(tenant_id, record_id, status);
CREATE INDEX IF NOT EXISTS px_metadata_wfr_inbox ON px_metadata_workflow_runs(tenant_id, status, due_at);

CREATE TABLE IF NOT EXISTS px_metadata_workflow_votes (
    id VARCHAR(64) PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    run_id VARCHAR(64) NOT NULL REFERENCES px_metadata_workflow_runs(id),
    branch_key VARCHAR(64) NOT NULL,
    voter_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    decision VARCHAR(16) NOT NULL,
    reason TEXT NOT NULL,
    voted_at VARCHAR(64) NOT NULL,
    CONSTRAINT px_metadata_wfv_unique UNIQUE (tenant_id, run_id, branch_key, voter_id),
    CONSTRAINT px_metadata_wfv_decision CHECK (decision IN ('approve', 'reject'))
);
CREATE INDEX IF NOT EXISTS px_metadata_wfv_run ON px_metadata_workflow_votes(tenant_id, run_id);
