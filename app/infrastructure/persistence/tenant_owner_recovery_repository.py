"""SQL storage for recovery; no room/file or provider access is implemented here."""
from sqlalchemy import select, insert, update, and_, or_

from app.infrastructure.persistence.tables import users, notifications
from app.infrastructure.persistence.tenant_tables import (
    tenants, tenant_memberships as members, tenant_ownerships as owners, tenant_ownership_transfers as transfers,
    tenant_invitations as invitations,
)
from app.infrastructure.persistence.tenant_owner_recovery_tables import cases, attestations, actions


class SqlTenantOwnerRecovery:
    def ownership_hint(self, tx, tenant_id):
        return tx.execute(select(owners).where(owners.c.tenant_id == tenant_id)).mappings().first()

    def lock_users(self, tx, user_ids):
        from app.infrastructure.persistence.authority_epochs import generations
        rows = tx.execute(select(users).where(users.c.id.in_(sorted(set(user_ids)))).
                          order_by(users.c.id).with_for_update()).mappings().all()
        epochs = generations(tx, [('user', row['id']) for row in rows])
        return {row['id']: {**row, 'authority_epoch': epochs.get(('user', row['id']), 0)} for row in rows}

    def get(self, tx, ident):
        return tx.execute(select(cases).where(cases.c.id == ident)).mappings().first()

    def by_key(self, tx, tenant_id, uid, key):
        return tx.execute(select(cases).where(cases.c.tenant_id == tenant_id, cases.c.requester_id == uid,
            cases.c.request_key == key)).mappings().first()

    def active_case(self, tx, tenant_id):
        return tx.execute(select(cases).where(cases.c.tenant_id == tenant_id,
            cases.c.active_slot == 'active')).mappings().first()

    def add_case(self, tx, row):
        tx.execute(insert(cases).values(**row))

    def update_case(self, tx, ident, expected, values):
        return tx.execute(update(cases).where(cases.c.id == ident, cases.c.revision == expected).
            values(**values, revision=expected + 1)).rowcount == 1

    def listing(self, tx, uid, offset, limit, *, tenant_id=None, platform=False, status=None):
        query = (select(cases, tenants.c.name.label('tenant_name')).join(tenants, tenants.c.id == cases.c.tenant_id).
                 join(owners, owners.c.tenant_id == cases.c.tenant_id))
        membership = select(members.c.user_id).where(members.c.tenant_id == cases.c.tenant_id,
            members.c.user_id == uid).correlate(cases).exists()
        past_membership = select(invitations.c.id).where(invitations.c.tenant_id == cases.c.tenant_id,
            invitations.c.accepted_by == uid).correlate(cases).exists()
        if platform:
            query = query.where(~membership, ~past_membership, tenants.c.owner_user_id != uid, owners.c.user_id != uid,
                cases.c.requester_id != uid, cases.c.successor_id != uid, cases.c.owner_id != uid)
        else:
            stamp = select(members.c.joined_at).where(members.c.tenant_id == cases.c.tenant_id,
                members.c.user_id == uid).correlate(cases).scalar_subquery()
            query = query.where(cases.c.tenant_id == tenant_id, or_(owners.c.user_id == uid,
                and_(cases.c.requester_id == uid, cases.c.requester_stamp == stamp),
                and_(cases.c.successor_id == uid, cases.c.successor_stamp == stamp),
                and_(cases.c.owner_id == uid, cases.c.owner_stamp == stamp)))
        if status:
            query = query.where(cases.c.state == status)
        return tx.execute(query.order_by(cases.c.created_at.desc(), cases.c.id).offset(offset).limit(limit)).mappings().all()

    def member_stamp(self, tx, tenant_id, uid):
        return tx.execute(select(members.c.joined_at).where(members.c.tenant_id == tenant_id,
            members.c.user_id == uid)).scalar_one_or_none()

    def staff_conflict(self, tx, tenant_id, uid):
        creator = tx.execute(select(tenants.c.owner_user_id).where(tenants.c.id == tenant_id)).scalar_one_or_none()
        current = tx.execute(select(owners.c.user_id).where(owners.c.tenant_id == tenant_id)).scalar_one_or_none()
        former_member = tx.execute(select(invitations.c.id).where(invitations.c.tenant_id == tenant_id,
            invitations.c.accepted_by == uid).limit(1)).first() is not None
        return uid in (creator, current) or former_member or self.member_stamp(tx, tenant_id, uid) is not None

    def later_transfer_exists(self, tx, tenant_id, created_at):
        return tx.execute(select(transfers.c.id).where(transfers.c.tenant_id == tenant_id,
            transfers.c.created_at >= created_at).limit(1)).first() is not None

    def objection_hold(self, tx, tenant_id, owner_id, owner_revision):
        return tx.execute(select(cases.c.id).where(cases.c.tenant_id == tenant_id, cases.c.owner_id == owner_id,
            cases.c.owner_revision == owner_revision, cases.c.objected_at.is_not(None)).limit(1)).scalar_one_or_none()

    def add_attestation(self, tx, row):
        tx.execute(insert(attestations).values(**row))

    def attestation(self, tx, tenant_id, case_id, ident):
        if not ident:
            return None
        return tx.execute(select(attestations).where(attestations.c.tenant_id == tenant_id,
            attestations.c.case_id == case_id, attestations.c.id == ident)).mappings().first()

    def receipt(self, tx, tenant_id, uid, key):
        return tx.execute(select(actions).where(actions.c.tenant_id == tenant_id,
            actions.c.actor_id == uid, actions.c.request_key == key)).mappings().first()

    def action(self, tx, tenant_id, case_id, ident):
        if not ident:
            return None
        return tx.execute(select(actions).where(actions.c.tenant_id == tenant_id,
            actions.c.case_id == case_id, actions.c.id == ident)).mappings().first()

    def add_action(self, tx, row):
        tx.execute(insert(actions).values(**row))

    def history(self, tx, tenant_id, case_id, limit=100):
        return tx.execute(select(actions).where(actions.c.tenant_id == tenant_id, actions.c.case_id == case_id).
            order_by(actions.c.result_revision.desc()).limit(limit)).mappings().all()

    def participant_actor_ids(self, tx, tenant_id, case_id):
        return set(tx.execute(select(actions.c.actor_id).where(actions.c.tenant_id == tenant_id,
            actions.c.case_id == case_id).distinct()).scalars())

    def notification_exists(self, tx, ident, uid):
        return bool(ident and tx.execute(select(notifications.c.id).where(notifications.c.id == ident,
            notifications.c.user_id == uid)).first())

    def apply_owner(self, tx, row):
        return tx.execute(update(owners).where(owners.c.tenant_id == row['tenant_id'], owners.c.user_id == row['owner_id'],
            owners.c.revision == row['owner_revision'], owners.c.state == 'active',
            owners.c.state_revision == row['state_revision']).values(user_id=row['successor_id'],
            revision=row['owner_revision'] + 1)).rowcount == 1
