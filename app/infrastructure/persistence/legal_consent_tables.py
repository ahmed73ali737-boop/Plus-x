"""Immutable evidence beside submissions; no inferred historical consent."""
from sqlalchemy import Table, Column, String, Integer, Text, JSON, ForeignKey, UniqueConstraint, CheckConstraint, Index
from app.infrastructure.persistence.tables import metadata

receipts = Table('px_legal_consent_receipts', metadata,
    Column('id', String(64), primary_key=True),
    Column('submission_id', String(64), ForeignKey('px_submissions.id'), nullable=False),
    Column('source_site_id', String(64), ForeignKey('px_sites.id'), nullable=False),
    Column('policy_site_id', String(64), ForeignKey('px_sites.id'), nullable=False),
    Column('tenant_id', String(64)),
    Column('content_version', Integer, nullable=False), Column('policy_version', Integer, nullable=False),
    Column('policy_hash', String(64), nullable=False), Column('policy_snapshot', JSON, nullable=False),
    Column('kind', String(16), nullable=False), Column('source', String(16), nullable=False),
    Column('visitor_id', String(64), nullable=False), Column('session_id', String(64), nullable=False),
    Column('language', String(8), nullable=False), Column('received_at', String(64), nullable=False),
    UniqueConstraint('submission_id', 'policy_site_id'),
    CheckConstraint('content_version > 0 AND policy_version > 0'),
    CheckConstraint("kind IN ('survey','poll','feedback','profile','follow')"),
    CheckConstraint("source IN ('web','qr','kiosk')"), CheckConstraint("language IN ('ar','en')"))

Index('px_legal_consent_site_receipt', receipts.c.policy_site_id, receipts.c.received_at, receipts.c.id)
