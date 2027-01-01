"""Gate persistence: GuestPresence aggregate rows and the scan (check-in) log."""
from __future__ import annotations

from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.domain.gate import GuestPresence
from app.infrastructure.persistence.tables import guest_checkins, guest_presence, gate_reviews


def _key(event_id, guest_id):
    return (guest_presence.c.event_id == event_id, guest_presence.c.guest_id == guest_id)


class SqlPresenceRepository:
    def get(self, tx, event_id, guest_id):
        row = tx.execute(select(guest_presence).where(*_key(event_id, guest_id))).mappings().first()
        return GuestPresence.from_record(dict(row)) if row else None

    def add_if_absent(self, tx, presence):
        try:
            with tx.begin_nested():
                tx.execute(insert(guest_presence).values(**presence.to_record()))
            return presence
        except IntegrityError:
            current = self.get(tx, presence.event_id, presence.guest_id)
            if current is None:
                raise
            return current

    def lock(self, tx, event_id, guest_id):
        """Serialize all scans of one ticket (row lock on PostgreSQL, writer lock on SQLite)."""
        tx.execute(select(guest_presence).where(*_key(event_id, guest_id)).with_for_update()).first()

    def save(self, tx, presence, transition):
        """Persist an accepted transition.

        Anti-passback transitions are applied with a conditional UPDATE on the
        state the domain decided against (optimistic-concurrency defence): a
        concurrent scan that already moved the guest makes this return False.
        """
        conditions = list(_key(presence.event_id, presence.guest_id))
        if transition.guarded:
            conditions.append(guest_presence.c.state == transition.expected_state)
        result = tx.execute(update(guest_presence).where(*conditions).values(
            state=presence.state,
            last_scan_id=presence.last_scan_id,
            last_direction=presence.last_direction,
            last_checkpoint=presence.last_checkpoint,
            updated_at=presence.updated_at,
        ))
        return result.rowcount == 1 or not transition.guarded

    def for_event(self, tx, event_id):
        rows = tx.execute(select(guest_presence).where(guest_presence.c.event_id == event_id)).mappings()
        return {row['guest_id']: dict(row) for row in rows}


class SqlCheckinLog:
    def get(self, tx, scan_id):
        row = tx.execute(select(guest_checkins).where(guest_checkins.c.id == scan_id)).mappings().first()
        return dict(row) if row else None

    def add_if_absent(self, tx, scan):
        try:
            with tx.begin_nested():
                tx.execute(insert(guest_checkins).values(**scan))
            return True
        except IntegrityError:
            return False

    def for_event(self, tx, event_id, *, newest_first, limit=None):
        order = guest_checkins.c.scanned_at.desc() if newest_first else guest_checkins.c.scanned_at.asc()
        query = select(guest_checkins).where(guest_checkins.c.event_id == event_id).order_by(order)
        if limit is not None:
            query = query.limit(limit)
        return [dict(row) for row in tx.execute(query).mappings()]

    def event_counts(self, tx, event_id):
        def count(table, *filters):
            return select(func.count()).select_from(table).where(
                table.c.event_id == event_id, *filters).scalar_subquery()

        query = select(
            count(guest_presence, guest_presence.c.state == 'inside').label('inside_count'),
            count(guest_checkins).label('total_checkins'),
            count(gate_reviews, gate_reviews.c.reviewed_at.is_(None)).label('pending_reviews'),
        )
        return dict(tx.execute(query).mappings().one())

    def open_review(self, tx, row):
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        cols = gate_reviews.c
        keys = ('event_id', 'device_id', 'scan_id', 'checkpoint')
        stmt = pg_insert if tx.dialect.name == 'postgresql' else sqlite_insert
        tx.execute(stmt(gate_reviews).values(**row).on_conflict_do_nothing(index_elements=keys))
        return dict(tx.execute(select(cols.id, cols.reviewed_at).where(
            *(cols[k] == row[k] for k in keys))).mappings().one())

    def sync_reviews(self, tx, event_id, device_id, allowed, ack, known, after, at):
        c = gate_reviews.c
        scope = [c.event_id == event_id]
        if allowed is not None:
            scope.append(c.checkpoint.in_(allowed))
        changed = []
        if ack:
            changed = list(tx.execute(update(gate_reviews).where(
                *scope, c.id.in_(ack), c.reviewed_at.is_(None)
            ).values(reviewed_at=at, reviewed_by=device_id).returning(c.id)).scalars())
        reviewed = {}
        if known or ack:
            reviewed = dict(tx.execute(select(c.id, c.reviewed_at).where(
                *scope, c.id.in_(known + ack), c.reviewed_at.is_not(None))).all())
        fields = (c.id, c.checkpoint, c.direction, c.status, c.suffix, c.created_at)
        rows = tx.execute(select(*fields).where(*scope, c.reviewed_at.is_(None),
            c.id > after).order_by(c.id).limit(21)).mappings().all()
        return {'items': [dict(r) for r in rows[:20]], 'next': rows[19]['id'] if len(rows)>20 else None,
                'reviewed': reviewed, 'changed': changed}
