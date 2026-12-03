"""Recipient notification ledger (migration 040); legacy outbox is unchanged."""
from sqlalchemy import Table, Column, String, Integer, Boolean, ForeignKey, UniqueConstraint, Index
from app.infrastructure.persistence.tables import metadata
consents = Table('px_channel_consents', metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('user_id',String(64),ForeignKey('px_users.id'),primary_key=True),
    Column('channel',String(16),primary_key=True), Column('enabled',Boolean,nullable=False),
    Column('generation',String(64),nullable=False), Column('member_stamp',String(64),nullable=False),
    Column('updated_at',String(64),nullable=False))
intents = Table('px_channel_intents', metadata,
    Column('id',String(64),primary_key=True), Column('outbox_id',String(64),ForeignKey('px_tenant_channel_outbox.id'),nullable=False),
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),nullable=False), Column('user_id',String(64),ForeignKey('px_users.id'),nullable=False),
    Column('room_id',String(64),nullable=False), Column('message_id',String(64),nullable=False), Column('channel',String(16),nullable=False),
    Column('provider_ref',String(64),nullable=False), Column('member_stamp',String(64),nullable=False),
    Column('consent_generation',String(64),nullable=False), Column('state',String(24),nullable=False),
    Column('attempts',Integer,nullable=False), Column('available_at',String(64),nullable=False),
    Column('lease_token',String(64)), Column('lease_until',String(64)), Column('created_at',String(64),nullable=False),
    UniqueConstraint('outbox_id','user_id'))
attempts = Table('px_channel_attempts', metadata,
    Column('id',String(64),primary_key=True),Column('intent_id',String(64),ForeignKey('px_channel_intents.id'),nullable=False),
    Column('number',Integer,nullable=False),Column('started_at',String(64),nullable=False),
    Column('finished_at',String(64)),Column('outcome',String(24),nullable=False),
    UniqueConstraint('intent_id','number'))
Index('px_channel_intents_queue',intents.c.tenant_id,intents.c.state,intents.c.available_at)
