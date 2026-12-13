from sqlalchemy import Table,Column,String,BigInteger,JSON,ForeignKey,CheckConstraint,Index
from app.infrastructure.persistence.tables import metadata

usage=Table('px_tenant_usage_ledger',metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('metric',String(32),primary_key=True),Column('operation_key',String(64),primary_key=True),
    Column('period_key',String(64),primary_key=True),Column('amount',BigInteger,nullable=False),
    Column('state',String(16),nullable=False),Column('created_at',String(64),nullable=False),
    Column('updated_at',String(64),nullable=False),Column('snapshot',JSON,nullable=False),
    CheckConstraint("metric IN ('chat_messages','export_jobs','storage_bytes')"),
    CheckConstraint("state IN ('reserved','consumed','released')"),
    CheckConstraint('amount > 0 AND amount <= 9007199254740991'))
Index('px_tenant_usage_period',usage.c.tenant_id,usage.c.metric,usage.c.period_key,usage.c.state)
