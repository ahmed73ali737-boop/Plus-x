"""Tenant-owned support conversations; foreign keys keep child rows in the same space."""
from sqlalchemy import (CheckConstraint, Column, ForeignKey, ForeignKeyConstraint, Index,
                        Integer, String, Table, Text, UniqueConstraint)
from app.infrastructure.persistence.tables import metadata

tickets = Table('px_tenant_support_tickets', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('requester_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('assignee_id', String(64), ForeignKey('px_users.id')), Column('assignee_joined_at', String(64)),
    Column('kind', String(20), nullable=False), Column('subject', String(160), nullable=False),
    Column('state', String(20), nullable=False), Column('revision', Integer, nullable=False),
    Column('request_key', String(96), nullable=False), Column('request_hash', String(64), nullable=False),
    Column('created_at', String(64), nullable=False), Column('updated_at', String(64), nullable=False),
    UniqueConstraint('tenant_id','id'), UniqueConstraint('tenant_id','requester_id','request_key'),
    CheckConstraint("kind IN ('complaint','suggestion','request')"),
    CheckConstraint("state IN ('open','pending','closed')"), CheckConstraint('revision > 0'))
Index('px_support_requester', tickets.c.tenant_id, tickets.c.requester_id, tickets.c.created_at)
Index('px_support_assignee', tickets.c.tenant_id, tickets.c.assignee_id, tickets.c.created_at)

messages = Table('px_tenant_support_messages', metadata,
    Column('id', String(64), primary_key=True), Column('tenant_id', String(64), nullable=False),
    Column('ticket_id', String(64), nullable=False), Column('author_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('body', Text, nullable=False), Column('request_key', String(96), nullable=False),
    Column('created_at', String(64), nullable=False),
    ForeignKeyConstraint(['tenant_id','ticket_id'],['px_tenant_support_tickets.tenant_id','px_tenant_support_tickets.id']),
    UniqueConstraint('ticket_id','author_id','request_key'))
Index('px_support_messages_by_ticket', messages.c.tenant_id, messages.c.ticket_id, messages.c.created_at)

events = Table('px_tenant_support_events', metadata,
    Column('id', String(64), primary_key=True), Column('tenant_id', String(64), nullable=False),
    Column('ticket_id', String(64), nullable=False), Column('actor_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('revision', Integer, nullable=False), Column('from_state', String(20)), Column('to_state', String(20), nullable=False),
    Column('from_assignee', String(64)), Column('to_assignee', String(64)), Column('at', String(64), nullable=False),
    ForeignKeyConstraint(['tenant_id','ticket_id'],['px_tenant_support_tickets.tenant_id','px_tenant_support_tickets.id']),
    UniqueConstraint('ticket_id','revision'))
