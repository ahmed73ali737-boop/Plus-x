"""Single consented intentions; historical rows are retained for replay."""
from sqlalchemy import Column, ForeignKey, String, Table, JSON, UniqueConstraint, Index
from app.infrastructure.persistence.tables import metadata

renewals = Table('px_tenant_renewals', metadata,
    Column('id', String(64), primary_key=True),
    Column('tenant_id', String(64), ForeignKey('px_tenants.id'), nullable=False),
    Column('request_key', String(140), nullable=False),
    Column('status', String(16), nullable=False),
    Column('value', JSON, nullable=False),
    UniqueConstraint('tenant_id','request_key',name='px_tenant_renewal_request'))
Index('px_tenant_renewals_tenant',renewals.c.tenant_id)
