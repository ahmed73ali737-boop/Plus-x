"""Explicit tenant registrations and in-flight private export byte reservations.

The byte ledger is a companion to the unchanged historical usage table. This
avoids rewriting an existing CHECK constraint or backfilling invented usage.
"""
from sqlalchemy import Table, Column, String, BigInteger, JSON, ForeignKey, ForeignKeyConstraint, CheckConstraint, Index
from app.infrastructure.persistence.tables import metadata

media = Table('px_registered_public_media', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('sha256', String(64), primary_key=True),
    Column('asset_name', String(72), nullable=False),
    Column('size_bytes', BigInteger, nullable=False),
    Column('media_type', String(8), nullable=False),
    Column('created_by', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('created_at', String(64), nullable=False),
    CheckConstraint('size_bytes > 0 AND size_bytes <= 4194304', name='px_registered_media_size'),
    CheckConstraint("media_type IN ('image','video')", name='px_registered_media_type'))

media_sites = Table('px_registered_media_sites', metadata,
    Column('tenant_id', String(64), primary_key=True),
    Column('sha256', String(64), primary_key=True),
    Column('site_id', String(64), ForeignKey('px_sites.id'), primary_key=True),
    Column('created_by', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('created_at', String(64), nullable=False),
    ForeignKeyConstraint(['tenant_id','sha256'], ['px_registered_public_media.tenant_id','px_registered_public_media.sha256'], name='px_media_site_registration'))
Index('px_registered_media_site', media_sites.c.site_id, media_sites.c.tenant_id)

media_receipts = Table('px_registered_media_receipts', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('site_id', String(64), ForeignKey('px_sites.id'), primary_key=True),
    Column('user_id', String(64), ForeignKey('px_users.id'), primary_key=True),
    Column('membership_stamp', String(64), primary_key=True),
    Column('request_key', String(96), primary_key=True),
    Column('fingerprint', String(64), nullable=False),
    Column('result', JSON, nullable=False),
    Column('created_at', String(64), nullable=False))

export_bytes = Table('px_tenant_export_byte_usage', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('metric', String(32), primary_key=True),
    Column('operation_key', String(64), primary_key=True),
    Column('period_key', String(64), primary_key=True),
    Column('amount', BigInteger, nullable=False),
    Column('state', String(16), nullable=False),
    Column('created_at', String(64), nullable=False),
    Column('updated_at', String(64), nullable=False),
    Column('snapshot', JSON, nullable=False),
    CheckConstraint("metric = 'export_bytes'", name='px_export_byte_metric'),
    CheckConstraint("state IN ('reserved','consumed','released')", name='px_export_byte_state'),
    CheckConstraint('amount > 0 AND amount <= 9007199254740991', name='px_export_byte_amount'))
Index('px_export_byte_period', export_bytes.c.tenant_id, export_bytes.c.period_key, export_bytes.c.state)

storage_reservations = Table('px_registered_storage_reservations', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('export_id', String(64), ForeignKey('px_tenant_audit_exports.id'), primary_key=True),
    Column('size_bytes', BigInteger, nullable=False),
    Column('state', String(16), nullable=False),
    Column('created_at', String(64), nullable=False),
    Column('updated_at', String(64), nullable=False),
    Column('receipt', JSON, nullable=False),
    CheckConstraint('size_bytes > 0 AND size_bytes <= 9007199254740991', name='px_storage_reservation_bytes'),
    CheckConstraint("state IN ('reserved','published','released')", name='px_storage_reservation_state'))
Index('px_registered_storage_pending', storage_reservations.c.tenant_id, storage_reservations.c.state)

download_totals = Table('px_tenant_download_totals', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('source', String(24), primary_key=True),
    Column('day_utc', String(10), primary_key=True),
    Column('bytes_admitted', BigInteger, nullable=False),
    Column('requests', BigInteger, nullable=False))

transfers = Table('px_download_transfers', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('source', String(24), primary_key=True),
    Column('day_utc', String(10), primary_key=True),
    Column('sent_bytes', BigInteger, nullable=False),
    Column('completed', BigInteger, nullable=False),
    Column('interrupted', BigInteger, nullable=False),
    CheckConstraint('sent_bytes >= 0 AND completed >= 0 AND interrupted >= 0'))

download_receipts = Table('px_download_receipts', metadata,
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), primary_key=True),
    Column('id', String(64), primary_key=True),
    Column('source', String(24), nullable=False),
    Column('day_utc', String(10), nullable=False),
    Column('size_bytes', BigInteger, nullable=False),
    Column('proof', String(64), nullable=False),
    Column('expires_at', String(64), nullable=False),
    Column('acknowledged_at', String(64)),
    CheckConstraint("source IN ('chat','audit_export')"), CheckConstraint('size_bytes >= 0'),
    Index('ix_px_download_receipt_day','tenant_id','day_utc','source'))
