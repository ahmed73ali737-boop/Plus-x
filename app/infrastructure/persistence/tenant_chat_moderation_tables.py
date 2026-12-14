"""Additive moderation records; original private messages and files stay intact."""
from sqlalchemy import Table, Column, String, Integer, Text, Boolean, ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Index
from app.infrastructure.persistence.tables import metadata

reports = Table('px_tenant_chat_reports', metadata,
    Column('id', String(64), primary_key=True), Column('tenant_id', String(64), nullable=False),
    Column('room_id', String(64), nullable=False), Column('message_id', String(64), nullable=False),
    Column('reporter_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('reporter_stamp', String(64), nullable=False), Column('author_id', String(64), nullable=False),
    Column('body_snapshot', Text, nullable=False), Column('message_created_at', String(64), nullable=False),
    Column('reason_code', String(32), nullable=False), Column('reason', Text, nullable=False),
    Column('consent_version', String(64), nullable=False), Column('consented_at', String(64), nullable=False),
    Column('created_at', String(64), nullable=False), Column('request_key', String(96), nullable=False),
    Column('request_hash', String(64), nullable=False), Column('state', String(16), nullable=False, server_default='pending'),
    Column('revision', Integer, nullable=False, server_default='1'),
    Column('decision_reason_code', String(32)), Column('decision_reason', Text), Column('decided_at', String(64)),
    Column('decided_by', String(64)), Column('appeal_reason', Text), Column('appealed_at', String(64)),
    ForeignKeyConstraint(['tenant_id', 'room_id'], ['px_tenant_chat_rooms.tenant_id', 'px_tenant_chat_rooms.id']),
    ForeignKeyConstraint(['tenant_id', 'message_id'], ['px_tenant_chat_messages.tenant_id', 'px_tenant_chat_messages.id']),
    UniqueConstraint('tenant_id', 'id'), UniqueConstraint('tenant_id', 'reporter_id', 'request_key'),
    UniqueConstraint('tenant_id', 'message_id', 'reporter_id', 'reporter_stamp'),
    CheckConstraint("state IN ('pending','hidden','appealed','dismissed','restored')"), CheckConstraint('revision > 0'))

visibility = Table('px_tenant_chat_visibility', metadata,
    Column('tenant_id', String(64), primary_key=True), Column('message_id', String(64), primary_key=True),
    Column('room_id', String(64), nullable=False), Column('report_id', String(64), nullable=False),
    Column('hidden', Boolean, nullable=False), Column('revision', Integer, nullable=False),
    Column('changed_at', String(64), nullable=False),
    ForeignKeyConstraint(['tenant_id', 'message_id'], ['px_tenant_chat_messages.tenant_id', 'px_tenant_chat_messages.id']),
    ForeignKeyConstraint(['tenant_id', 'room_id'], ['px_tenant_chat_rooms.tenant_id', 'px_tenant_chat_rooms.id']),
    ForeignKeyConstraint(['tenant_id', 'report_id'], ['px_tenant_chat_reports.tenant_id', 'px_tenant_chat_reports.id']),
    CheckConstraint('revision > 0'))

room_revisions = Table('px_tenant_chat_moderation_rooms', metadata,
    Column('tenant_id', String(64), primary_key=True), Column('room_id', String(64), primary_key=True),
    Column('revision', Integer, nullable=False),
    ForeignKeyConstraint(['tenant_id', 'room_id'], ['px_tenant_chat_rooms.tenant_id', 'px_tenant_chat_rooms.id']),
    CheckConstraint('revision > 0'))

actions = Table('px_tenant_chat_moderation_actions', metadata,
    Column('id', String(64), primary_key=True), Column('tenant_id', String(64), nullable=False),
    Column('room_id', String(64), nullable=False), Column('message_id', String(64), nullable=False),
    Column('report_id', String(64), nullable=False), Column('actor_id', String(64), nullable=False),
    Column('action', String(16), nullable=False), Column('reason_code', String(32), nullable=False),
    Column('reason', Text, nullable=False), Column('created_at', String(64), nullable=False),
    Column('request_key', String(96), nullable=False), Column('request_hash', String(64), nullable=False),
    Column('result_state', String(16), nullable=False), Column('result_revision', Integer, nullable=False),
    Column('result_visibility_revision', Integer, nullable=False), Column('result_hidden', Boolean, nullable=False),
    Column('room_revision', Integer),
    ForeignKeyConstraint(['tenant_id', 'report_id'], ['px_tenant_chat_reports.tenant_id', 'px_tenant_chat_reports.id']),
    ForeignKeyConstraint(['tenant_id', 'message_id'], ['px_tenant_chat_messages.tenant_id', 'px_tenant_chat_messages.id']),
    ForeignKeyConstraint(['tenant_id', 'room_id'], ['px_tenant_chat_rooms.tenant_id', 'px_tenant_chat_rooms.id']),
    UniqueConstraint('tenant_id', 'actor_id', 'request_key'), UniqueConstraint('tenant_id', 'room_id', 'room_revision'),
    CheckConstraint("action IN ('hide','dismiss','restore','uphold','appeal')"))

Index('px_chat_reports_queue', reports.c.tenant_id, reports.c.state, reports.c.created_at, reports.c.id)
Index('px_chat_moderation_changes', actions.c.tenant_id, actions.c.room_id, actions.c.room_revision)

# Initial report consent and all old snapshots/actions stay immutable. These
# additive receipts record explicit changes to future disclosure authority.
consents = Table('px_tenant_chat_moderation_consents', metadata,
    Column('id', String(64), primary_key=True), Column('tenant_id', String(64), nullable=False),
    Column('report_id', String(64), nullable=False), Column('kind', String(16), nullable=False),
    Column('appeal_revision', Integer, nullable=False, server_default='0'),
    Column('actor_id', String(64), nullable=False), Column('actor_stamp', String(64), nullable=False),
    Column('version', String(64), nullable=False), Column('created_at', String(64), nullable=False),
    Column('request_key', String(96), nullable=False), Column('request_hash', String(64), nullable=False),
    Column('result_revision', Integer, nullable=False),
    ForeignKeyConstraint(['tenant_id', 'report_id'], ['px_tenant_chat_reports.tenant_id', 'px_tenant_chat_reports.id']),
    UniqueConstraint('tenant_id', 'actor_id', 'request_key'), UniqueConstraint('tenant_id', 'report_id', 'result_revision'),
    CheckConstraint("kind IN ('report','appeal')"),
    CheckConstraint("version IN ('reported-message-v1','reported-message-v2')"),
    CheckConstraint("(kind = 'report' AND appeal_revision = 0) OR (kind = 'appeal' AND appeal_revision > 0)"),
    CheckConstraint('result_revision > 0'))

reviewer_grants = Table('px_tenant_chat_reviewer_grants', metadata,
    Column('id', String(64), primary_key=True), Column('tenant_id', String(64), nullable=False),
    Column('report_id', String(64), nullable=False), Column('scope', String(16), nullable=False),
    Column('reviewer_id', String(64), nullable=False), Column('reviewer_stamp', String(64), nullable=False),
    Column('granted_by', String(64), nullable=False), Column('grantor_stamp', String(64), nullable=False),
    Column('owner_revision', Integer, nullable=False), Column('consent_revision', Integer, nullable=False),
    Column('appeal_revision', Integer, nullable=False, server_default='0'),
    Column('appeal_consent_revision', Integer, nullable=False, server_default='0'),
    Column('created_at', String(64), nullable=False), Column('expires_at', String(64), nullable=False),
    Column('request_key', String(96), nullable=False), Column('request_hash', String(64), nullable=False),
    Column('result_revision', Integer, nullable=False),
    Column('revoked_at', String(64)), Column('revoked_by', String(64)), Column('revoked_by_stamp', String(64)),
    Column('revoked_owner_revision', Integer), Column('revoke_request_key', String(96)),
    Column('revoke_request_hash', String(64)), Column('revoke_result_revision', Integer),
    ForeignKeyConstraint(['tenant_id', 'report_id'], ['px_tenant_chat_reports.tenant_id', 'px_tenant_chat_reports.id']),
    UniqueConstraint('tenant_id', 'id'), UniqueConstraint('tenant_id', 'granted_by', 'request_key'),
    UniqueConstraint('tenant_id', 'revoked_by', 'revoke_request_key'),
    CheckConstraint("scope IN ('report','appeal')"), CheckConstraint('owner_revision > 0'),
    CheckConstraint('consent_revision > 0'), CheckConstraint('result_revision > 0'),
    CheckConstraint('expires_at > created_at'),
    CheckConstraint("(scope = 'report' AND appeal_revision = 0 AND appeal_consent_revision = 0) OR "
                    "(scope = 'appeal' AND appeal_revision > 0 AND appeal_consent_revision > 0)"))

action_access = Table('px_tenant_chat_moderation_action_access', metadata,
    Column('action_id', String(64), ForeignKey('px_tenant_chat_moderation_actions.id'), primary_key=True),
    Column('tenant_id', String(64), nullable=False), Column('actor_stamp', String(64), nullable=False),
    Column('actor_role', String(16), nullable=False), Column('owner_revision', Integer, nullable=False),
    Column('grant_id', String(64)), Column('consent_revision', Integer, nullable=False),
    Column('appeal_revision', Integer, nullable=False, server_default='0'),
    Column('reviewer_shared', Boolean, nullable=False, server_default='false'),
    ForeignKeyConstraint(['tenant_id', 'grant_id'], ['px_tenant_chat_reviewer_grants.tenant_id', 'px_tenant_chat_reviewer_grants.id']),
    CheckConstraint("actor_role IN ('owner','reviewer','author')"),
    CheckConstraint('owner_revision > 0'), CheckConstraint('consent_revision > 0'), CheckConstraint('appeal_revision >= 0'))

Index('px_chat_moderation_consent_latest', consents.c.tenant_id, consents.c.report_id,
      consents.c.kind, consents.c.appeal_revision, consents.c.result_revision)
Index('px_chat_reviewer_queue', reviewer_grants.c.tenant_id, reviewer_grants.c.reviewer_id,
      reviewer_grants.c.expires_at, reviewer_grants.c.report_id)
Index('px_chat_report_grants', reviewer_grants.c.tenant_id, reviewer_grants.c.report_id, reviewer_grants.c.created_at)
