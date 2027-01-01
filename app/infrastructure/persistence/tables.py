from __future__ import annotations
import os
from pathlib import Path
from sqlalchemy import CheckConstraint, create_engine, MetaData, Table, Column, String, Integer, Text, JSON, ForeignKey, ForeignKeyConstraint, UniqueConstraint, Index, event
from sqlalchemy.pool import StaticPool
from sqlalchemy.engine import make_url
from app.core.paths import resolve_database_url

metadata=MetaData()
sites=Table('px_sites',metadata,Column('id',String(64),primary_key=True),Column('parent_id',String(64),ForeignKey('px_sites.id')),Column('event_id',String(64)),Column('kind',String(20),nullable=False),Column('slug',String(80),unique=True,nullable=False),Column('draft',JSON,nullable=False),Column('draft_rev',Integer,nullable=False,default=1),Column('published_version',Integer,nullable=False,default=0))
versions=Table('px_site_versions',metadata,Column('site_id',String(64),ForeignKey('px_sites.id'),primary_key=True),Column('version',Integer,primary_key=True),Column('config',JSON,nullable=False),Column('published_at',String(64),nullable=False))
users=Table('px_users',metadata,Column('id',String(64),primary_key=True),Column('email',String(200),unique=True,nullable=False),Column('name',String(200),nullable=False),Column('role',String(20),nullable=False),Column('scope_id',String(64),ForeignKey('px_sites.id')),Column('password_hash',Text,nullable=False),Column('active',Integer,nullable=False,default=1),Column('must_change_password',Integer,nullable=False,default=0),
    Column('recovery_digest',String(64)),Column('recovery_expires_at',String(64)))
Index('px_users_recovery_digest',users.c.recovery_digest,unique=True)
sessions=Table('px_sessions',metadata,Column('token_hash',String(64),primary_key=True),Column('user_id',String(64),ForeignKey('px_users.id'),nullable=False),Column('csrf',String(100),nullable=False),Column('expires_at',String(64),nullable=False),
    Column('absolute_expires_at',String(64)),Column('idle_timeout_seconds',Integer))
user_phones=Table('px_user_phones',metadata,
    Column('phone',String(24),primary_key=True),
    Column('user_id',String(64),ForeignKey('px_users.id'),unique=True,nullable=False),
    Column('created_at',String(64),nullable=False))
phone_verifications=Table('px_phone_verifications',metadata,
    Column('id',String(64),primary_key=True),
    Column('user_id',String(64),ForeignKey('px_users.id'),nullable=False),
    Column('phone',String(24),nullable=False),
    Column('verification_id',String(100),nullable=False),
    Column('created_at',String(64),nullable=False),
    Column('verified_at',String(64)))
Index('px_phone_verifications_user',phone_verifications.c.user_id,phone_verifications.c.created_at)
integration_settings=Table('px_integration_settings',metadata,
    Column('key',String(64),primary_key=True),
    Column('value',Text,nullable=False),
    Column('updated_at',String(64),nullable=False),
    Column('updated_by',String(64)))
imports=Table('px_imports',metadata,Column('id',String(64),primary_key=True),Column('site_id',String(64),ForeignKey('px_sites.id'),nullable=False),Column('user_id',String(64),ForeignKey('px_users.id'),nullable=False),Column('base_rev',Integer,nullable=False),Column('records',JSON,nullable=False),Column('errors',JSON,nullable=False),Column('state',String(30),nullable=False),Column('created_at',String(64),nullable=False))
submissions=Table('px_submissions',metadata,Column('id',String(64),primary_key=True),Column('site_id',String(64),ForeignKey('px_sites.id'),nullable=False),Column('event_id',String(64)),Column('version',Integer,nullable=False),Column('kind',String(30),nullable=False),Column('visitor_id',String(64),nullable=False),Column('session_id',String(64),nullable=False),Column('source',String(20),nullable=False),Column('target',String(150)),Column('payload',JSON,nullable=False),Column('client_time',String(64)),Column('received_at',String(64),nullable=False),Column('fingerprint',String(64),nullable=False),Column('dedup_key',String(240),unique=True))
Index('px_submissions_site_time',submissions.c.site_id,submissions.c.received_at)
Index('px_submissions_event_kind',submissions.c.event_id,submissions.c.kind)
requests=Table('px_access_requests',metadata,Column('id',String(64),primary_key=True),Column('site_id',String(64),ForeignKey('px_sites.id'),nullable=False),Column('email',String(200),nullable=False),Column('name',String(160),nullable=False),Column('created_at',String(64),nullable=False),Column('status',String(20),nullable=False,default='pending'))

