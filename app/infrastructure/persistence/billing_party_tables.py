from sqlalchemy import Column,ForeignKey,JSON,String,Table
from app.infrastructure.persistence.tables import metadata

parties=Table('px_billing_parties',metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),Column('value',JSON,nullable=False))
grants=Table('px_billing_view_grants',metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('user_id',String(64),ForeignKey('px_users.id'),primary_key=True),Column('value',JSON,nullable=False))
receipts=Table('px_billing_party_receipts',metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('request_key',String(140),primary_key=True),Column('value',JSON,nullable=False))
