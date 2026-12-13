from sqlalchemy import Table, Column, String, Integer, Boolean, JSON, ForeignKey, CheckConstraint, Index
from app.infrastructure.persistence.tables import metadata

settings = Table('px_subscription_reminder_settings', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('revision', Integer, nullable=False), Column('enabled', Boolean, nullable=False),
    Column('value', JSON, nullable=False), CheckConstraint('revision > 0'))
settings_receipts = Table('px_subscription_reminder_settings_receipts', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('request_key', String(140), primary_key=True), Column('value', JSON, nullable=False))
events = Table('px_subscription_reminder_events', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('event_key', String(100), primary_key=True), Column('created_at', String(64), nullable=False),
    Column('value', JSON, nullable=False))
attempts = Table('px_subscription_reminder_attempts', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('created_at', String(64), nullable=False), Column('value', JSON, nullable=False))
Index('px_subscription_reminder_attempt_history', attempts.c.tenant_id, attempts.c.id)
