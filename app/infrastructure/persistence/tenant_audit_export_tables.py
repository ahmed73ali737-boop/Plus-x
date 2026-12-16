"""Durable audit export jobs; artifact names are server-generated capabilities."""
from sqlalchemy import Table, Column, String, Integer, BigInteger, JSON, ForeignKey, UniqueConstraint, Index, CheckConstraint
from app.infrastructure.persistence.tables import metadata

jobs = Table('px_tenant_audit_exports', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('requester_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('request_key', String(100), nullable=False),
    Column('filters', JSON, nullable=False), Column('ttl_seconds', Integer, nullable=False),
    Column('state', String(16), nullable=False), Column('created_at', String(64), nullable=False),
    Column('expires_at', String(64), nullable=False), Column('attempt', Integer, nullable=False),
    Column('lease_token', String(64)), Column('lease_until', String(64)),
    Column('artifact', String(160)), Column('count', BigInteger), Column('size_bytes', BigInteger),
    Column('sha256', String(64)), Column('error', String(80)),
    UniqueConstraint('tenant_id','requester_id','request_key',name='px_audit_export_request'),
    CheckConstraint("state IN ('queued','running','complete','failed','cancelled','expired')",name='px_audit_export_state'))
Index('px_audit_export_claim',jobs.c.state,jobs.c.lease_until,jobs.c.created_at)
Index('px_audit_export_tenant',jobs.c.tenant_id,jobs.c.created_at)
# A single row locks reservations across tenants, bounding aggregate disk exposure.
quota = Table('px_tenant_audit_export_quota', metadata, Column('id', Integer, primary_key=True))

retention = Table('px_export_retention', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('job_id', String(64), ForeignKey('px_tenant_audit_exports.id'), primary_key=True),
    Column('policy_revision', Integer, nullable=False),
    Column('preserve_until', String(64), nullable=False),
    CheckConstraint('policy_revision > 0'))
Index('px_export_retention_scope', retention.c.tenant_id, retention.c.preserve_until)
