"""Standalone support policy store; tables join the application's shared metadata."""
import json
from sqlalchemy import Column, ForeignKey, Integer, String, Table, Text, CheckConstraint, select, insert, update
from app.infrastructure.persistence.tables import metadata
from app.domain.tenant_support_policy import default

policies=Table('px_tenant_support_policies',metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('revision',Integer,nullable=False), Column('config',Text,nullable=False),
    Column('updated_at',String(64),nullable=False),CheckConstraint('revision > 0'))
operations=Table('px_tenant_support_policy_operations',metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('actor_id',String(64),ForeignKey('px_users.id'),primary_key=True),
    Column('request_key',String(96),primary_key=True),
    Column('request_hash',String(64),nullable=False), Column('result',Text,nullable=False),
    Column('created_at',String(64),nullable=False))


class SqlTenantSupportPolicy:
    def get(self,tx,tenant_id):
        row=tx.execute(select(policies).where(policies.c.tenant_id==tenant_id)).mappings().first()
        return {**json.loads(row['config']),'revision':row['revision']} if row else default()

    def save(self,tx,tenant_id,config,revision,at):
        values=dict(revision=revision+1,config=json.dumps(config),updated_at=at)
        if revision:
            tx.execute(update(policies).where(policies.c.tenant_id==tenant_id,policies.c.revision==revision).values(**values))
        else:
            tx.execute(insert(policies).values(tenant_id=tenant_id,**values))
        return {**config,'revision':revision+1}

    def replay(self,tx,tenant_id,actor_id,key):
        return tx.execute(select(operations).where(operations.c.tenant_id==tenant_id,
            operations.c.actor_id==actor_id,operations.c.request_key==key)).mappings().first()

    def record(self,tx,tenant_id,actor_id,key,fingerprint,result,at):
        tx.execute(insert(operations).values(tenant_id=tenant_id,actor_id=actor_id,request_key=key,
            request_hash=fingerprint,result=json.dumps(result),created_at=at))
