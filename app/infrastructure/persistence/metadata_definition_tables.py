"""Definitions, immutable publications and durable independent-review receipts."""
from sqlalchemy import CheckConstraint, Column, ForeignKey, ForeignKeyConstraint, Index, Integer, JSON, String, Table, Text, UniqueConstraint
from app.infrastructure.persistence.tables import metadata

definitions = Table('px_metadata_definitions', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('code', String(64), nullable=False), Column('family', String(16), nullable=False),
    Column('revision', Integer, nullable=False), Column('status', String(16), nullable=False),
    Column('published_version', Integer), Column('draft_schema', JSON, nullable=False), Column('published_schema', JSON),
    Column('contributors', JSON, nullable=False), Column('created_by', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('created_at', String(64), nullable=False), Column('updated_at', String(64), nullable=False),
    Column('archived_at', String(64)), Column('archive_reason', Text),
    Column('review_id', String(64)), Column('reviewer_id', String(64)), Column('submitted_by', String(64)),
    Column('submitted_revision', Integer), Column('submitted_at', String(64)),
    Column('submitted_scope', String(64)), Column('reviewer_scope', String(64)),
    UniqueConstraint('tenant_id', 'id', name='px_metadata_definition_tenant_id'),
    UniqueConstraint('tenant_id', 'code', name='px_metadata_definition_code'),
    CheckConstraint('revision > 0 AND revision <= 2147483647', name='px_metadata_definition_revision'),
    CheckConstraint('published_version IS NULL OR published_version > 0', name='px_metadata_definition_version'),
    CheckConstraint("status IN ('draft','submitted','published','rejected','archived')", name='px_metadata_definition_status'),
    CheckConstraint("family IN ('party','product','request','order','operation','asset','document','custom')", name='px_metadata_definition_family'))
Index('px_metadata_definitions_tenant', definitions.c.tenant_id, definitions.c.code)

reviews = Table('px_metadata_definition_reviews', metadata,
    Column('id', String(64), primary_key=True), Column('tenant_id', String(64), nullable=False),
    Column('definition_id', String(64), nullable=False), Column('submitted_revision', Integer, nullable=False),
    Column('schema', JSON, nullable=False), Column('hash', String(64), nullable=False), Column('contributors', JSON, nullable=False),
    Column('contributor_authorities', JSON, nullable=False),
    Column('submitted_by', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('reviewer_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('submitted_scope', String(64), nullable=False), Column('reviewer_scope', String(64), nullable=False),
    Column('created_at', String(64), nullable=False), Column('status', String(16), nullable=False),
    Column('decided_by', String(64), ForeignKey('px_users.id')), Column('decided_at', String(64)),
    Column('reason', Text), Column('published_version', Integer),
    ForeignKeyConstraint(['tenant_id', 'definition_id'], ['px_metadata_definitions.tenant_id', 'px_metadata_definitions.id']),
    UniqueConstraint('tenant_id', 'definition_id', 'submitted_revision', name='px_metadata_review_submission'),
    UniqueConstraint('tenant_id', 'definition_id', 'id', name='px_metadata_review_tenant_id'),
    CheckConstraint('submitted_revision > 0', name='px_metadata_review_revision'),
    CheckConstraint('submitted_by <> reviewer_id', name='px_metadata_review_independent'),
    CheckConstraint("status IN ('pending','approved','rejected','withdrawn')", name='px_metadata_review_status'))
Index('px_metadata_definition_reviews_target', reviews.c.tenant_id, reviews.c.reviewer_id, reviews.c.status)

versions = Table('px_metadata_definition_versions', metadata,
    Column('tenant_id', String(64), primary_key=True), Column('definition_id', String(64), primary_key=True),
    Column('version', Integer, primary_key=True), Column('schema', JSON, nullable=False), Column('hash', String(64), nullable=False),
    Column('created_at', String(64), nullable=False), Column('created_by', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('submitted_by', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('approved_by', String(64), ForeignKey('px_users.id'), nullable=False), Column('review_id', String(64), nullable=False),
    Column('contributors', JSON, nullable=False), Column('author_receipt', JSON, nullable=False), Column('approver_receipt', JSON, nullable=False),
    ForeignKeyConstraint(['tenant_id', 'definition_id'], ['px_metadata_definitions.tenant_id', 'px_metadata_definitions.id']),
    ForeignKeyConstraint(['tenant_id', 'definition_id', 'review_id'],
                         ['px_metadata_definition_reviews.tenant_id', 'px_metadata_definition_reviews.definition_id', 'px_metadata_definition_reviews.id']),
    CheckConstraint('version > 0', name='px_metadata_published_version'),
    CheckConstraint('approved_by <> created_by AND approved_by <> submitted_by', name='px_metadata_version_independent'))

receipts = Table('px_metadata_definition_receipts', metadata,
    Column('tenant_id', String(64), primary_key=True), Column('actor_id', String(64), ForeignKey('px_users.id'), primary_key=True),
    Column('request_key', String(80), primary_key=True), Column('request_hash', String(64), nullable=False),
    Column('scope_fingerprint', String(64), nullable=False), Column('action', String(32), nullable=False),
    Column('definition_id', String(64), nullable=False), Column('revision', Integer, nullable=False),
    Column('version', Integer), Column('review_id', String(64)), Column('reason', Text), Column('created_at', String(64), nullable=False),
    ForeignKeyConstraint(['tenant_id', 'definition_id'], ['px_metadata_definitions.tenant_id', 'px_metadata_definitions.id']),
    CheckConstraint('revision > 0', name='px_metadata_definition_receipt_revision'))

