from sqlalchemy import Table,Column,String,Integer,JSON,ForeignKey,CheckConstraint
from app.infrastructure.persistence.tables import metadata
catalogs=Table('px_faq_catalogs',metadata,
    Column('scope_key',String(80),primary_key=True),Column('tenant_id',String(64),ForeignKey('px_tenants.id')),
    Column('revision',Integer,nullable=False),Column('draft',JSON,nullable=False),Column('published',JSON,nullable=False),
    Column('published_revision',Integer,nullable=False),Column('published_at',String(64)),
    CheckConstraint('revision >= 0 AND published_revision >= 0 AND published_revision <= revision'))
receipts=Table('px_faq_receipts',metadata,
    Column('scope_key',String(80),ForeignKey('px_faq_catalogs.scope_key'),primary_key=True),
    Column('request_key',String(96),primary_key=True),Column('fingerprint',String(64),nullable=False),
    Column('revision',Integer,nullable=False))
