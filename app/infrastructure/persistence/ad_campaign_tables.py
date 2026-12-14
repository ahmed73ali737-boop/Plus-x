"""Campaign bindings, immutable review material and replay/audit records."""
from sqlalchemy import (CheckConstraint, Column, ForeignKey, ForeignKeyConstraint, Index,
                        Integer, JSON, String, Table, UniqueConstraint)

from app.infrastructure.persistence.tables import metadata

campaigns = Table('px_ad_campaigns', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('site_id', String(64), ForeignKey('px_sites.id'), nullable=False),
    Column('record_code', String(64), nullable=False),
    Column('name', String(160), nullable=False),
    Column('state', String(20), nullable=False),
    Column('revision', Integer, nullable=False),
    Column('draft', JSON, nullable=False),
    Column('contributors', JSON, nullable=False),
    Column('created_by', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('created_at', String(64), nullable=False),
    Column('updated_at', String(64), nullable=False),
    Column('submitted_revision', Integer),
    Column('approved_revision', Integer),
    Column('reason_code', String(32), nullable=False),
    UniqueConstraint('site_id', 'record_code', name='px_ad_campaign_binding'),
    UniqueConstraint('tenant_id', 'site_id', 'id', name='px_ad_campaign_scope'),
    CheckConstraint("state IN ('draft','submitted','rejected','approved','scheduled','paused','revoked','ended','archived')",
                    name='px_ad_campaign_state'),
    CheckConstraint('revision > 0', name='px_ad_campaign_revision'),
    CheckConstraint('submitted_revision IS NULL OR submitted_revision <= revision', name='px_ad_campaign_submit_revision'),
    CheckConstraint('approved_revision IS NULL OR approved_revision <= revision', name='px_ad_campaign_approve_revision'))
Index('px_ad_campaign_queue', campaigns.c.tenant_id, campaigns.c.site_id, campaigns.c.state, campaigns.c.id)

snapshots = Table('px_ad_campaign_snapshots', metadata,
    Column('campaign_id', String(64), ForeignKey('px_ad_campaigns.id'), primary_key=True),
    Column('revision', Integer, primary_key=True),
    Column('payload', JSON, nullable=False),
    Column('snapshot_hash', String(64), nullable=False),
    Column('created_at', String(64), nullable=False),
    CheckConstraint('revision > 0', name='px_ad_snapshot_revision'))

approvals = Table('px_ad_campaign_approvals', metadata,
    Column('campaign_id', String(64), primary_key=True),
    Column('revision', Integer, primary_key=True),
    Column('approved_by', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('authority', JSON, nullable=False),
    Column('snapshot_hash', String(64), nullable=False),
    Column('approved_at', String(64), nullable=False),
    ForeignKeyConstraint(['campaign_id', 'revision'], ['px_ad_campaign_snapshots.campaign_id', 'px_ad_campaign_snapshots.revision'],
                         name='px_ad_approval_snapshot'))

receipts = Table('px_ad_campaign_receipts', metadata,
    Column('tenant_id', String(64), primary_key=True),
    Column('site_id', String(64), primary_key=True),
    Column('user_id', String(64), ForeignKey('px_users.id'), primary_key=True),
    Column('membership_stamp', String(64), primary_key=True),
    Column('request_key', String(96), primary_key=True),
    Column('campaign_id', String(64), nullable=False),
    Column('fingerprint', String(64), nullable=False),
    Column('action', String(20), nullable=False),
    Column('result', JSON, nullable=False),
    Column('created_at', String(64), nullable=False),
    ForeignKeyConstraint(['tenant_id', 'site_id', 'campaign_id'],
                         ['px_ad_campaigns.tenant_id', 'px_ad_campaigns.site_id', 'px_ad_campaigns.id'],
                         name='px_ad_receipt_scope'))

events = Table('px_ad_campaign_events', metadata,
    Column('campaign_id', String(64), ForeignKey('px_ad_campaigns.id'), primary_key=True),
    Column('revision', Integer, primary_key=True),
    Column('actor_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('action', String(20), nullable=False),
    Column('from_state', String(20)),
    Column('to_state', String(20), nullable=False),
    Column('reason_code', String(32), nullable=False),
    Column('snapshot_revision', Integer),
    Column('snapshot_hash', String(64)),
    Column('created_at', String(64), nullable=False),
    CheckConstraint('revision > 0', name='px_ad_event_revision'))
