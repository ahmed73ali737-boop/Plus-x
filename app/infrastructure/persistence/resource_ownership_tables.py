"""Explicit resource ownership and atomic cutover receipt; never infer an owner."""
from sqlalchemy import Column, ForeignKey, String, Table, CheckConstraint
from app.infrastructure.persistence.tables import metadata

resource_ownerships = Table('px_resource_ownerships', metadata,
    Column('kind', String(16), primary_key=True),
    Column('resource_id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    CheckConstraint("kind IN ('event','agency','organization')", name='px_resource_kind'))
resource_cutover = Table('px_resource_cutover', metadata,
    Column('id', String(16), primary_key=True),
    Column('snapshot_plan_sha256', String(64), nullable=False),
    Column('plan_sha256', String(64), nullable=False),
    Column('applied_at', String(64), nullable=False),
    CheckConstraint("id = 'active'", name='px_resource_cutover_singleton'))
