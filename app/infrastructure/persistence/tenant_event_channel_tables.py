"""Additive event delivery ledger; no rewrites of the legacy chat outbox."""
from sqlalchemy import Table,Column,String,Integer,Boolean,ForeignKey,UniqueConstraint,CheckConstraint,Index
from app.infrastructure.persistence.tables import metadata
consents=Table('px_event_channel_consents',metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('user_id',String(64),ForeignKey('px_users.id'),primary_key=True),Column('channel',String(16),primary_key=True),
    Column('enabled',Boolean,nullable=False),Column('generation',String(64),nullable=False),
    Column('member_stamp',String(64),nullable=False),Column('updated_at',String(64),nullable=False),
    CheckConstraint("channel IN ('email','sms','whatsapp')"))
policies=Table('px_event_channel_policies',metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('category',String(16),primary_key=True),Column('channel',String(16),primary_key=True),
    Column('enabled',Boolean,nullable=False),Column('revision',Integer,nullable=False),
    Column('generation',String(64),nullable=False),Column('provider_ref',String(64)),Column('template_ref',String(64)),
    CheckConstraint("category IN ('support','billing')"),CheckConstraint("channel IN ('email','sms','whatsapp')"),CheckConstraint('revision > 0'))
intents=Table('px_event_channel_intents',metadata,
    Column('id',String(64),primary_key=True),Column('tenant_id',String(64),ForeignKey('px_tenants.id'),nullable=False),
    Column('notification_id',String(64),ForeignKey('px_tenant_notifications.id'),nullable=False),
    Column('user_id',String(64),ForeignKey('px_users.id'),nullable=False),Column('member_stamp',String(64),nullable=False),
    Column('category',String(16),nullable=False),Column('kind',String(32),nullable=False),Column('target_id',String(64),nullable=False),
    Column('channel',String(16),nullable=False),Column('provider_ref',String(64),nullable=False),Column('template_ref',String(64),nullable=False),
    Column('policy_generation',String(64),nullable=False),Column('consent_generation',String(64),nullable=False),
    Column('preference_revision',Integer,nullable=False),Column('state',String(24),nullable=False),Column('attempts',Integer,nullable=False),
    Column('available_at',String(64),nullable=False),Column('created_at',String(64),nullable=False),Column('lease_token',String(64)),Column('lease_until',String(64)),
    UniqueConstraint('notification_id','channel'),CheckConstraint('attempts >= 0 AND attempts <= 5'))
attempts=Table('px_event_channel_attempts',metadata,
    Column('id',String(64),primary_key=True),Column('intent_id',String(64),ForeignKey('px_event_channel_intents.id'),nullable=False),
    Column('number',Integer,nullable=False),Column('started_at',String(64),nullable=False),Column('finished_at',String(64)),
    Column('outcome',String(24),nullable=False),Column('receipt_ref',String(160)),UniqueConstraint('intent_id','number'))
Index('px_event_channel_queue',intents.c.tenant_id,intents.c.state,intents.c.available_at)
receipts=Table('px_event_channel_receipts',metadata,
    Column('id',String(64),primary_key=True),Column('intent_id',String(64),ForeignKey('px_event_channel_intents.id'),nullable=False),
    Column('number',Integer,nullable=False),Column('checked_at',String(64),nullable=False),Column('outcome',String(24),nullable=False),
    Column('receipt_ref',String(160),nullable=False),UniqueConstraint('intent_id','number'),CheckConstraint('number > 0 AND number <= 20'))