organizations=Table('px_organizations',metadata,
    Column('id',String(64),primary_key=True),
    Column('slug',String(80),unique=True,nullable=False),
    Column('name',String(200),nullable=False),
    Column('profile',JSON,nullable=False),
    Column('status',String(20),nullable=False,default='active'),
    Column('created_at',String(64),nullable=False))
organization_people=Table('px_organization_people',metadata,
    Column('id',String(64),primary_key=True),
    Column('organization_id',String(64),ForeignKey('px_organizations.id'),nullable=False),
    Column('user_id',String(64),ForeignKey('px_users.id')),
    Column('name',String(160),nullable=False),
    Column('email',String(200)),
    Column('phone',String(60)),
    Column('job_title',String(160)),
    Column('person_role',String(40),nullable=False,default='member'),
    Column('public_visible',Integer,nullable=False,default=0),
    Column('status',String(20),nullable=False,default='active'),
    Column('created_at',String(64),nullable=False))
Index('px_org_people_org_status',organization_people.c.organization_id,organization_people.c.status)
Index('px_org_people_user',organization_people.c.user_id)

memberships=Table('px_memberships',metadata,
    Column('user_id',String(64),ForeignKey('px_users.id'),primary_key=True),
    Column('organization_id',String(64),ForeignKey('px_organizations.id'),primary_key=True),
    Column('role',String(40),nullable=False),
    Column('status',String(20),nullable=False,default='active'),
    Column('created_at',String(64),nullable=False))
event_participations=Table('px_event_participations',metadata,
    Column('id',String(64),primary_key=True),
    Column('event_id',String(64),ForeignKey('px_sites.id'),nullable=False),
    Column('organization_id',String(64),ForeignKey('px_organizations.id'),nullable=False),
    Column('agency_site_id',String(64),ForeignKey('px_sites.id')),
    Column('participation_type',String(40),nullable=False,default='exhibitor'),
    Column('status',String(20),nullable=False,default='active'),
    Column('booth',String(120)),
    Column('summary',Text),
    Column('services',JSON,nullable=False),
    Column('valid_from',String(64)),
    Column('valid_until',String(64)),
    Column('created_at',String(64),nullable=False),
    UniqueConstraint('event_id','organization_id',name='uq_px_event_org'))
assignments=Table('px_assignments',metadata,
    Column('id',String(64),primary_key=True),
    Column('user_id',String(64),ForeignKey('px_users.id'),nullable=False),
    Column('site_id',String(64),ForeignKey('px_sites.id'),nullable=False),
    Column('role',String(40),nullable=False),
    Column('status',String(20),nullable=False,default='active'),
    Column('valid_from',String(64)),
    Column('valid_until',String(64)),
    Column('created_at',String(64),nullable=False),
    UniqueConstraint('user_id','site_id','role',name='uq_px_assignment'))

devices=Table('px_devices',metadata,
    Column('id',String(64),primary_key=True),
    Column('site_id',String(64),ForeignKey('px_sites.id'),nullable=False),
    Column('name',String(160),nullable=False),
    Column('device_type',String(30),nullable=False),
    Column('token_hash',String(64),unique=True,nullable=False),
    Column('status',String(20),nullable=False,default='active'),
    Column('last_seen_at',String(64)),
    Column('last_sync_at',String(64)),
    Column('pending_count',Integer,nullable=False,default=0),
    Column('app_version',String(40)),
    Column('metadata_json',JSON,nullable=False),
    Column('created_at',String(64),nullable=False))
Index('px_devices_site_status',devices.c.site_id,devices.c.status)
Index('px_devices_last_seen',devices.c.last_seen_at)


signup_requests=Table('px_signup_requests',metadata,
    Column('id',String(64),primary_key=True),
    Column('site_id',String(64),ForeignKey('px_sites.id'),nullable=False),
    Column('event_id',String(64)),
    Column('requested_role',String(30),nullable=False),
    Column('organization_name',String(200),nullable=False),
    Column('contact_name',String(160),nullable=False),
    Column('email',String(200),nullable=False),
    Column('phone',String(60)),
    Column('participation_type',String(40)),
    Column('wants_account',Integer,nullable=False,default=1),
    Column('status',String(20),nullable=False,default='pending'),
    Column('details',JSON,nullable=False),
    Column('created_at',String(64),nullable=False))
