"""Aggregate-only snapshot storage; no contact, raw-answer or delivery queue."""
from sqlalchemy import BigInteger, Boolean, CheckConstraint, Column, ForeignKey, Index, Integer, JSON, String, Table, Text, UniqueConstraint
from app.infrastructure.persistence.tables import metadata

locks = Table('px_analytics_locks', metadata,
    Column('owner_id', String(64), ForeignKey('px_users.id'), primary_key=True),
    Column('site_id', String(64), ForeignKey('px_sites.id'), primary_key=True),
    Column('revision', BigInteger, nullable=False))

snapshots = Table('px_analytics_snapshots', metadata,
    Column('id', String(64), primary_key=True),
    Column('owner_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('site_id', String(64), ForeignKey('px_sites.id'), nullable=False),
    Column('tenant_id', String(64)), Column('scope_hash', String(64), nullable=False),
    Column('title', String(100), nullable=False), Column('filters', JSON, nullable=False),
    Column('schema_version', Integer, nullable=False), Column('payload', Text, nullable=False),
    Column('sequence', BigInteger, nullable=False),
    Column('size_bytes', Integer, nullable=False), Column('created_at', String(64), nullable=False),
    Column('expires_at', String(64), nullable=False), Column('request_key', String(64), nullable=False),
    Column('request_hash', String(64), nullable=False),
    UniqueConstraint('owner_id', 'site_id', 'request_key', name='px_analytics_snapshot_request'),
    CheckConstraint('size_bytes > 0 AND size_bytes <= 524288', name='px_analytics_snapshot_size'),
    Column('review_revision', Integer, nullable=False, server_default='0'),
    Column('review_state', String(16), nullable=False, server_default='open'),
    Column('reviewed_at', String(64)), Column('remind_at', String(64)),
    CheckConstraint('review_revision >= 0'),
    CheckConstraint("review_state IN ('open','acknowledged','snoozed')"),
    CheckConstraint('sequence > 0', name='px_analytics_snapshot_sequence'))
Index('px_analytics_snapshots_scope', snapshots.c.owner_id, snapshots.c.site_id, snapshots.c.scope_hash, snapshots.c.created_at)
Index('px_analytics_snapshots_tenant', snapshots.c.tenant_id)

rules = Table('px_analytics_rules', metadata,
    Column('id', String(64), primary_key=True),
    Column('owner_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('site_id', String(64), ForeignKey('px_sites.id'), nullable=False),
    Column('tenant_id', String(64)), Column('scope_hash', String(64), nullable=False),
    Column('title', String(100), nullable=False), Column('definition', JSON, nullable=False),
    Column('metric_id', String(64), nullable=False), Column('operator', String(8), nullable=False),
    Column('threshold', JSON, nullable=False), Column('filters', JSON, nullable=False),
    Column('window_hours', Integer, nullable=False), Column('cooldown_minutes', Integer, nullable=False),
    Column('minimum_count', Integer, nullable=False), Column('enabled', Boolean, nullable=False),
    Column('revision', Integer, nullable=False), Column('created_at', String(64), nullable=False),
    Column('updated_at', String(64), nullable=False), Column('last_triggered_at', String(64)),
    Column('last_evaluation', JSON), Column('request_key', String(64), nullable=False), Column('request_hash', String(64), nullable=False),
    UniqueConstraint('owner_id', 'site_id', 'request_key', name='px_analytics_rule_request'),
    CheckConstraint("operator IN ('gt','gte','lt','lte')", name='px_analytics_rule_operator'),
    CheckConstraint('window_hours BETWEEN 1 AND 720', name='px_analytics_rule_window'),
    CheckConstraint('cooldown_minutes BETWEEN 1 AND 10080', name='px_analytics_rule_cooldown'),
    CheckConstraint('minimum_count BETWEEN 5 AND 1000000', name='px_analytics_rule_minimum'),
    CheckConstraint('revision > 0', name='px_analytics_rule_revision'))
Index('px_analytics_rules_scope', rules.c.owner_id, rules.c.site_id, rules.c.scope_hash)

events = Table('px_analytics_events', metadata,
    Column('id', String(64), primary_key=True), Column('owner_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('site_id', String(64), ForeignKey('px_sites.id'), nullable=False), Column('tenant_id', String(64)),
    Column('scope_hash', String(64), nullable=False), Column('rule_id', String(64), nullable=False),
    Column('sequence', BigInteger, nullable=False),
    Column('title', String(100), nullable=False), Column('definition', JSON, nullable=False),
    Column('evaluation', JSON, nullable=False), Column('created_at', String(64), nullable=False),
    Column('review_revision', Integer, nullable=False, server_default='0'),
    Column('review_state', String(16), nullable=False, server_default='open'),
    Column('reviewed_at', String(64)), Column('remind_at', String(64)),
    CheckConstraint('review_revision >= 0'),
    CheckConstraint("review_state IN ('open','acknowledged','snoozed')"),
    CheckConstraint('sequence > 0', name='px_analytics_event_sequence'))
Index('px_analytics_events_scope', events.c.owner_id, events.c.site_id, events.c.scope_hash, events.c.created_at)


def ensure_sqlite_reviews(engine):
    from sqlalchemy import inspect
    if engine.dialect.name != 'sqlite':
        return
    with engine.begin() as tx:
        columns = {c['name'] for c in inspect(tx).get_columns(events.name)}
        for name, definition in (
            ('review_revision', 'INTEGER NOT NULL DEFAULT 0 CHECK (review_revision >= 0)'),
            ('review_state', "VARCHAR(16) NOT NULL DEFAULT 'open' CHECK (review_state IN ('open','acknowledged','snoozed'))"),
            ('reviewed_at', 'VARCHAR(64)'), ('remind_at', 'VARCHAR(64)'),
        ):
            if name not in columns:
                tx.exec_driver_sql(f'ALTER TABLE px_analytics_events ADD COLUMN {name} {definition}')

handoffs = Table('px_analytics_handoffs', metadata,
    Column('event_id', String(64), ForeignKey('px_analytics_events.id', ondelete='CASCADE'), primary_key=True),
    Column('state', String(20), nullable=False), Column('attempt', Integer, nullable=False),
    Column('updated_at', String(64), nullable=False),
    CheckConstraint("state IN ('sending','accepted','retry_required')"), CheckConstraint('attempt > 0'))
