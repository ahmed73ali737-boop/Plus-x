"""Account-owned tenant spaces and private invitations."""
from sqlalchemy import Column, ForeignKey, Index, String, Table, UniqueConstraint
from app.infrastructure.persistence.tables import metadata

tenants = Table('px_tenants', metadata,
    Column('id', String(64), primary_key=True),
    Column('owner_user_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('request_key', String(80), nullable=False),
    Column('name', String(160), nullable=False),
    Column('created_at', String(64), nullable=False),
    UniqueConstraint('owner_user_id', 'request_key', name='px_tenants_creation_key'))

tenant_memberships = Table('px_tenant_memberships', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('user_id', String(64), ForeignKey('px_users.id'), primary_key=True),
    Column('joined_at', String(64), nullable=False))
Index('px_tenant_memberships_user', tenant_memberships.c.user_id, tenant_memberships.c.tenant_id)

tenant_invitations = Table('px_tenant_invitations', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('token_digest', String(64), nullable=False, unique=True),
    Column('expires_at', String(64), nullable=False),
    Column('accepted_by', String(64), ForeignKey('px_users.id')),
    Column('revoked_at', String(64)))
Index('px_tenant_invitations_tenant', tenant_invitations.c.tenant_id)

# px_tenants.owner_user_id is the immutable CREATOR, retained with request_key
# for creation retries. Authorization always uses this separate current owner.
from sqlalchemy import Integer, CheckConstraint

tenant_ownerships = Table('px_tenant_ownerships', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('user_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('revision', Integer, nullable=False),
    Column('state', String(16), nullable=False, server_default='active'),
    Column('state_revision', Integer, nullable=False, server_default='1'),
    CheckConstraint("state IN ('active','suspended')", name='px_tenant_state'),
    CheckConstraint('state_revision > 0', name='px_tenant_state_revision'),
    CheckConstraint('revision > 0', name='px_tenant_owner_revision'))

tenant_ownership_transfers = Table('px_tenant_ownership_transfers', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('from_user_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('to_user_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('target_joined_at', String(64), nullable=False),
    Column('owner_revision', Integer, nullable=False),
    Column('request_key', String(80), nullable=False),
    Column('expires_at', String(64), nullable=False),
    Column('created_at', String(64), nullable=False),
    Column('accepted_at', String(64)),
    Column('cancelled_at', String(64)),
    UniqueConstraint('tenant_id','from_user_id','request_key',name='px_tenant_transfer_request'),
    CheckConstraint('from_user_id <> to_user_id',name='px_tenant_transfer_distinct'),
    CheckConstraint('owner_revision > 0',name='px_tenant_transfer_revision'))
Index('px_tenant_transfers_tenant',tenant_ownership_transfers.c.tenant_id)


def ensure_sqlite_ownership_schema(engine):
    if engine.dialect.name != 'sqlite':
        return
    # Insert missing rows only: restarting must never reset a transferred owner.
    with engine.begin() as tx:
        columns = {row[1] for row in tx.exec_driver_sql('PRAGMA table_info(px_tenant_ownerships)')}
        if 'state' not in columns:
            tx.exec_driver_sql("ALTER TABLE px_tenant_ownerships ADD COLUMN state VARCHAR(16) NOT NULL DEFAULT 'active' CHECK (state IN ('active','suspended'))")
        if 'state_revision' not in columns:
            tx.exec_driver_sql('ALTER TABLE px_tenant_ownerships ADD COLUMN state_revision INTEGER NOT NULL DEFAULT 1 CHECK (state_revision > 0)')
        tx.exec_driver_sql('INSERT INTO px_tenant_ownerships (tenant_id,user_id,revision) '
                          'SELECT id,owner_user_id,1 FROM px_tenants WHERE true '
                          'ON CONFLICT (tenant_id) DO NOTHING')

# Register ownership metadata with the existing tenant schema import.
from app.infrastructure.persistence import resource_ownership_tables as _resource_ownership_tables  # noqa: E402,F401
