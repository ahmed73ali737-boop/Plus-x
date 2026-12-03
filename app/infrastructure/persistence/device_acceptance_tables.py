"""Operator evidence and secret-free idempotency receipts."""
from sqlalchemy import CheckConstraint, Column, ForeignKey, Integer, JSON, String, Table
from app.infrastructure.persistence.tables import metadata

device_acceptance = Table('px_device_acceptance', metadata,
    Column('device_id', String(64), ForeignKey('px_devices.id'), primary_key=True),
    Column('revision', Integer, nullable=False, default=0, server_default='0'),
    Column('generation', Integer, nullable=False, default=0, server_default='0'),
    Column('evidence', JSON, nullable=True),
    CheckConstraint('revision >= 0', name='px_device_acceptance_revision'),
    CheckConstraint('generation >= 0', name='px_device_acceptance_generation'))
device_operation_requests = Table('px_device_operation_requests', metadata,
    Column('device_id', String(64), ForeignKey('px_devices.id'), primary_key=True),
    Column('request_key', String(80), primary_key=True),
    Column('request_hash', String(64), nullable=False),
    Column('result', JSON, nullable=False))
