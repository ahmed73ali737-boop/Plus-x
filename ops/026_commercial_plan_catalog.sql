CREATE TABLE IF NOT EXISTS px_commercial_plans (
    code VARCHAR(48) PRIMARY KEY,
    revision INTEGER NOT NULL,
    published_version INTEGER NOT NULL,
    draft JSON NOT NULL
);
CREATE TABLE IF NOT EXISTS px_commercial_plan_versions (
    plan_code VARCHAR(48) NOT NULL REFERENCES px_commercial_plans(code),
    version INTEGER NOT NULL,
    source_revision INTEGER NOT NULL,
    definition JSON NOT NULL,
    published_at VARCHAR(64) NOT NULL,
    PRIMARY KEY(plan_code, version),
    UNIQUE(plan_code, source_revision)
);
CREATE OR REPLACE FUNCTION px_protect_plan_version() RETURNS trigger
LANGUAGE plpgsql AS 'BEGIN RAISE EXCEPTION ''Published plan versions are immutable''; END;';
DROP TRIGGER IF EXISTS px_protect_plan_version ON px_commercial_plan_versions;
CREATE TRIGGER px_protect_plan_version BEFORE UPDATE OR DELETE ON px_commercial_plan_versions
FOR EACH ROW EXECUTE FUNCTION px_protect_plan_version();
