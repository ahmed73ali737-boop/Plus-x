"""Guests (global phone identity) and their per-event registrations (passes)."""
from __future__ import annotations

from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from app.domain.errors import NotFound, Unavailable, fail
from app.domain.guests import PASS_ALLOCATION_ATTEMPTS, is_event_pass, new_event_pass_number
from app.infrastructure.persistence.tables import event_guests, guests


def _joined():
    return (select(
        *[column for column in guests.c if column.name not in ('name', 'job_title', 'organization')],
        event_guests.c.name, event_guests.c.job_title, event_guests.c.organization,
        event_guests.c.id.label('event_guest_id'),
        event_guests.c.status.label('event_guest_status'),
        event_guests.c.guest_type,
        event_guests.c.pass_number,
        event_guests.c.metadata_json,
        event_guests.c.registered_at,
    ).join(event_guests, event_guests.c.guest_id == guests.c.id))


def _identity(phone, phone_hash, guest_number):
    return (guests.c.phone_e164 == phone) | (guests.c.phone_hash == phone_hash) | (guests.c.guest_number == guest_number)


class SqlGuestRepository:
    def find_by_identity(self, tx, phone, phone_hash, guest_number):
        row = tx.execute(select(guests).where(_identity(phone, phone_hash, guest_number))).mappings().first()
        return dict(row) if row else None

    def find_id_by_phone(self, tx, phone):
        return tx.execute(select(guests.c.id).where(guests.c.phone_e164 == phone)).scalar()

    def add_if_absent(self, tx, guest):
        """Insert in a savepoint so a concurrent same-phone insert becomes a lookup."""
        try:
            with tx.begin_nested():
                tx.execute(insert(guests).values(**guest))
            return True
        except IntegrityError:
            return False

    def update(self, tx, guest_id, values):
        tx.execute(update(guests).where(guests.c.id == guest_id).values(**values))

    def registration(self, tx, event_id, guest_id):
        row = tx.execute(select(event_guests).where(
            event_guests.c.event_id == event_id, event_guests.c.guest_id == guest_id)).mappings().first()
        return dict(row) if row else None

    def registration_by_id(self, tx, registration_id):
        row = tx.execute(select(event_guests).where(event_guests.c.id == registration_id)).mappings().first()
        return dict(row) if row else None

    def registrations(self, tx, event_id=None, status=None):
        query = select(event_guests)
        if event_id is not None:
            query = query.where(event_guests.c.event_id == event_id)
        if status is not None:
            query = query.where(event_guests.c.status == status)
        return [dict(row) for row in tx.execute(query).mappings().all()]

    def add_registration_if_absent(self, tx, registration):
        try:
            with tx.begin_nested():
                tx.execute(insert(event_guests).values(**registration))
            return True
        except IntegrityError:
            return False

    def update_registration(self, tx, registration_id, values):
        tx.execute(update(event_guests).where(event_guests.c.id == registration_id).values(**values))

    def update_registration_of_guest(self, tx, event_id, guest_id, values):
        tx.execute(update(event_guests).where(
            event_guests.c.event_id == event_id, event_guests.c.guest_id == guest_id).values(**values))

    def ensure_pass_number(self, tx, registration):
        """Allocate a random event pass number; concurrent callers agree on one.

        Compare-and-set on the current value inside a savepoint: the unique index
        stays the authority, and a (vanishingly unlikely) collision is retried
        without aborting the caller's import/registration transaction. The
        caller owns the transaction; read-only endpoints never mint passes.
        """
        current = dict(registration)
        for _ in range(PASS_ALLOCATION_ATTEMPTS):
            existing = current.get('pass_number')
            if is_event_pass(existing):
                return existing
            candidate = new_event_pass_number()
            condition = (event_guests.c.pass_number.is_(None) if existing is None
                         else event_guests.c.pass_number == existing)
            try:
                with tx.begin_nested():
                    changed = tx.execute(update(event_guests)
                                         .where(event_guests.c.id == current['id'], condition)
                                         .values(pass_number=candidate))
                if changed.rowcount:
                    return candidate
            except IntegrityError:
                continue
            current = self.registration_by_id(tx, current['id'])
            if current is None:
                fail('GUEST_NOT_FOUND', NotFound)
        fail('GUEST_PASS_ALLOCATION_FAILED', Unavailable)

    def backfill_pass_numbers(self, tx, event_id=None):
        """Upgrade legacy registrations; the old phone-derived pass is not kept as an alias."""
        changed = 0
        for registration in self.registrations(tx, event_id):
            if not is_event_pass(registration.get('pass_number')):
                self.ensure_pass_number(tx, registration)
                changed += 1
        return changed

    def by_pass_number(self, tx, event_id, pass_number):
        row = tx.execute(_joined().where(event_guests.c.event_id == event_id,
                                         event_guests.c.pass_number == pass_number)).mappings().first()
        return dict(row) if row else None

    def for_event(self, tx, event_id):
        query = _joined().where(event_guests.c.event_id == event_id).order_by(event_guests.c.registered_at.desc())
        return [dict(row) for row in tx.execute(query).mappings()]

    def registered_with_phone(self, tx, event_id, phone):
        query = (select(event_guests.c.id).join(guests, guests.c.id == event_guests.c.guest_id)
                 .where(event_guests.c.event_id == event_id, guests.c.phone_e164 == phone))
        return tx.execute(query).first() is not None

    def link_scope(self, tx, event_id, number):
        from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships as owners
        owner = tx.execute(select(owners.c.tenant_id).where(
            owners.c.kind == 'event', owners.c.resource_id == event_id).with_for_update()).scalar()
        registration = tx.execute(select(event_guests).where(
            event_guests.c.event_id == event_id, event_guests.c.pass_number == number,
            event_guests.c.status.in_(('registered', 'active')),
            event_guests.c.guest_id.in_(select(guests.c.id).where(guests.c.status == 'active'))
        ).with_for_update()).mappings().first()
        from app.infrastructure.persistence.resource_ownership_tables import link_generations
        generation = tx.execute(select(link_generations.c.generation).where(
            link_generations.c.event_id == event_id)).scalar()
        return dict(registration, tenant_id=owner, generation=generation) if registration else None

    def link_choice(self, tx, pair_key):
        from app.infrastructure.persistence.tables import guest_link_choices as choices
        # Anchor on the first immutable choice, then read the latest committed
        # revision after any wait. A withdrawal code has no pass rows to lock.
        tx.execute(select(choices.c.revision).where(choices.c.pair_key == pair_key,
                   choices.c.revision == 1).with_for_update()).first()
        return tx.execute(select(choices).where(choices.c.pair_key == pair_key)
                          .order_by(choices.c.revision.desc()).limit(1)).mappings().first()

    def link_history(self, tx, pair_key, before):
        from app.infrastructure.persistence.tables import guest_link_choices as choices
        c = choices.c
        from app.infrastructure.persistence.tables import guest_link_terms as terms
        query = select(c.revision,c.decision,c.created_at,terms.c.expires_at).outerjoin(terms,
            (c.pair_key==terms.c.pair_key) & (c.revision==terms.c.revision)).where(c.pair_key==pair_key)
        if before is not None:
            query = query.where(c.revision<before)
        return tx.execute(query.order_by(c.revision.desc()).limit(11)).mappings().all()

    def append_choice(self, tx, values):
        from app.infrastructure.persistence.tables import guest_link_choices
        tx.execute(insert(guest_link_choices).values(**values))

    def withdrawal_record(self, tx, pair_key, revision):
        from app.infrastructure.persistence.tables import link_withdrawal_codes as codes
        return tx.execute(select(codes.c.code_hash, codes.c.issued_at).where(
            codes.c.pair_key == pair_key, codes.c.revision == revision
        ).with_for_update()).mappings().first()

    def cancel_withdrawal_code(self, tx, pair_key, revision, code_hash):
        from app.infrastructure.persistence.tables import link_withdrawal_codes as codes
        return tx.execute(codes.delete().where(codes.c.pair_key == pair_key,
            codes.c.revision == revision, codes.c.code_hash == code_hash)).rowcount == 1

    def replace_withdrawal_code(self, tx, values):
        from app.infrastructure.persistence.tables import link_withdrawal_codes as codes
        from sqlalchemy.dialects.postgresql import insert as pg
        from sqlalchemy.dialects.sqlite import insert as lite
        stmt=(pg if tx.dialect.name=='postgresql' else lite)(codes).values(**values)
        tx.execute(stmt.on_conflict_do_update(index_elements=['pair_key','revision'],
            set_={k:values[k] for k in ('code_hash','issued_at')}))

    def withdraw_by_code(self, tx, code_hash, at):
        from app.infrastructure.persistence.tables import guest_link_choices, link_withdrawal_codes as codes
        from app.infrastructure.persistence.tenant_repository import insert_once
        row=tx.execute(select(codes).where(codes.c.code_hash==code_hash)).mappings().first()
        if not row:
            return
        # All paths lock the consent before the code. A newer grant cannot be
        # revoked by an older code, including across concurrent withdrawals.
        current=self.link_choice(tx,row['pair_key'])
        if current['revision']!=row['revision'] or current['decision']!='grant':
            return
        if not tx.execute(select(codes.c.revision).where(codes.c.code_hash==code_hash).with_for_update()).first():
            return
        insert_once(tx, guest_link_choices,dict(pair_key=row['pair_key'],revision=row['revision']+1,
            decision='withdraw',created_at=at),['pair_key','revision'])

    def link_term(self, tx, pair_key, revision):
        from app.infrastructure.persistence.tables import guest_link_terms as terms
        return tx.execute(select(terms).where(terms.c.pair_key==pair_key,
                          terms.c.revision==revision)).mappings().first()

    def add_link_term(self, tx, values):
        from app.infrastructure.persistence.tables import guest_link_terms
        tx.execute(insert(guest_link_terms).values(**values))

    def mark_guest_withdrawal(self, tx, request_hash, at):
        from app.infrastructure.persistence.tables import guest_withdrawal_receipts
        from app.infrastructure.persistence.tenant_repository import insert_once
        return insert_once(tx,guest_withdrawal_receipts,dict(request_hash=request_hash,processed_at=at),
                           ['request_hash'])

    def peer_scopes(self, tx, guest_id, source_id, after):
        # Never select a peer's name, pass, phone, profile, or bearer credential.
        from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships as owners
        c = event_guests.c
        from app.infrastructure.persistence.resource_ownership_tables import link_generations as generations
        statement = select(c.id,c.guest_id,c.event_id,owners.c.tenant_id,generations.c.generation).select_from(
            event_guests).outerjoin(generations,generations.c.event_id==c.event_id).outerjoin(owners,
            (owners.c.kind=='event') & (owners.c.resource_id==c.event_id)).where(
            c.guest_id==guest_id, c.event_id!=source_id, c.id>after).order_by(c.id).limit(100)
        return tx.execute(statement).mappings().all()

    def linked_pairs(self, tx, keys):
        from app.infrastructure.persistence.tables import guest_link_choices as choices
        return tx.execute(select(choices.c.pair_key).where(choices.c.revision==1,
                          choices.c.pair_key.in_(keys)).order_by(choices.c.pair_key)).scalars().all()
