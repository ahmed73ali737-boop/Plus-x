"""Version-pinned tenant records, monotonic counters and immutable command evidence."""
from sqlalchemy import (BigInteger, CheckConstraint, Column, ForeignKey, ForeignKeyConstraint,
                        Index, Integer, JSON, String, Table, Text, UniqueConstraint)
from app.infrastructure.persistence.tables import metadata

counters = Table('px_metadata_record_counters', metadata,
    Column('tenant_id', String(64), primary_key=True),
    Column('definition_id', String(64), primary_key=True),
    Column('last_number', BigInteger, nullable=False),
    ForeignKeyConstraint(['tenant_id', 'definition_id'], ['px_metadata_definitions.tenant_id', 'px_metadata_definitions.id']),
    CheckConstraint('last_number >= 0', name='px_metadata_counter_positive'))

records = Table('px_metadata_records', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('definition_id', String(64), nullable=False),
    Column('definition_version', Integer, nullable=False),
    Column('number', BigInteger, nullable=False),
    Column('title', String(200), nullable=False),
    Column('values', JSON, nullable=False),
    Column('state', String(64), nullable=False),
    Column('revision', Integer, nullable=False),
    Column('creator_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('assignee_id', String(64), ForeignKey('px_users.id')),
    Column('contributors', JSON, nullable=False),
    Column('archived', Integer, nullable=False),
    Column('pending_id', String(64)),
    Column('created_at', String(64), nullable=False),
    Column('updated_at', String(64), nullable=False),
    UniqueConstraint('tenant_id', 'id', name='px_metadata_record_scope'),
    UniqueConstraint('tenant_id', 'definition_id', 'number', name='px_metadata_record_number'),
    ForeignKeyConstraint(['tenant_id', 'definition_id', 'definition_version'],
        ['px_metadata_definition_versions.tenant_id', 'px_metadata_definition_versions.definition_id',
         'px_metadata_definition_versions.version'], name='px_metadata_record_schema_version'),
    CheckConstraint('number > 0 AND revision > 0 AND definition_version > 0', name='px_metadata_record_positive'),
    CheckConstraint('archived IN (0,1)', name='px_metadata_record_archive'))
Index('px_metadata_record_listing', records.c.tenant_id, records.c.definition_id, records.c.state, records.c.created_at)
Index('px_metadata_record_creator', records.c.tenant_id, records.c.creator_id, records.c.id)
Index('px_metadata_record_assignee', records.c.tenant_id, records.c.assignee_id, records.c.id)

events = Table('px_metadata_record_events', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), nullable=False),
    Column('record_id', String(64), nullable=False),
    Column('revision', Integer, nullable=False),
    Column('kind', String(24), nullable=False),
    Column('actor_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('at', String(64), nullable=False),
    Column('text', Text, nullable=False),
    Column('from_state', String(64)),
    Column('to_state', String(64)),
    UniqueConstraint('tenant_id', 'record_id', 'revision', name='px_metadata_record_event_revision'),
    ForeignKeyConstraint(['tenant_id', 'record_id'], ['px_metadata_records.tenant_id', 'px_metadata_records.id']),
    CheckConstraint('revision > 0', name='px_metadata_event_positive'))
Index('px_metadata_record_history', events.c.tenant_id, events.c.record_id, events.c.revision)

pending = Table('px_metadata_record_pending', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), nullable=False),
    Column('record_id', String(64), nullable=False),
    Column('record_revision', Integer, nullable=False),
    Column('definition_revision', Integer, nullable=False),
    Column('live_version', Integer, nullable=False),
    Column('schema_hash', String(64), nullable=False),
    Column('record_hash', String(64), nullable=False),
    Column('transition_key', String(64), nullable=False),
    Column('transition_hash', String(64), nullable=False),
    Column('transition_payload', JSON, nullable=False),
    Column('proposer_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('reviewer_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('proposer_authority', String(64), nullable=False),
    Column('reviewer_authority', String(64), nullable=False),
    Column('status', String(20), nullable=False),
    Column('reason', Text, nullable=False),
    Column('created_at', String(64), nullable=False),
    Column('expires_at', String(64), nullable=False),
    Column('decided_at', String(64)),
    Column('decided_by', String(64), ForeignKey('px_users.id')),
    Column('decision_reason', Text),
    ForeignKeyConstraint(['tenant_id', 'record_id'], ['px_metadata_records.tenant_id', 'px_metadata_records.id']),
    CheckConstraint("status IN ('pending','approved','rejected','cancelled','expired','invalidated')",
                    name='px_metadata_pending_status'),
    CheckConstraint('record_revision > 0 AND definition_revision > 0 AND live_version > 0',
                    name='px_metadata_pending_positive'))
Index('px_metadata_pending_record', pending.c.tenant_id, pending.c.record_id, pending.c.status)
Index('px_metadata_pending_one', pending.c.tenant_id, pending.c.record_id, unique=True,
      sqlite_where=pending.c.status == 'pending', postgresql_where=pending.c.status == 'pending')
Index('px_metadata_pending_reviewer', pending.c.tenant_id, pending.c.reviewer_id, pending.c.status)

receipts = Table('px_metadata_record_receipts', metadata,
    Column('tenant_id', String(64), primary_key=True),
    Column('actor_id', String(64), ForeignKey('px_users.id'), primary_key=True),
    Column('request_key', String(96), primary_key=True),
    Column('membership_stamp', String(128), nullable=False),
    Column('authority_fingerprint', String(64), nullable=False),
    Column('record_id', String(64), nullable=False),
    Column('action', String(24), nullable=False),
    Column('fingerprint', String(64), nullable=False),
    Column('result', JSON, nullable=False),
    Column('created_at', String(64), nullable=False),
    ForeignKeyConstraint(['tenant_id', 'record_id'], ['px_metadata_records.tenant_id', 'px_metadata_records.id']))
