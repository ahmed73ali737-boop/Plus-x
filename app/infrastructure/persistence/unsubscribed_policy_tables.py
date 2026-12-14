from sqlalchemy import Table, Column, String, Integer, JSON, Text, ForeignKey, UniqueConstraint, CheckConstraint
from app.infrastructure.persistence.tables import metadata

drafts = Table('px_unsubscribed_policy_drafts', metadata,
    Column('id', String(16), primary_key=True), Column('revision', Integer, nullable=False),
    Column('definition', JSON, nullable=False), Column('state', String(16), nullable=False),
    Column('author_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('submitted_by', String(64), ForeignKey('px_users.id')), Column('updated_at', String(64), nullable=False),
    Column('review_reason', Text), CheckConstraint('revision > 0'),
    CheckConstraint("state IN ('draft','submitted','approved','rejected')"))
versions = Table('px_unsubscribed_policy_versions', metadata,
    Column('version', Integer, primary_key=True), Column('definition', JSON, nullable=False),
    Column('draft_revision', Integer, nullable=False), Column('author_id', String(64), nullable=False),
    Column('submitted_by', String(64), nullable=False), Column('approved_by', String(64), nullable=False),
    Column('published_at', String(64), nullable=False), Column('request_key', String(140), nullable=False),
    Column('reason', Text, nullable=False), UniqueConstraint('approved_by', 'request_key'),
    CheckConstraint('version > 0'), CheckConstraint('approved_by <> author_id AND approved_by <> submitted_by'))
transitions = Table('px_unsubscribed_transitions', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('revision', Integer, nullable=False), Column('version', Integer, ForeignKey('px_unsubscribed_policy_versions.version'), nullable=False),
    Column('definition', JSON, nullable=False), Column('noticed_at', String(64), nullable=False),
    Column('grace_until', String(64), nullable=False), Column('actor_id', String(64), nullable=False),
    Column('notice_channel', String(32), nullable=False), CheckConstraint('revision > 0'))
receipts = Table('px_unsubscribed_transition_receipts', metadata,
    Column('id', String(64), primary_key=True), Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('actor_id', String(64), nullable=False), Column('request_key', String(140), nullable=False),
    Column('request_hash', String(64), nullable=False), Column('response', JSON, nullable=False),
    Column('created_at', String(64), nullable=False), UniqueConstraint('tenant_id', 'actor_id', 'request_key'))
