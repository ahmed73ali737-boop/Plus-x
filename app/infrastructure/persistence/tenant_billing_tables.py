from sqlalchemy import Column, ForeignKey, ForeignKeyConstraint, JSON, String, Table, CheckConstraint, Integer, UniqueConstraint
from app.infrastructure.persistence.tables import metadata

subscriptions=Table('px_tenant_subscriptions',metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('value',JSON,nullable=False))
billing_receipts=Table('px_tenant_billing_receipts',metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('request_key',String(160),primary_key=True),Column('value',JSON,nullable=False))
invoices=Table('px_tenant_invoices',metadata,
    Column('id',String(64),primary_key=True),
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),nullable=False,index=True),
    Column('value',JSON,nullable=False))
quota_reservations=Table('px_tenant_quota_reservations',metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('resource',String(16),primary_key=True),Column('resource_key',String(160),primary_key=True))

settlement_references=Table('px_tenant_settlement_references',metadata,
    Column('reference',String(140),primary_key=True),
    Column('invoice_id',String(64),ForeignKey('px_tenant_invoices.id'),nullable=False,unique=True))

payment_trials = Table('px_tenant_payment_trials', metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('revision',Integer,primary_key=True),
    Column('actor_id',String(64),nullable=False),
    Column('request_key',String(140),nullable=False),
    Column('snapshot',JSON,nullable=False),
    CheckConstraint('revision > 0',name='px_trial_revision'),
    UniqueConstraint('tenant_id','request_key',name='px_trial_request'))

proration_trials = Table('px_tenant_proration_trials', metadata,
    Column('tenant_id', String(64), primary_key=True),
    Column('revision', Integer, primary_key=True),
    Column('preview_receipt', String(160), nullable=False),
    Column('action', String(12), nullable=False),
    Column('actor_id', String(64), nullable=False),
    Column('request_key', String(140), nullable=False),
    Column('snapshot', JSON, nullable=False),
    CheckConstraint('revision > 0'),
    CheckConstraint("action IN ('simulate','reverse')"),
    UniqueConstraint('tenant_id', 'request_key'),
    UniqueConstraint('tenant_id', 'preview_receipt', 'action'),
    ForeignKeyConstraint(['tenant_id','preview_receipt'],
                         ['px_tenant_billing_receipts.tenant_id','px_tenant_billing_receipts.request_key']))