Index('px_signup_site_status',signup_requests.c.site_id,signup_requests.c.status)
Index('px_signup_event_status',signup_requests.c.event_id,signup_requests.c.status)

guests=Table('px_guests',metadata,
    Column('id',String(64),primary_key=True),
    Column('phone_e164',String(24),unique=True,nullable=False),
    Column('phone_hash',String(64),unique=True,nullable=False),
    Column('guest_number',String(32),unique=True,nullable=False),
    Column('name',String(160)),
    Column('job_title',String(160)),
    Column('organization',String(200)),
    Column('status',String(20),nullable=False,default='active'),
    Column('created_at',String(64),nullable=False),
    Column('updated_at',String(64),nullable=False))
Index('px_guests_phone_hash',guests.c.phone_hash)
Index('px_guests_guest_number',guests.c.guest_number)

event_guests=Table('px_event_guests',metadata,
    Column('name',String(160),nullable=False,server_default=''),
    Column('job_title',String(160),nullable=False,server_default=''),
    Column('organization',String(200),nullable=False,server_default=''),
    Column('id',String(64),primary_key=True),
    Column('event_id',String(64),ForeignKey('px_sites.id'),nullable=False),
    Column('guest_id',String(64),ForeignKey('px_guests.id'),nullable=False),
    Column('status',String(20),nullable=False,default='registered'),
    Column('guest_type',String(40),nullable=False,default='visitor'),
    Column('pass_number',String(32),unique=True),
    Column('pass_token_hash',String(64)),
    Column('metadata_json',JSON,nullable=False),
    Column('registered_at',String(64),nullable=False),
    Column('updated_at',String(64),nullable=False),
    UniqueConstraint('event_id','guest_id',name='uq_px_event_guest'))
Index('px_event_guests_event_status',event_guests.c.event_id,event_guests.c.status)
Index('px_event_guests_guest',event_guests.c.guest_id)
Index('px_event_guests_pass_number',event_guests.c.pass_number,unique=True)

guest_checkins=Table('px_guest_checkins',metadata,
    Column('id',String(64),primary_key=True),
    Column('event_id',String(64),ForeignKey('px_sites.id'),nullable=False),
    Column('guest_id',String(64),ForeignKey('px_guests.id'),nullable=False),
    Column('guest_number',String(32),nullable=False),
    Column('scanner_id',String(64)),
    Column('source',String(20),nullable=False),
    Column('direction',String(12),nullable=False,default='entry'),
    Column('checkpoint',String(80),nullable=False,default='main'),
    Column('client_time',String(64)),
    Column('scanned_at',String(64),nullable=False))
Index('px_guest_checkins_event_time',guest_checkins.c.event_id,guest_checkins.c.scanned_at)
Index('px_guest_checkins_guest_time',guest_checkins.c.guest_id,guest_checkins.c.scanned_at)

guest_presence=Table('px_guest_presence',metadata,
    Column('event_id',String(64),ForeignKey('px_sites.id'),primary_key=True),
    Column('guest_id',String(64),ForeignKey('px_guests.id'),primary_key=True),
    Column('state',String(12),nullable=False,default='outside'),
    Column('last_scan_id',String(64)),
    Column('last_direction',String(12)),
    Column('last_checkpoint',String(80)),
    Column('updated_at',String(64),nullable=False))
Index('px_guest_presence_event_state',guest_presence.c.event_id,guest_presence.c.state)
audit=Table('px_audit',metadata,Column('id',String(64),primary_key=True),Column('user_id',String(64)),Column('site_id',String(64)),Column('action',String(80),nullable=False),Column('at',String(64),nullable=False),Column('details',JSON,nullable=False))

