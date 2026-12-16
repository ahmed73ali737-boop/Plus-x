from sqlalchemy import BigInteger, Index, Column, ForeignKey, ForeignKeyConstraint, JSON, String, Table, CheckConstraint, Integer, UniqueConstraint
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

bank_register = Table('px_trial_bank_register', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('revision', Integer, primary_key=True),
    Column('request_key', String(140), nullable=False),
    Column('actor_id', String(64), nullable=False),
    Column('fingerprint', String(64), nullable=False),
    Column('reversed_revision', Integer),
    Column('snapshot', JSON, nullable=False),
    CheckConstraint('revision > 0'),
    CheckConstraint('reversed_revision IS NULL OR (reversed_revision > 0 AND reversed_revision < revision)'),
    UniqueConstraint('tenant_id', 'request_key'), UniqueConstraint('tenant_id', 'reversed_revision'),
    ForeignKeyConstraint(['tenant_id','reversed_revision'],
                         ['px_trial_bank_register.tenant_id','px_trial_bank_register.revision']))

bank_claims = Table('px_trial_bank_claims', metadata,
    Column('tenant_id', String(64), primary_key=True),
    Column('digest', String(64), primary_key=True),
    Column('revision', Integer, nullable=False),
    ForeignKeyConstraint(['tenant_id','revision'],
                         ['px_trial_bank_register.tenant_id','px_trial_bank_register.revision']),
    Index('ix_px_trial_bank_claims_revision', 'tenant_id', 'revision'))

Index('px_invoice_scope', invoices.c.tenant_id, invoices.c.id, unique=True)
evidence = Table('px_payment_evidence', metadata,
    Column('tenant_id', String(64), primary_key=True),
    Column('revision', Integer, primary_key=True),
    Column('invoice_id', String(64), nullable=False),
    Column('request_key', String(140), nullable=False),
    Column('kind', String(12), nullable=False),
    Column('amount_minor', BigInteger, nullable=False),
    Column('state', String(16), nullable=False),
    Column('submission', JSON, nullable=False),
    Column('decision', JSON),
    CheckConstraint('revision > 0'),
    CheckConstraint("kind IN ('payment','refund')"),
    CheckConstraint('amount_minor BETWEEN 1 AND 9007199254740991'),
    CheckConstraint("state IN ('pending','approved','declined','withdrawn','void')"),
    UniqueConstraint('tenant_id', 'request_key'),
    ForeignKeyConstraint(['tenant_id', 'invoice_id'], ['px_tenant_invoices.tenant_id', 'px_tenant_invoices.id']))
Index('px_payment_by_invoice', evidence.c.tenant_id, evidence.c.invoice_id, evidence.c.state)
Index('px_payment_pending', evidence.c.tenant_id, evidence.c.invoice_id, unique=True,
      postgresql_where=evidence.c.state == 'pending', sqlite_where=evidence.c.state == 'pending')
manual_refs = Table('px_manual_references', metadata,
    Column('reference', String(140), primary_key=True),
    Column('tenant_id', String(64), nullable=False),
    Column('invoice_id', String(64), nullable=False),
    ForeignKeyConstraint(['tenant_id', 'invoice_id'], ['px_tenant_invoices.tenant_id', 'px_tenant_invoices.id']))

settlement_events = Table('px_settlement_events', metadata,
    Column('tenant_id', String(64), primary_key=True),
    Column('invoice_id', String(64), primary_key=True),
    Column('revision', Integer, primary_key=True),
    Column('request_key', String(140), nullable=False),
    Column('command_hash', String(64), nullable=False),
    Column('actor_id', String(64), nullable=False),
    Column('owner_revision', Integer, nullable=False),
    Column('action', String(16), nullable=False),
    Column('active_revision', Integer),
    Column('created_at', String(64), nullable=False),
    Column('receipt', JSON, nullable=False),
    CheckConstraint('revision > 0'),
    CheckConstraint("action IN ('submit','reverse','approve','decline','withdraw')"),
    UniqueConstraint('tenant_id', 'request_key'),
    ForeignKeyConstraint(['tenant_id', 'invoice_id'], ['px_tenant_invoices.tenant_id', 'px_tenant_invoices.id']))
