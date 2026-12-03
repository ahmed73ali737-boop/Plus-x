from sqlalchemy import Column, DDL, ForeignKey, Integer, JSON, String, Table, UniqueConstraint, event

from app.infrastructure.persistence.tables import metadata

plans = Table('px_commercial_plans', metadata,
              Column('code', String(48), primary_key=True),
              Column('revision', Integer, nullable=False),
              Column('published_version', Integer, nullable=False),
              Column('draft', JSON, nullable=False))
versions = Table('px_commercial_plan_versions', metadata,
                 Column('plan_code', String(48), ForeignKey(plans.c.code), primary_key=True),
                 Column('version', Integer, primary_key=True),
                 Column('source_revision', Integer, nullable=False),
                 Column('definition', JSON, nullable=False),
                 Column('published_at', String(64), nullable=False),
                 UniqueConstraint('plan_code', 'source_revision'))

for operation in ('UPDATE', 'DELETE'):
    event.listen(versions, 'after_create', DDL(
        f'CREATE TRIGGER px_plan_no_{operation.lower()} BEFORE {operation} ON px_commercial_plan_versions '
        "BEGIN SELECT RAISE(ABORT, 'Published plan versions are immutable'); END"
    ).execute_if(dialect='sqlite'))

# Development/test databases created straight from metadata have the same guard
# as existing PostgreSQL databases upgraded via 026.
for statement in (
    "CREATE OR REPLACE FUNCTION px_protect_plan_version() RETURNS trigger LANGUAGE plpgsql "
    "AS 'BEGIN RAISE EXCEPTION ''Published plan versions are immutable''; END;'",
    "CREATE TRIGGER px_protect_plan_version BEFORE UPDATE OR DELETE ON px_commercial_plan_versions "
    "FOR EACH ROW EXECUTE FUNCTION px_protect_plan_version()",
):
    event.listen(versions, 'after_create', DDL(statement).execute_if(dialect='postgresql'))
