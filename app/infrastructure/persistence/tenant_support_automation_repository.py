"""Durable opt-in consent and one escalation receipt per tenant/ticket/deadline."""
import json
import hashlib
from sqlalchemy import (Column, ForeignKey, ForeignKeyConstraint, Integer, String, Table,
                        Text, CheckConstraint, Index, select, insert, update)
from app.infrastructure.persistence.tables import metadata
from app.infrastructure.persistence.tenant_support_tables import tickets
from app.infrastructure.persistence.tenant_support_policy_repository import SqlTenantSupportPolicy

configs=Table('px_tenant_support_automation',metadata,
    Column('tenant_id',String(64),ForeignKey('px_tenants.id'),primary_key=True),
    Column('revision',Integer,nullable=False),Column('enabled',Integer,nullable=False),
    Column('config',Text,nullable=False),Column('updated_at',String(64),nullable=False),
    Column('last_checked_at',String(64)),Column('last_processed',Integer),
    Column('last_attempt_at',String(64)),Column('last_error',Integer,nullable=False,server_default='0'),
    CheckConstraint('revision > 0'),CheckConstraint('enabled IN (0,1)'))
Index('px_support_automation_queue',configs.c.enabled,configs.c.last_attempt_at,configs.c.tenant_id)
receipts=Table('px_tenant_support_escalations',metadata,
    Column('tenant_id',String(64),primary_key=True),Column('ticket_id',String(64),primary_key=True),
    Column('due_at',String(64),primary_key=True),Column('config_revision',Integer,nullable=False),
    Column('created_at',String(64),nullable=False),
    ForeignKeyConstraint(['tenant_id','ticket_id'],['px_tenant_support_tickets.tenant_id','px_tenant_support_tickets.id']))


class SqlTenantSupportAutomation(SqlTenantSupportPolicy):
    # Operation receipts share the policy's request-key namespace; action hashes differ.
    def consent_token(self,tx,tenant_id,owner):
        # Bind the form to the generations it displayed, without exposing timestamps.
        from app.infrastructure.persistence.tenant_tables import tenant_memberships as members
        from app.infrastructure.persistence.tables import users
        rows=tx.execute(select(members.c.user_id,members.c.joined_at,users.c.active).join(
            users,users.c.id==members.c.user_id).where(members.c.tenant_id==tenant_id)
            .order_by(members.c.user_id)).all()
        data=[owner['user_id'],owner['revision'],[list(row) for row in rows]]
        return hashlib.sha256(json.dumps(data,separators=(',',':')).encode()).hexdigest()

    def get(self,tx,tenant_id):
        row=tx.execute(select(configs).where(configs.c.tenant_id==tenant_id)).mappings().first()
        return {**json.loads(row['config']), 'revision':row['revision'],
                'last_checked_at':row['last_checked_at'],'last_processed':row['last_processed'],'last_attempt_at':row['last_attempt_at'],'last_error':bool(row['last_error'])} if row else dict(
                    enabled=False,delay_minutes=0,assignee_id=None,revision=0,last_checked_at=None,last_processed=None,last_attempt_at=None,last_error=False)

    def save(self,tx,tenant_id,config,revision,at):
        values=dict(revision=revision+1,enabled=int(config['enabled']),config=json.dumps(config),
                    updated_at=at,last_checked_at=None,last_processed=None,last_attempt_at=None,last_error=0)
        statement=update(configs).where(configs.c.tenant_id==tenant_id) if revision else insert(configs).values(tenant_id=tenant_id)
        tx.execute(statement.values(**values))

    def candidates(self,tx,tenant_id,cutoff):
        done=select(receipts.c.ticket_id).where(receipts.c.tenant_id==tickets.c.tenant_id,
            receipts.c.ticket_id==tickets.c.id,receipts.c.due_at==tickets.c.due_at).exists()
        return tx.execute(select(tickets).where(tickets.c.tenant_id==tenant_id,
            tickets.c.state!='closed',tickets.c.priority!='urgent',tickets.c.due_at<cutoff,~done)
            .order_by(tickets.c.due_at,tickets.c.id).limit(20)).mappings().all()

    def escalated(self,tx,tenant_id,row,revision,at):
        tx.execute(insert(receipts).values(tenant_id=tenant_id,ticket_id=row['id'],due_at=row['due_at'],
                                          config_revision=revision,created_at=at))

    def checked(self,tx,tenant_id,at,processed):
        tx.execute(update(configs).where(configs.c.tenant_id==tenant_id).values(last_checked_at=at,last_processed=processed,last_attempt_at=at,last_error=0))

    def failed(self,tx,tenant_id,at):
        tx.execute(update(configs).where(configs.c.tenant_id==tenant_id).values(last_attempt_at=at,last_error=1))

    def pending(self,tx,limit):
        return tx.execute(select(configs.c.tenant_id).where(configs.c.enabled==1).order_by(
            configs.c.last_attempt_at.asc().nullsfirst(),configs.c.tenant_id).limit(limit)).scalars().all()
