"""Immutable device enrollment ownership snapshots (separate from telemetry)."""
from sqlalchemy import Column, ForeignKey, String, Table
from app.infrastructure.persistence.tables import metadata

device_tenant_bindings = Table('px_device_tenant_bindings', metadata,
    Column('device_id', String(64), ForeignKey('px_devices.id'), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id')),
    Column('event_id', String(64)))
