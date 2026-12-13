from sqlalchemy import select, insert, update
from app.infrastructure.persistence.subscription_reminder_tables import settings, settings_receipts, events, attempts
from app.infrastructure.persistence.tenant_repository import insert_once
from app.infrastructure.persistence.tables import users


class SqlSubscriptionReminders:
    def get(self, tx, tenant_id):
        return tx.execute(select(settings.c.value).where(settings.c.tenant_id == tenant_id)).scalar_one_or_none()

    def save(self, tx, tenant_id, value):
        row = dict(tenant_id=tenant_id, revision=value['revision'], enabled=value['enabled'], value=value)
        if not insert_once(tx, settings, row, ['tenant_id']):
            tx.execute(update(settings).where(settings.c.tenant_id == tenant_id).values(**row))

    def receipt(self, tx, tenant_id, key):
        return tx.execute(select(settings_receipts.c.value).where(settings_receipts.c.tenant_id == tenant_id, settings_receipts.c.request_key == key)).scalar_one_or_none()

    def add_receipt(self, tx, tenant_id, key, value):
        tx.execute(insert(settings_receipts).values(tenant_id=tenant_id, request_key=key, value=value))

    def event(self, tx, tenant_id, key):
        return tx.execute(select(events.c.value).where(events.c.tenant_id == tenant_id, events.c.event_key == key)).scalar_one_or_none()

    def add_event(self, tx, tenant_id, value):
        tx.execute(insert(events).values(tenant_id=tenant_id, event_key=value['event_key'], created_at=value['created_at'], value=value))

    def add_attempt(self, tx, tenant_id, value):
        tx.execute(insert(attempts).values(id=value['id'], tenant_id=tenant_id, created_at=value['created_at'], value=value))

    def history(self, tx, tenant_id, after, limit):
        rows = tx.execute(select(events.c.event_key, events.c.value).where(events.c.tenant_id == tenant_id, events.c.event_key > after).order_by(events.c.event_key).limit(limit + 1)).all()
        recent = tx.execute(select(attempts.c.value).where(attempts.c.tenant_id == tenant_id).order_by(attempts.c.created_at.desc(), attempts.c.id.desc()).limit(20)).scalars().all()
        return dict(events=[r.value for r in rows[:limit]], next_after=rows[limit - 1].event_key if len(rows) > limit else None,
                    attempts=list(recent))

    def candidates(self, tx, after, limit):
        return list(tx.execute(select(settings.c.tenant_id).where(settings.c.enabled.is_(True), settings.c.tenant_id > after).order_by(settings.c.tenant_id).limit(limit)).scalars())

    def lock_actor(self, tx, user_id):
        return tx.execute(select(users.c.id, users.c.active).where(users.c.id == user_id).with_for_update()).mappings().first()
