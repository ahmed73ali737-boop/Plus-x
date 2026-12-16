"""Explicit resource ownership and atomic cutover receipt; never infer an owner."""
from sqlalchemy import BigInteger, Column, ForeignKey, String, Table, CheckConstraint, event
from app.infrastructure.persistence.tables import metadata

resource_ownerships = Table('px_resource_ownerships', metadata,
    Column('kind', String(16), primary_key=True),
    Column('resource_id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    CheckConstraint("kind IN ('event','agency','organization')", name='px_resource_kind'))
resource_cutover = Table('px_resource_cutover', metadata,
    Column('id', String(16), primary_key=True),
    Column('snapshot_plan_sha256', String(64), nullable=False),
    Column('plan_sha256', String(64), nullable=False),
    Column('applied_at', String(64), nullable=False),
    CheckConstraint("id = 'active'", name='px_resource_cutover_singleton'))

# An event may leave and return. Its previous consents must not come back with it.

link_generations = Table('px_guest_link_generations', metadata,
    Column('event_id', String(64), primary_key=True),
    Column('generation', BigInteger, nullable=False),
    CheckConstraint('generation > 0'))


@event.listens_for(metadata, 'after_create')
def install_link_generation(target, connection, **kw):
    if not all(connection.dialect.has_table(connection, t.name) for t in (resource_ownerships, link_generations)):
        return
    if connection.dialect.name == 'postgresql':
        from app.core.migrations import MIGRATION_PATHS
        path = next(p for p in MIGRATION_PATHS if p.name=='089_guest_link_scope.sql')
        source = path.read_text(encoding='utf-8').split('CREATE OR REPLACE FUNCTION')[1]
        function, trigger = source.split('CREATE OR REPLACE TRIGGER')
        connection.exec_driver_sql('CREATE OR REPLACE FUNCTION'+function)
        connection.exec_driver_sql('CREATE OR REPLACE TRIGGER'+trigger)
    elif connection.dialect.name == 'sqlite':
        for action, side, condition in [
            ('INSERT','NEW',''), ('DELETE','OLD',''),
            ('UPDATE','OLD','AND (OLD.kind<>NEW.kind OR OLD.resource_id<>NEW.resource_id OR OLD.tenant_id<>NEW.tenant_id)'),
            ('UPDATE','NEW','AND (OLD.kind<>NEW.kind OR OLD.resource_id<>NEW.resource_id)')]:
            connection.exec_driver_sql(f"""
                CREATE TRIGGER IF NOT EXISTS px_rotate_guest_scope_{action}_{side}
                AFTER {action} ON px_resource_ownerships
                WHEN {side}.kind='event' {condition}
                BEGIN
                    INSERT INTO px_guest_link_generations(event_id,generation) VALUES({side}.resource_id,1)
                    ON CONFLICT(event_id) DO UPDATE SET generation=generation+1;
                END""")
