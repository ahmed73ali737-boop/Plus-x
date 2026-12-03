from sqlalchemy import Table, Column, String, Integer, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Index
from app.infrastructure.persistence.tables import metadata

files = Table('px_tenant_chat_files', metadata,
    Column('id',String(64),primary_key=True),Column('tenant_id',String(64),nullable=False),
    Column('room_id',String(64),nullable=False),Column('message_id',String(64),nullable=False),
    Column('author_id',String(64),nullable=False),Column('request_key',String(96),nullable=False),
    Column('filename',String(160),nullable=False),Column('media_type',String(32),nullable=False),
    Column('size',Integer,nullable=False),Column('sha256',String(64),nullable=False),
    Column('storage_key',String(64),nullable=False,unique=True),Column('created_at',String(64),nullable=False),
    ForeignKeyConstraint(['tenant_id','room_id'],['px_tenant_chat_rooms.tenant_id','px_tenant_chat_rooms.id']),
    ForeignKeyConstraint(['tenant_id','message_id'],['px_tenant_chat_messages.tenant_id','px_tenant_chat_messages.id']),
    UniqueConstraint('message_id','author_id','request_key'),CheckConstraint('size > 0 AND size <= 2097152'))
Index('px_chat_files_room',files.c.tenant_id,files.c.room_id,files.c.id)
