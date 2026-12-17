from sqlalchemy import JSON, event, Table, Column, String, Integer, Text, Boolean, ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Index
from app.infrastructure.persistence.tables import metadata

rooms = Table('px_tenant_chat_rooms', metadata,
    Column('id',String(64),primary_key=True), Column('tenant_id',String(64),ForeignKey('px_tenants.id'),nullable=False),
    Column('name',String(160),nullable=False), Column('creator_id',String(64),ForeignKey('px_users.id'),nullable=False),
    Column('request_key',String(96),nullable=False), Column('request_hash',String(64),nullable=False),
    Column('sequence',Integer,nullable=False,server_default='0'), Column('created_at',String(64),nullable=False),
    UniqueConstraint('tenant_id','id'), UniqueConstraint('tenant_id','creator_id','request_key'), CheckConstraint('sequence >= 0'))
participants = Table('px_tenant_chat_participants', metadata,
    Column('tenant_id',String(64),primary_key=True),Column('room_id',String(64),primary_key=True),
    Column('user_id',String(64),ForeignKey('px_users.id'),primary_key=True),Column('joined_at',String(64),nullable=False),
    Column('last_read_sequence',Integer,nullable=False,server_default='0'),
    ForeignKeyConstraint(['tenant_id','room_id'],['px_tenant_chat_rooms.tenant_id','px_tenant_chat_rooms.id']), CheckConstraint('last_read_sequence >= 0'))
messages = Table('px_tenant_chat_messages', metadata,
    Column('id',String(64),primary_key=True),Column('tenant_id',String(64),nullable=False),Column('room_id',String(64),nullable=False),
    Column('author_id',String(64),ForeignKey('px_users.id'),nullable=False),Column('sequence',Integer,nullable=False),
    Column('body',Text,nullable=False),Column('request_key',String(96),nullable=False),Column('created_at',String(64),nullable=False),
    ForeignKeyConstraint(['tenant_id','room_id'],['px_tenant_chat_rooms.tenant_id','px_tenant_chat_rooms.id']),
    UniqueConstraint('room_id','sequence'),UniqueConstraint('room_id','author_id','request_key'),UniqueConstraint('tenant_id','id'),CheckConstraint('sequence > 0'))
channels = Table('px_tenant_channels', metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),Column('channel',String(16),primary_key=True),
    Column('enabled',Boolean,nullable=False),Column('provider_ref',String(64)),
    CheckConstraint("channel IN ('email','sms','whatsapp')"))
outbox = Table('px_tenant_channel_outbox', metadata,
    Column('id',String(64),primary_key=True),Column('tenant_id',String(64),nullable=False),Column('message_id',String(64),nullable=False),
    Column('channel',String(16),nullable=False),Column('provider_ref',String(64),nullable=False),
    Column('state',String(16),nullable=False,server_default='pending'),Column('attempts',Integer,nullable=False,server_default='0'),
    Column('lease_token',String(64)),Column('lease_until',String(64)),Column('available_at',String(64),nullable=False),
    Column('created_at',String(64),nullable=False),Column('delivered_at',String(64)),
    ForeignKeyConstraint(['tenant_id','message_id'],['px_tenant_chat_messages.tenant_id','px_tenant_chat_messages.id']),
    UniqueConstraint('message_id','channel'),CheckConstraint("state IN ('pending','claimed','delivered')"))
Index('px_chat_outbox_pending',outbox.c.state,outbox.c.available_at)
from app.infrastructure.persistence import tenant_chat_moderation_tables  # register additive visibility and reports

# Kept independently of site lifetime so removal cannot convert a scoped
# conversation to an ordinary room or transfer its messages to a new owner.
event_rooms = Table('px_tenant_chat_event_rooms', metadata,
    Column('tenant_id',String(64),primary_key=True),Column('room_id',String(64),primary_key=True),
    Column('event_id',String(64),nullable=False),
    ForeignKeyConstraint(['tenant_id','room_id'],['px_tenant_chat_rooms.tenant_id','px_tenant_chat_rooms.id']))

event_archives = Table('px_tenant_chat_event_archives', metadata,
    Column('tenant_id',String(64),primary_key=True),Column('room_id',String(64),primary_key=True),
    Column('archived',Boolean,nullable=False), Column('revision',Integer,nullable=False),
    Column('changed_at',String(64),nullable=False), CheckConstraint('revision > 0'),
    ForeignKeyConstraint(['tenant_id','room_id'],['px_tenant_chat_event_rooms.tenant_id','px_tenant_chat_event_rooms.room_id']))

reopen_delegates = Table('px_tenant_chat_event_reopen_delegates', metadata,
    Column('tenant_id', String(64), primary_key=True), Column('room_id', String(64), primary_key=True),
    Column('archive_revision', Integer, nullable=False), Column('owner_revision', Integer, nullable=False),
    Column('user_id', String(64), ForeignKey('px_users.id'), nullable=False),
    Column('joined_at', String(64), nullable=False),
    CheckConstraint('archive_revision > 0'), CheckConstraint('owner_revision > 0'),
    ForeignKeyConstraint(['tenant_id','room_id'], ['px_tenant_chat_event_archives.tenant_id','px_tenant_chat_event_archives.room_id']))