def make_engine(url=None):
    url=resolve_database_url(url if url is not None else os.environ.get('DATABASE_URL','sqlite:///./data/pulsex-pilot.sqlite3'))
    if os.environ.get('REQUIRE_POSTGRES','false').strip().lower() in ('1','true','yes','on') and not url.startswith('postgresql+psycopg://'):
        raise RuntimeError('POSTGRES_REQUIRED')
    parsed=make_url(url)
    if parsed.get_backend_name()=='sqlite' and parsed.database and parsed.database!=':memory:' and parsed.query.get('uri','').lower()!='true':
        Path(parsed.database).parent.mkdir(parents=True,exist_ok=True)
    kw={'pool_pre_ping':True}
    if url.startswith('sqlite'):
        kw['connect_args']={'check_same_thread':False,'timeout':30}
        if ':memory:' in url: kw['poolclass']=StaticPool
    engine=create_engine(url,**kw)
    if url.startswith('sqlite'):
        @event.listens_for(engine,'connect')
        def configure(dbapi,_):
            # SQLite/pysqlite SAVEPOINT otherwise may commit without an outer BEGIN.
            # Start the real transaction at SQLAlchemy's begin boundary instead.
            dbapi.isolation_level=None
            cur=dbapi.cursor();cur.execute('PRAGMA foreign_keys=ON')
            if parsed.database != ':memory:':
                cur.execute('PRAGMA journal_mode=WAL')
            cur.close()
        @event.listens_for(engine,'begin')
        def begin_sqlite_transaction(connection):
            # SQLite dev/offline: preserve outer transaction for SAVEPOINT rollback.
            # BEGIN IMMEDIATE obtains the writer reservation BEFORE validation
            # reads, avoiding immediate SQLITE_BUSY_SNAPSHOT on concurrent
            # read-then-write HTTP requests. PostgreSQL remains the production DB.
            connection.exec_driver_sql('BEGIN IMMEDIATE')
    # Composition root for persistence: bind the application ports to SQL adapters.
    from app.infrastructure.persistence import install_sql_persistence
    install_sql_persistence()
    return engine

# Supporting indexes for scaled administration and audit/event lookups.
Index('px_memberships_org_status',memberships.c.organization_id,memberships.c.status)
Index('px_memberships_user_status',memberships.c.user_id,memberships.c.status)
Index('px_participations_event_status',event_participations.c.event_id,event_participations.c.status)
Index('px_participations_org_status',event_participations.c.organization_id,event_participations.c.status)
Index('px_assignments_site_status',assignments.c.site_id,assignments.c.status)
Index('px_assignments_user_status',assignments.c.user_id,assignments.c.status)
Index('px_audit_site_time',audit.c.site_id,audit.c.at)
Index('px_audit_user_time',audit.c.user_id,audit.c.at)


