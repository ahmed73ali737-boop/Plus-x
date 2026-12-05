from sqlalchemy import Table,Column,String,Integer,BigInteger,ForeignKey,ForeignKeyConstraint,UniqueConstraint,CheckConstraint,Index
from app.infrastructure.persistence.tables import metadata

rates=Table('px_channel_cost_rates',metadata,
    Column('id',String(64),primary_key=True),Column('tenant_id',String(64),ForeignKey('px_tenants.id'),nullable=False),
    Column('provider_ref',String(64),nullable=False),Column('channel',String(16),nullable=False),Column('currency',String(3),nullable=False),
    Column('minor_unit_exponent',Integer,nullable=False),Column('price_minor',BigInteger,nullable=False),Column('per_units',Integer,nullable=False),
    Column('version',Integer,nullable=False),Column('created_at',String(64),nullable=False),Column('created_by',String(64),nullable=False),
    UniqueConstraint('tenant_id','provider_ref','channel','currency','version'),CheckConstraint('price_minor >= 0 AND price_minor <= 1000000000'),
    CheckConstraint('per_units >= 1 AND per_units <= 1000000'),CheckConstraint('version > 0'))
usage=Table('px_channel_cost_usage',metadata,
    Column('id',String(64),primary_key=True),Column('tenant_id',String(64),ForeignKey('px_tenants.id'),nullable=False),
    Column('kind',String(8),nullable=False),Column('attempt_id',String(64),nullable=False),Column('provider_ref',String(64),nullable=False),
    Column('channel',String(16),nullable=False),Column('external_ref',String(160),nullable=False),Column('transport_receipt_ref',String(160)),Column('rate_id',String(64),ForeignKey(rates.c.id),nullable=False),
    Column('currency',String(3),nullable=False),Column('minor_unit_exponent',Integer,nullable=False),Column('units',Integer,nullable=False),
    Column('expected_minor',BigInteger,nullable=False),Column('revision',Integer,nullable=False),Column('created_at',String(64),nullable=False),
    Column('created_by',String(64),nullable=False),Column('initial_fingerprint',String(64),nullable=False),
    UniqueConstraint('tenant_id','kind','attempt_id'),
    CheckConstraint("kind IN ('chat','event')"),CheckConstraint('units >= 1 AND units <= 1000000'),CheckConstraint('expected_minor >= 0 AND expected_minor <= 1000000000000'))
history=Table('px_channel_cost_history',metadata,
    Column('usage_id',String(64),ForeignKey(usage.c.id),primary_key=True),Column('revision',Integer,primary_key=True),
    Column('rate_id',String(64),ForeignKey(rates.c.id),nullable=False),Column('currency',String(3),nullable=False),Column('minor_unit_exponent',Integer,nullable=False),
    Column('units',Integer,nullable=False),Column('expected_minor',BigInteger,nullable=False),Column('reason',String(240),nullable=False),
    Column('external_ref',String(160),nullable=False),Column('recorded_at',String(64),nullable=False),Column('recorded_by',String(64),nullable=False))
invoices=Table('px_channel_cost_invoices',metadata,
    Column('id',String(64),primary_key=True),Column('tenant_id',String(64),ForeignKey('px_tenants.id'),nullable=False),
    Column('provider_ref',String(64),nullable=False),Column('invoice_ref',String(160),nullable=False),Column('currency',String(3),nullable=False),
    Column('minor_unit_exponent',Integer,nullable=False),Column('total_minor',BigInteger,nullable=False),Column('fingerprint',String(64),nullable=False),
    Column('created_at',String(64),nullable=False),Column('created_by',String(64),nullable=False),
    UniqueConstraint('tenant_id','provider_ref','invoice_ref'),CheckConstraint('total_minor >= 0 AND total_minor <= 1000000000000'))
lines=Table('px_channel_cost_invoice_lines',metadata,
    Column('invoice_id',String(64),ForeignKey(invoices.c.id),primary_key=True),Column('line_ref',String(160),primary_key=True),
    Column('external_ref',String(160),nullable=False),Column('channel',String(16),nullable=False),Column('usage_id',String(64),ForeignKey(usage.c.id)),
    Column('units',Integer,nullable=False),Column('amount_minor',BigInteger,nullable=False),
    CheckConstraint('units >= 1 AND units <= 1000000'),CheckConstraint('amount_minor >= 0 AND amount_minor <= 1000000000000'))
mappings=Table('px_channel_cost_mappings',metadata,
    Column('invoice_id',String(64),primary_key=True),Column('line_ref',String(160),primary_key=True),Column('revision',Integer,primary_key=True),
    Column('usage_id',String(64),ForeignKey(usage.c.id)),Column('reason',String(240),nullable=False),Column('recorded_by',String(64),nullable=False),Column('recorded_at',String(64),nullable=False),
    ForeignKeyConstraint(['invoice_id','line_ref'],[lines.c.invoice_id,lines.c.line_ref]),CheckConstraint('revision > 0'))
Index('px_channel_cost_usage_page',usage.c.tenant_id,usage.c.created_at,usage.c.id)
Index('px_channel_cost_invoice_page',invoices.c.tenant_id,invoices.c.created_at,invoices.c.id)
Index('px_channel_cost_claim_reference',lines.c.external_ref,lines.c.invoice_id)