def _install_transfer_archive(target, connection, **kw):
    # Test/demo schema bootstrap mirrors the production migration. A transfer
    # invalidates even an already-archived room's outstanding reopen command.
    if not connection.dialect.has_table(connection, 'px_tenant_chat_event_archives'):
        return
    if not connection.dialect.has_table(connection, 'px_resource_ownerships'):
        return
    if connection.dialect.name == 'postgresql':
        from app.core.migrations import MIGRATION_PATHS
        migration = next(p for p in MIGRATION_PATHS if p.name == '072_archive_on_event_transfer.sql')
        source = migration.read_text(encoding='utf-8')
        function, trigger = source.split('CREATE OR REPLACE TRIGGER')
        connection.exec_driver_sql(function)
        connection.exec_driver_sql('CREATE OR REPLACE TRIGGER' + trigger)
    elif connection.dialect.name == 'sqlite':
        for action in ('UPDATE', 'DELETE'):
            changed = ("AND (NEW.tenant_id <> OLD.tenant_id OR NEW.kind <> OLD.kind "
                       "OR NEW.resource_id <> OLD.resource_id)") if action == 'UPDATE' else ''
            connection.exec_driver_sql(f"""
              CREATE TRIGGER IF NOT EXISTS px_archive_departing_event_{action}
              AFTER {action} ON px_resource_ownerships
              WHEN OLD.kind = 'event' {changed}
              BEGIN
                INSERT INTO px_tenant_chat_event_archives
                    (tenant_id, room_id, archived, revision, changed_at)
                SELECT tenant_id, room_id, 1, 1, strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                FROM px_tenant_chat_event_rooms
                WHERE tenant_id = OLD.tenant_id AND event_id = OLD.resource_id
                ON CONFLICT (tenant_id, room_id) DO UPDATE
                SET archived = 1, revision = revision + 1, changed_at = excluded.changed_at;
              END""")


event.listen(metadata, 'after_create', _install_transfer_archive)

successors = Table('px_tenant_chat_successors', metadata,
    Column('tenant_id', String(64), primary_key=True),
    Column('source_room_id', String(64), primary_key=True),
    Column('target_room_id', String(64), nullable=False),
    Column('archive_revision', Integer, nullable=False),
    Column('created_at', String(64), nullable=False),
    UniqueConstraint('tenant_id', 'target_room_id'),
    CheckConstraint('source_room_id <> target_room_id'),
    CheckConstraint('archive_revision > 0'),
    ForeignKeyConstraint(['tenant_id', 'source_room_id'],
                         ['px_tenant_chat_event_archives.tenant_id', 'px_tenant_chat_event_archives.room_id']),
    ForeignKeyConstraint(['tenant_id', 'target_room_id'],
                         ['px_tenant_chat_event_rooms.tenant_id', 'px_tenant_chat_event_rooms.room_id']))

continuation_requests = Table('px_chat_continuation_requests', metadata,
    Column('tenant_id', String(64), primary_key=True),
    Column('room_id', String(64), primary_key=True),
    Column('user_id', String(64), ForeignKey('px_users.id'), primary_key=True),
    Column('id', String(64), unique=True, nullable=False),
    Column('joined_at', String(64), nullable=False),
    Column('owner_revision', Integer, nullable=False),
    Column('archive_revision', Integer, nullable=False),
    Column('revision', Integer, nullable=False),
    Column('requested', Boolean, nullable=False),
    Column('accepted', Boolean, nullable=False, server_default='false'),
    Column('changed_at', String(64), nullable=False),
    CheckConstraint('owner_revision > 0'), CheckConstraint('archive_revision > 0'), CheckConstraint('revision > 0'),
    ForeignKeyConstraint(['tenant_id','room_id'],['px_tenant_chat_event_archives.tenant_id','px_tenant_chat_event_archives.room_id']),
    Index('ix_px_continuation_page', 'tenant_id', 'owner_revision', 'id'))

recovery = Table('px_chat_recovery',metadata,
    Column('tenant_id',String(64),primary_key=True),Column('room_id',String(64),primary_key=True),
    Column('id',String(64),nullable=False,unique=True),
    Column('revision',Integer,nullable=False),Column('owner_revision',Integer,nullable=False),
    Column('archive_revision',Integer,nullable=False),Column('scope_hash',String(64),nullable=False),
    Column('objections',JSON),
    Column('approval_deadlines',JSON),
    Column('approvals',JSON,nullable=False),Column('state',String(16),nullable=False),
    Column('changed_at',String(64),nullable=False),
    CheckConstraint('revision > 0'),CheckConstraint('owner_revision > 0'),CheckConstraint('archive_revision > 0'),
    CheckConstraint("state IN ('collecting','ready','approved','declined','paused')"),
    ForeignKeyConstraint(['tenant_id','room_id'],['px_tenant_chat_event_archives.tenant_id','px_tenant_chat_event_archives.room_id']),
    Index('px_chat_recovery_queue','tenant_id','owner_revision','state','id'))


def ensure_sqlite_recovery_objections(engine):
    if engine.dialect.name != 'sqlite':
        return
    from sqlalchemy import inspect
    with engine.begin() as tx:
        inspector = inspect(tx)
        if inspector.has_table(recovery.name):
            columns = {col['name'] for col in inspector.get_columns(recovery.name)}
            if 'objections' not in columns:
                tx.exec_driver_sql('ALTER TABLE px_chat_recovery ADD COLUMN objections JSON')
            if 'approval_deadlines' not in columns:
                tx.exec_driver_sql('ALTER TABLE px_chat_recovery ADD COLUMN approval_deadlines JSON')
