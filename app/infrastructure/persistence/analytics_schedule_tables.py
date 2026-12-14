"""One optional explicit-consent schedule per actor-owned local analytics rule."""
from sqlalchemy import CheckConstraint, Column, ForeignKey, Index, Integer, String, Table
from app.infrastructure.persistence.tables import metadata

schedules = Table('px_analytics_schedules', metadata,
    Column('rule_id', String(64), ForeignKey('px_analytics_rules.id', ondelete='CASCADE'), primary_key=True),
    Column('owner_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('site_id', String(64), ForeignKey('px_sites.id'), nullable=False),
    Column('tenant_id', String(64)), Column('scope_hash', String(64), nullable=False),
    Column('definition_hash', String(64), nullable=False), Column('credential_hash', String(64), nullable=False),
    Column('revision', Integer, nullable=False), Column('state', String(20), nullable=False),
    Column('interval_minutes', Integer, nullable=False), Column('consent_version', Integer, nullable=False),
    Column('consented_at', String(64), nullable=False), Column('consented_rule_revision', Integer, nullable=False),
    Column('updated_at', String(64), nullable=False), Column('next_due_at', String(64)),
    Column('last_due_at', String(64)), Column('last_attempted_at', String(64)), Column('last_evaluated_at', String(64)),
    Column('last_outcome', String(40)), Column('last_error_code', String(64)),
    Column('skipped_intervals', Integer, nullable=False, server_default='0'),
    Column('request_key', String(64), nullable=False), Column('request_hash', String(64), nullable=False),
    CheckConstraint('revision > 0 AND consented_rule_revision > 0', name='px_analytics_schedule_revisions'),
    CheckConstraint('interval_minutes BETWEEN 15 AND 10080', name='px_analytics_schedule_interval'),
    CheckConstraint('consent_version = 1', name='px_analytics_schedule_consent'),
    CheckConstraint("state IN ('active','paused','cancelled','blocked','error')", name='px_analytics_schedule_state'),
    CheckConstraint("(state = 'active' AND next_due_at IS NOT NULL) OR (state <> 'active' AND next_due_at IS NULL)", name='px_analytics_schedule_due'),
    CheckConstraint('skipped_intervals >= 0', name='px_analytics_schedule_skipped'))
Index('px_analytics_schedules_due', schedules.c.state, schedules.c.next_due_at, schedules.c.rule_id)
Index('px_analytics_schedules_owner', schedules.c.owner_id, schedules.c.site_id)
