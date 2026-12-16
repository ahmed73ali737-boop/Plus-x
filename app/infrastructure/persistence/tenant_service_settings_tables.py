from sqlalchemy import Column, ForeignKey, Integer, String, Table, CheckConstraint, Text, UniqueConstraint
from app.infrastructure.persistence.tables import metadata

service_settings = Table('px_tenant_service_settings', metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('revision',Integer,nullable=False),
    Column('payment_mode',String(24),nullable=False),
    Column('provider_id',String(64)), Column('credential_ref',String(64)),
    Column('desired_currency',String(3),nullable=False),
    Column('default_retention_days',Integer,nullable=False),
    CheckConstraint('revision > 0',name='px_service_revision'),
    CheckConstraint("payment_mode IN ('manual','external_draft')",name='px_service_mode'),
    CheckConstraint('default_retention_days BETWEEN 1 AND 36500',name='px_service_days'))
service_settings_receipts = Table('px_tenant_service_settings_receipts', metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('request_key',String(140),primary_key=True),
    Column('fingerprint',String(64),nullable=False), Column('revision',Integer,nullable=False))

tax_drafts = Table('px_tenant_tax_drafts', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('revision', Integer, primary_key=True),
    Column('request_key', String(140), nullable=False),
    Column('actor_id', String(64), nullable=False),
    Column('created_at', String(64), nullable=False),
    Column('snapshot', Text, nullable=False),
    CheckConstraint('revision > 0', name='px_tax_draft_revision'),
    UniqueConstraint('tenant_id', 'request_key', name='px_tax_draft_key'))

policies = Table('px_tenant_decision_policies', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('area', String(24), primary_key=True),
    Column('revision', Integer, primary_key=True),
    Column('request_key', String(140), nullable=False),
    Column('actor_id', String(64), nullable=False),
    Column('created_at', String(64), nullable=False),
    Column('snapshot', Text, nullable=False),
    CheckConstraint('revision > 0', name='px_decision_revision'),
    UniqueConstraint('tenant_id', 'request_key', name='px_decision_key'))

from sqlalchemy import ForeignKeyConstraint

tax_credits = Table('px_tenant_tax_credit_entries', metadata,
    Column('tenant_id', String(64), primary_key=True),
    Column('draft_revision', Integer, primary_key=True),
    Column('sequence', Integer, primary_key=True),
    Column('request_key', String(140), nullable=False),
    Column('actor_id', String(64), nullable=False),
    Column('snapshot', Text, nullable=False),
    CheckConstraint('sequence > 0'),
    UniqueConstraint('tenant_id', 'request_key'),
    ForeignKeyConstraint(['tenant_id', 'draft_revision'],
                         ['px_tenant_tax_drafts.tenant_id', 'px_tenant_tax_drafts.revision']))
