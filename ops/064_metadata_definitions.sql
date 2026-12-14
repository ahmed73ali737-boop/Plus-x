-- Local metadata only. No starter is inserted or published by this migration.
CREATE TABLE IF NOT EXISTS px_metadata_definitions (
    id VARCHAR(64) PRIMARY KEY, tenant_id VARCHAR(64) NOT NULL REFERENCES px_tenants(id),
    code VARCHAR(64) NOT NULL, family VARCHAR(16) NOT NULL, revision INTEGER NOT NULL,
    status VARCHAR(16) NOT NULL, published_version INTEGER, draft_schema JSON NOT NULL, published_schema JSON,
    contributors JSON NOT NULL, created_by VARCHAR(64) NOT NULL REFERENCES px_users(id),
    created_at VARCHAR(64) NOT NULL, updated_at VARCHAR(64) NOT NULL, archived_at VARCHAR(64), archive_reason TEXT,
    review_id VARCHAR(64), reviewer_id VARCHAR(64), submitted_by VARCHAR(64), submitted_revision INTEGER,
    submitted_at VARCHAR(64), submitted_scope VARCHAR(64), reviewer_scope VARCHAR(64),
    UNIQUE(tenant_id,id), UNIQUE(tenant_id,code),
    CHECK(revision > 0 AND revision <= 2147483647), CHECK(published_version IS NULL OR published_version > 0),
    CHECK(status IN ('draft','submitted','published','rejected','archived')),
    CHECK(family IN ('party','product','request','order','operation','asset','document','custom'))
);
CREATE INDEX IF NOT EXISTS px_metadata_definitions_tenant ON px_metadata_definitions(tenant_id,code);
CREATE TABLE IF NOT EXISTS px_metadata_definition_reviews (
    id VARCHAR(64) PRIMARY KEY, tenant_id VARCHAR(64) NOT NULL, definition_id VARCHAR(64) NOT NULL,
    submitted_revision INTEGER NOT NULL, schema JSON NOT NULL, hash VARCHAR(64) NOT NULL,
    contributors JSON NOT NULL, contributor_authorities JSON NOT NULL,
    submitted_by VARCHAR(64) NOT NULL REFERENCES px_users(id), reviewer_id VARCHAR(64) NOT NULL REFERENCES px_users(id),
    submitted_scope VARCHAR(64) NOT NULL, reviewer_scope VARCHAR(64) NOT NULL,
    created_at VARCHAR(64) NOT NULL, status VARCHAR(16) NOT NULL,
    decided_by VARCHAR(64) REFERENCES px_users(id), decided_at VARCHAR(64), reason TEXT, published_version INTEGER,
    FOREIGN KEY(tenant_id,definition_id) REFERENCES px_metadata_definitions(tenant_id,id),
    UNIQUE(tenant_id,definition_id,submitted_revision), UNIQUE(tenant_id,definition_id,id),
    CHECK(submitted_revision > 0), CHECK(submitted_by <> reviewer_id),
    CHECK(status IN ('pending','approved','rejected','withdrawn'))
);
CREATE INDEX IF NOT EXISTS px_metadata_definition_reviews_target ON px_metadata_definition_reviews(tenant_id,reviewer_id,status);
CREATE TABLE IF NOT EXISTS px_metadata_definition_versions (
    tenant_id VARCHAR(64) NOT NULL, definition_id VARCHAR(64) NOT NULL, version INTEGER NOT NULL,
    schema JSON NOT NULL, hash VARCHAR(64) NOT NULL, created_at VARCHAR(64) NOT NULL,
    created_by VARCHAR(64) NOT NULL REFERENCES px_users(id), submitted_by VARCHAR(64) NOT NULL REFERENCES px_users(id),
    approved_by VARCHAR(64) NOT NULL REFERENCES px_users(id), review_id VARCHAR(64) NOT NULL,
    contributors JSON NOT NULL, author_receipt JSON NOT NULL, approver_receipt JSON NOT NULL,
    PRIMARY KEY(tenant_id,definition_id,version),
    FOREIGN KEY(tenant_id,definition_id) REFERENCES px_metadata_definitions(tenant_id,id),
    FOREIGN KEY(tenant_id,definition_id,review_id) REFERENCES px_metadata_definition_reviews(tenant_id,definition_id,id),
    CHECK(version > 0), CHECK(approved_by <> created_by AND approved_by <> submitted_by)
);
CREATE TABLE IF NOT EXISTS px_metadata_definition_receipts (
    tenant_id VARCHAR(64) NOT NULL, actor_id VARCHAR(64) NOT NULL REFERENCES px_users(id), request_key VARCHAR(80) NOT NULL,
    request_hash VARCHAR(64) NOT NULL, scope_fingerprint VARCHAR(64) NOT NULL, action VARCHAR(32) NOT NULL,
    definition_id VARCHAR(64) NOT NULL, revision INTEGER NOT NULL, version INTEGER, review_id VARCHAR(64), reason TEXT,
    created_at VARCHAR(64) NOT NULL, PRIMARY KEY(tenant_id,actor_id,request_key),
    FOREIGN KEY(tenant_id,definition_id) REFERENCES px_metadata_definitions(tenant_id,id), CHECK(revision > 0)
);
