"""Additive recovery cases and immutable attestation/action receipts."""
from sqlalchemy import Table, Column, String, Integer, JSON, ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Index
from app.infrastructure.persistence.tables import metadata

cases = Table('px_tenant_owner_recovery_cases', metadata,
    Column('id', String(64), primary_key=True), Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('requester_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('successor_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('owner_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('requester_stamp', String(64), nullable=False), Column('successor_stamp', String(64), nullable=False),
    Column('owner_stamp', String(64), nullable=False), Column('requester_identity', String(64), nullable=False),
    Column('successor_identity', String(64), nullable=False), Column('owner_identity', String(64), nullable=False),
    Column('owner_revision', Integer, nullable=False), Column('state_revision', Integer, nullable=False),
    Column('closure_revision', Integer, nullable=False), Column('reason_code', String(32), nullable=False),
    Column('claim_reference', String(160), nullable=False), Column('state', String(24), nullable=False),
    Column('revision', Integer, nullable=False), Column('active_slot', String(8)),
    Column('request_key', String(80), nullable=False), Column('request_hash', String(64), nullable=False),
    Column('created_at', String(64), nullable=False), Column('updated_at', String(64), nullable=False),
    Column('expires_at', String(64), nullable=False), Column('accepted_at', String(64)),
    Column('evidence_id', String(64)), Column('approval_id', String(64)), Column('notice_id', String(64)),
    Column('window_id', String(64)), Column('owner_ack_at', String(64)), Column('owner_ack_approval_id', String(64)),
    Column('objection_started_at', String(64)), Column('objection_until', String(64)),
    Column('objected_at', String(64)), Column('objection_code', String(32)),
    Column('closed_at', String(64)), Column('applied_at', String(64)), Column('applied_by', String(64)),
    Column('applied_owner_revision', Integer), Column('owner_request_notice_id', String(64)),
    Column('owner_approved_notice_id', String(64)), Column('owner_window_notice_id', String(64)),
    UniqueConstraint('tenant_id', 'id'), UniqueConstraint('tenant_id', 'requester_id', 'request_key'),
    UniqueConstraint('tenant_id', 'active_slot'), CheckConstraint('owner_id <> successor_id'),
    CheckConstraint('owner_id <> requester_id'), CheckConstraint('revision > 0'),
    CheckConstraint('owner_revision > 0'), CheckConstraint('state_revision > 0'), CheckConstraint('closure_revision >= 0'),
    CheckConstraint('expires_at > created_at'),
    CheckConstraint("state IN ('collecting','notice_pending','objection_window','objected','cancelled','rejected','expired','invalidated','applied','applied_disputed')"),
    CheckConstraint("(state IN ('collecting','notice_pending','objection_window') AND active_slot = 'active') OR "
                    "(state NOT IN ('collecting','notice_pending','objection_window') AND active_slot IS NULL)"))

attestations = Table('px_tenant_owner_recovery_attestations', metadata,
    Column('id', String(64), primary_key=True), Column('tenant_id', String(64), nullable=False),
    Column('case_id', String(64), nullable=False), Column('kind', String(16), nullable=False),
    Column('actor_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('actor_identity', String(64), nullable=False), Column('created_at', String(64), nullable=False),
    Column('result_revision', Integer, nullable=False), Column('value', JSON, nullable=False),
    Column('digest', String(64), nullable=False),
    ForeignKeyConstraint(['tenant_id', 'case_id'], ['px_tenant_owner_recovery_cases.tenant_id', 'px_tenant_owner_recovery_cases.id']),
    UniqueConstraint('tenant_id', 'id'), UniqueConstraint('tenant_id', 'case_id', 'result_revision'),
    CheckConstraint("kind IN ('evidence','notice')"), CheckConstraint('result_revision > 0'))

actions = Table('px_tenant_owner_recovery_actions', metadata,
    Column('id', String(64), primary_key=True), Column('tenant_id', String(64), nullable=False),
    Column('case_id', String(64), nullable=False), Column('actor_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('actor_identity', String(64), nullable=False), Column('actor_member_stamp', String(64)),
    Column('action', String(24), nullable=False), Column('created_at', String(64), nullable=False),
    Column('request_key', String(80), nullable=False), Column('request_hash', String(64), nullable=False),
    Column('result_revision', Integer, nullable=False), Column('result_state', String(24), nullable=False),
    Column('details', JSON, nullable=False),
    ForeignKeyConstraint(['tenant_id', 'case_id'], ['px_tenant_owner_recovery_cases.tenant_id', 'px_tenant_owner_recovery_cases.id']),
    UniqueConstraint('tenant_id', 'actor_id', 'request_key'), UniqueConstraint('tenant_id', 'case_id', 'result_revision'),
    CheckConstraint("action IN ('create','accept','evidence','approve','reject','notice','acknowledge','open_window','object','cancel','expire','invalidate','apply')"),
    CheckConstraint('result_revision > 0'))

Index('px_owner_recovery_queue', cases.c.state, cases.c.created_at, cases.c.id)
Index('px_owner_recovery_tenant', cases.c.tenant_id, cases.c.created_at, cases.c.id)
Index('px_owner_recovery_objection', cases.c.tenant_id, cases.c.owner_revision, cases.c.objected_at)
Index('px_owner_recovery_history', actions.c.tenant_id, actions.c.case_id, actions.c.result_revision)
