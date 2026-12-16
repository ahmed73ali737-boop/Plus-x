"""Schedule operations share the analytics actor/site lock; no separate job lease."""
from sqlalchemy import delete, insert, select, update
from app.infrastructure.persistence.analytics_schedule_tables import schedules


class SqlAnalyticsSchedules:
    def schedule(self, tx, owner_id, site_id, rule_id):
        row = tx.execute(select(schedules).where(schedules.c.owner_id == owner_id,
            schedules.c.site_id == site_id, schedules.c.rule_id == rule_id)).mappings().first()
        return dict(row) if row else None

    def schedules(self, tx, owner_id, site_id):
        return {row['rule_id']: dict(row) for row in tx.execute(select(schedules).where(
            schedules.c.owner_id == owner_id, schedules.c.site_id == site_id)).mappings()}

    def add_schedule(self, tx, row):
        tx.execute(insert(schedules).values(**row))

    def update_schedule(self, tx, owner_id, site_id, rule_id, revision, changes):
        return tx.execute(update(schedules).where(schedules.c.owner_id == owner_id,
            schedules.c.site_id == site_id, schedules.c.rule_id == rule_id, schedules.c.revision == revision)
            .values(**changes, revision=revision + 1).returning(schedules.c.rule_id)).first() is not None

    def pause_schedule(self, tx, owner_id, site_id, rule_id, reason, at):
        tx.execute(update(schedules).where(schedules.c.owner_id == owner_id, schedules.c.site_id == site_id,
            schedules.c.rule_id == rule_id, schedules.c.state == 'active').values(state='paused',
            next_due_at=None, updated_at=at, last_error_code=reason, revision=schedules.c.revision + 1))

    def remove_schedule(self, tx, owner_id, site_id, rule_id):
        tx.execute(delete(schedules).where(schedules.c.owner_id == owner_id,
            schedules.c.site_id == site_id, schedules.c.rule_id == rule_id))

    def due_schedules(self, tx, at, limit, after=None):
        columns = [schedules.c[key] for key in ('rule_id', 'owner_id', 'site_id', 'tenant_id', 'revision', 'next_due_at')]
        c = schedules.c
        query = select(*columns).where(c.state == 'active', c.next_due_at <= at)
        if after:
            due, rule_id = after
            query = query.where((c.next_due_at > due) | ((c.next_due_at == due) & (c.rule_id > rule_id)))
        return [dict(row) for row in tx.execute(query.order_by(c.next_due_at,c.rule_id).limit(limit)).mappings()]