def ensure_compat_schema(engine):
    """Small additive compatibility migration for local upgrades; production uses versioned SQL migrations."""
    from sqlalchemy import inspect, text as sa_text
    insp=inspect(engine)
    from app.infrastructure.persistence.tenant_tables import ensure_sqlite_ownership_schema
    ensure_sqlite_ownership_schema(engine)
    _analytics_history_tables.ensure_sqlite_reviews(engine)
    _tenant_chat_tables.ensure_sqlite_recovery_objections(engine)
    from app.infrastructure.persistence.tenant_support_tables import ensure_sqlite_triage_schema
    ensure_sqlite_triage_schema(engine)
    from app.infrastructure.persistence.self_certificate_tables import ensure_sqlite_branding_schema
    ensure_sqlite_branding_schema(engine)
    from app.infrastructure.persistence.self_certificate_tables import ensure_sqlite_export_schema
    ensure_sqlite_export_schema(engine)
    from app.infrastructure.persistence.self_certificate_tables import ensure_sqlite_link_inputs
    ensure_sqlite_link_inputs(engine)
    from app.infrastructure.persistence.self_certificate_integrity import ensure_sqlite_owner_chain
    ensure_sqlite_owner_chain(engine)
    if engine.dialect.name=='sqlite' and 'px_account_requests' in insp.get_table_names():
        # create_all does not add indexes to an existing phase-1 table.
        from tools.migrate_postgres import execute_script
        with engine.begin() as c:
            execute_script(c,(Path(__file__).resolve().parents[3]/'ops/014_account_request_workflows.sql').read_text(encoding='utf-8'))
    if 'px_sessions' in insp.get_table_names():
        cols = {c['name'] for c in insp.get_columns('px_sessions')}
        with engine.begin() as c:
            if 'absolute_expires_at' not in cols:
                c.execute(sa_text('ALTER TABLE px_sessions ADD COLUMN absolute_expires_at VARCHAR(64)'))
            if 'idle_timeout_seconds' not in cols:
                c.execute(sa_text('ALTER TABLE px_sessions ADD COLUMN idle_timeout_seconds INTEGER'))
    if 'px_users' in insp.get_table_names():
        cols={c['name'] for c in insp.get_columns('px_users')}
        with engine.begin() as c:
            if 'recovery_digest' not in cols:
                c.execute(sa_text('ALTER TABLE px_users ADD COLUMN recovery_digest VARCHAR(64)'))
            if 'recovery_expires_at' not in cols:
                c.execute(sa_text('ALTER TABLE px_users ADD COLUMN recovery_expires_at VARCHAR(64)'))
            c.execute(sa_text('CREATE UNIQUE INDEX IF NOT EXISTS px_users_recovery_digest ON px_users(recovery_digest)'))
        if 'must_change_password' not in cols:
            with engine.begin() as c:
                c.execute(sa_text('ALTER TABLE px_users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0'))
    from app.infrastructure.persistence.guest_profile_schema import ensure_sqlite_guest_profiles
    ensure_sqlite_guest_profiles(engine)
    if 'px_event_guests' in insp.get_table_names():
        cols={c['name'] for c in insp.get_columns('px_event_guests')}
        if 'pass_token_hash' not in cols:
            with engine.begin() as c:
                c.execute(sa_text('ALTER TABLE px_event_guests ADD COLUMN pass_token_hash VARCHAR(64)'))
        if 'pass_number' not in cols:
            with engine.begin() as c:
                c.execute(sa_text('ALTER TABLE px_event_guests ADD COLUMN pass_number VARCHAR(32)'))
                c.execute(sa_text('CREATE UNIQUE INDEX IF NOT EXISTS px_event_guests_pass_number ON px_event_guests(pass_number)'))

        from app.infrastructure.persistence.guest_repository import SqlGuestRepository
        with engine.begin() as c:
            SqlGuestRepository().backfill_pass_numbers(c)


# Register additive admission tables for both application and migration entrypoints.
from app.infrastructure.persistence import invitation_tables as _invitation_tables  # noqa: E402,F401
from app.infrastructure.persistence import certificate_tables as _certificate_tables  # noqa: E402,F401

# Account preferences and an owner-isolated inbox; delivery is durable in the DB.
preferences=Table('px_preferences',metadata,
    Column('user_id',String(64),ForeignKey('px_users.id'),primary_key=True),
    Column('config',JSON,nullable=False))
notifications=Table('px_notifications',metadata,
    Column('id',String(64),primary_key=True),
    Column('user_id',String(64),ForeignKey('px_users.id'),nullable=False),
    Column('sender_id',String(64),ForeignKey('px_users.id'),nullable=False),
    Column('title',String(160),nullable=False),Column('body',Text,nullable=False),
    Column('created_at',String(64),nullable=False),Column('read_at',String(64)))
Index('px_notifications_owner_time',notifications.c.user_id,notifications.c.created_at)

# Independent pending identities; registration is routed here only in later phases.
from app.infrastructure.persistence import account_request_tables as _account_request_tables  # noqa: E402,F401

# Independent account-owned self-service certificate register.
from app.infrastructure.persistence import self_certificate_tables as _self_certificate_tables  # noqa: E402,F401

from app.infrastructure.persistence import tenant_tables as _tenant_tables  # noqa: E402,F401

from app.infrastructure.persistence import plan_catalog_tables as _plan_catalog_tables  # noqa: E402,F401

from app.infrastructure.persistence import tenant_support_tables as _tenant_support_tables  # noqa: E402,F401

from app.infrastructure.persistence import tenant_closure_tables as _tenant_closure_tables

from app.infrastructure.persistence import device_tenant_tables as _device_tenant_tables
from app.infrastructure.persistence import tenant_chat_tables as _tenant_chat_tables
from app.infrastructure.persistence import legal_consent_tables as _legal_consent_tables
from app.infrastructure.persistence import tenant_context_tables as _tenant_context_tables
from app.infrastructure.persistence import unsubscribed_policy_tables as _unsubscribed_policy_tables
from app.infrastructure.persistence import ad_campaign_tables as _ad_campaign_tables
from app.infrastructure.persistence import authority_epochs as _authority_epochs

