"""Append-only audit log."""
from __future__ import annotations

from sqlalchemy import and_, insert, or_, select

from app.infrastructure.persistence.tables import audit


class SqlAuditLog:
    def add(self, tx, row):
        tx.execute(insert(audit).values(**row))

    def recent(self, tx, limit, *, site_id=None, site_ids=None, unscoped_actions=()):
        query = select(audit).order_by(audit.c.at.desc()).limit(limit)
        if site_id is not None:
            query = query.where(audit.c.site_id == site_id)
        elif site_ids is not None:
            query = query.where(or_(audit.c.site_id.in_(site_ids), and_(
                audit.c.site_id.is_(None), audit.c.action.in_(unscoped_actions),
                audit.c.details['tenant_id'].as_string().is_(None))))
        return [dict(row) for row in tx.execute(query).mappings()]

    def account_activity(self, tx, user_id, actions, limit):
        query = (select(audit.c.action, audit.c.at)
                 .where(audit.c.user_id == user_id, audit.c.action.in_(actions))
                 .order_by(audit.c.at.desc(), audit.c.id.desc()).limit(limit))
        return [dict(row) for row in tx.execute(query).mappings()]

    def tenant_activity(self, tx, tenant_id, actions, limit, action, actor_id, before_at, before_id):
        query = select(audit.c.id, audit.c.user_id, audit.c.action, audit.c.at, audit.c.details).where(
            audit.c.site_id.is_(None), audit.c.details['tenant_id'].as_string() == tenant_id,
            audit.c.action.in_(actions))
        if action is not None:
            query = query.where(audit.c.action == action)
        if actor_id is not None:
            query = query.where(audit.c.user_id == actor_id)
        if before_at is not None:
            query = query.where(or_(audit.c.at < before_at,
                                   and_(audit.c.at == before_at, audit.c.id < before_id)))
        return tx.execute(query.order_by(audit.c.at.desc(), audit.c.id.desc()).limit(limit)).mappings().all()
