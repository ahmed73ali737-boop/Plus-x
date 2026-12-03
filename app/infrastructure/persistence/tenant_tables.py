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
