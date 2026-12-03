"""Reversible closure and explicitly chosen retention horizon; never an erase grant."""
from sqlalchemy import Column, ForeignKey, Integer, String, Table, CheckConstraint
from app.infrastructure.persistence.tables import metadata

closures=Table('px_tenant_closures',metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('revision',Integer,nullable=False),
    Column('closed_at',String(64)),Column('retain_until',String(64)),
    Column('retention_days',Integer),Column('legal_hold',Integer,nullable=False,server_default='0'),
    CheckConstraint('revision > 0',name='px_closure_revision'),
    CheckConstraint('legal_hold IN (0,1)',name='px_closure_hold'),
    CheckConstraint('retention_days IS NULL OR retention_days BETWEEN 1 AND 36500',name='px_closure_days'))
