from sqlalchemy import Table, Column, String, Integer, ForeignKey, CheckConstraint
from app.infrastructure.persistence.tables import metadata

contexts = Table('px_account_tenant_contexts', metadata,
    Column('user_id', String(64), ForeignKey('px_users.id'), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id')),
    Column('membership_stamp', String(64)), Column('revision', Integer, nullable=False),
    Column('changed_at', String(64), nullable=False), CheckConstraint('revision > 0'),
    CheckConstraint('(tenant_id IS NULL AND membership_stamp IS NULL) OR (tenant_id IS NOT NULL AND membership_stamp IS NOT NULL)'))