from app.infrastructure.persistence import tenant_billing_tables as _tenant_billing_tables

from app.infrastructure.persistence import tenant_audit_export_tables as _tenant_audit_export_tables

from app.infrastructure.persistence import tenant_service_settings_tables as _tenant_service_settings_tables

from app.infrastructure.persistence import tenant_faq_tables as _tenant_faq_tables

from app.infrastructure.persistence import tenant_chat_file_tables as _tenant_chat_file_tables

from app.infrastructure.persistence import tenant_notification_tables as _tenant_notification_tables  # noqa: E402,F401

from app.infrastructure.persistence import tenant_support_policy_repository as _tenant_support_policy  # noqa: E402,F401
from app.infrastructure.persistence import tenant_renewal_tables as _tenant_renewal_tables  # noqa: E402,F401

from app.infrastructure.persistence import tenant_support_automation_repository as _support_automation  # noqa: E402,F401

from app.infrastructure.persistence import tenant_event_channel_tables as _tenant_event_channel_tables

from app.infrastructure.persistence import tenant_channel_cost_tables as _tenant_channel_cost_tables

from app.infrastructure.persistence import tenant_usage_tables as _tenant_usage_tables
from app.infrastructure.persistence import billing_party_tables as _billing_party_tables
from app.infrastructure.persistence import subscription_reminder_tables as _subscription_reminder_tables

from app.infrastructure.persistence import analytics_history_tables as _analytics_history_tables
from app.infrastructure.persistence import analytics_schedule_tables as _analytics_schedule_tables
from app.infrastructure.persistence import registered_storage_tables as _registered_storage_tables
from app.infrastructure.persistence import tenant_owner_recovery_tables as _tenant_owner_recovery_tables
from app.infrastructure.persistence import metadata_definition_tables as _metadata_definition_tables
from app.infrastructure.persistence import metadata_record_tables as _metadata_record_tables
from app.infrastructure.persistence import metadata_extension_tables as _metadata_extension_tables

# Pseudonymous pair receipts contain neither pass values nor personal profiles.
guest_link_choices = Table('px_guest_link_choices', metadata,
    Column('pair_key', String(64), primary_key=True),
    Column('revision', Integer, primary_key=True),
    Column('decision', String(12), nullable=False),
    Column('created_at', String(64), nullable=False))

link_withdrawal_codes = Table('px_link_withdrawal_codes', metadata,
    Column('pair_key', String(64), primary_key=True),
    Column('revision', Integer, primary_key=True),
    Column('code_hash', String(64), nullable=False, unique=True),
    Column('issued_at', String(64), nullable=False),
    ForeignKeyConstraint(['pair_key','revision'], ['px_guest_link_choices.pair_key','px_guest_link_choices.revision']))

guest_link_terms = Table('px_guest_link_terms',metadata,
    Column('pair_key',String(64),primary_key=True),Column('revision',Integer,primary_key=True),
    Column('valid_days',Integer,nullable=False),Column('expires_at',String(64),nullable=False),
    CheckConstraint('revision > 0'),CheckConstraint('valid_days IN (1,7,30,90)'),
    ForeignKeyConstraint(['pair_key','revision'],['px_guest_link_choices.pair_key','px_guest_link_choices.revision']))

guest_withdrawal_receipts = Table('px_guest_withdrawal_receipts', metadata,
    Column('request_hash',String(64),primary_key=True),Column('processed_at',String(64),nullable=False))

gate_reviews = Table('px_gate_reviews', metadata,
    Column('id', String(64), primary_key=True),
    Column('event_id', String(64), ForeignKey('px_sites.id'), nullable=False),
    Column('device_id', String(64), nullable=False),
    Column('scan_id', String(64), nullable=False),
    Column('checkpoint', String(40), nullable=False),
    Column('direction', String(8), nullable=False),
    Column('status', String(32), nullable=False),
    Column('suffix', String(4), nullable=False),
    Column('created_at', String(64), nullable=False),
    Column('reviewed_at', String(64)), Column('reviewed_by', String(64)),
    UniqueConstraint('event_id','device_id','scan_id','checkpoint', name='px_gate_review_scan'))
Index('px_gate_review_pending', gate_reviews.c.event_id, gate_reviews.c.reviewed_at, gate_reviews.c.id)
