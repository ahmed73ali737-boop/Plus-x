from sqlalchemy import Table,Column,String,Integer,Boolean,ForeignKey,UniqueConstraint,CheckConstraint,Index
from app.infrastructure.persistence.tables import metadata

counters=Table('px_notification_counters',metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('user_id',String(64),ForeignKey('px_users.id'),primary_key=True),
    Column('member_stamp',String(64),nullable=False),Column('sequence',Integer,nullable=False),CheckConstraint('sequence >= 0'))
preferences=Table('px_notification_preferences',metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('user_id',String(64),ForeignKey('px_users.id'),primary_key=True),
    Column('category',String(16),primary_key=True),Column('member_stamp',String(64),nullable=False),
    Column('enabled',Boolean,nullable=False),Column('revision',Integer,nullable=False),
    CheckConstraint("category IN ('support','billing')"),CheckConstraint('revision > 0'))
notifications=Table('px_tenant_notifications',metadata,
    Column('id',String(64),primary_key=True),Column('tenant_id',String(64),ForeignKey('px_tenants.id'),nullable=False),
    Column('user_id',String(64),ForeignKey('px_users.id'),nullable=False),Column('member_stamp',String(64),nullable=False),
    Column('sequence',Integer,nullable=False),Column('event_key',String(160),nullable=False),
    Column('category',String(16),nullable=False),Column('kind',String(32),nullable=False),Column('target_id',String(64),nullable=False),
    Column('authority',String(16),nullable=False),Column('owner_revision',Integer),
    Column('created_at',String(64),nullable=False),Column('read_at',String(64)),Column('revoked',Boolean,nullable=False),
    UniqueConstraint('tenant_id','user_id','member_stamp','event_key'),UniqueConstraint('tenant_id','user_id','member_stamp','sequence'),
    CheckConstraint("category IN ('support','billing')"),CheckConstraint("authority IN ('owner','requester','assignee')"),CheckConstraint('sequence > 0'))
Index('px_notification_inbox',notifications.c.tenant_id,notifications.c.user_id,notifications.c.member_stamp,notifications.c.sequence)
