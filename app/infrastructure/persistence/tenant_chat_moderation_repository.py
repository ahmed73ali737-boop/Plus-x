"""Storage mixin for the existing chat repository; no separate conversation system."""
from sqlalchemy import select, insert, update, and_, or_, func
from app.domain.tenant_chat_moderation import POLICY_VERSION
from app.infrastructure.persistence.tables import users
from app.infrastructure.persistence.tenant_tables import tenant_memberships
from app.infrastructure.persistence.tenant_chat_tables import messages
from app.infrastructure.persistence.tenant_chat_moderation_tables import (
    reports, visibility, room_revisions, actions, consents, reviewer_grants, action_access,
)


def message_is_visible(tenant_column=messages.c.tenant_id, message_column=messages.c.id):
    return ~select(visibility.c.message_id).where(visibility.c.tenant_id == tenant_column,
        visibility.c.message_id == message_column, visibility.c.hidden.is_(True)).exists()


def message_projection():
    joined = messages.outerjoin(visibility, and_(visibility.c.tenant_id == messages.c.tenant_id,
                                                visibility.c.message_id == messages.c.id))
    return select(messages, func.coalesce(visibility.c.hidden, False).label('hidden'),
                  func.coalesce(visibility.c.revision, 0).label('visibility_revision'),
                  visibility.c.report_id.label('moderation_report_id')).select_from(joined)


def _consent_value(column, kind, appeal_revision=0):
    return select(column).where(consents.c.tenant_id == reports.c.tenant_id,
        consents.c.report_id == reports.c.id, consents.c.kind == kind,
        consents.c.appeal_revision == appeal_revision).order_by(consents.c.result_revision.desc()).limit(1).correlate(reports).scalar_subquery()


def _latest_appeal_revision():
    return func.coalesce(select(actions.c.result_revision).where(actions.c.tenant_id == reports.c.tenant_id,
        actions.c.report_id == reports.c.id, actions.c.action == 'appeal').
        order_by(actions.c.result_revision.desc()).limit(1).correlate(reports).scalar_subquery(), 0)


def eligible_grants_query(tid, ownership, owner_stamp, at):
    """Filter authority before queue pagination; no unrelated report is fetched."""
    consent_version = func.coalesce(_consent_value(consents.c.version, 'report'), reports.c.consent_version)
    consent_revision = func.coalesce(_consent_value(consents.c.result_revision, 'report'), 1)
    appeal_revision = _latest_appeal_revision()
    appeal_version = _consent_value(consents.c.version, 'appeal', appeal_revision)
    appeal_consent_revision = _consent_value(consents.c.result_revision, 'appeal', appeal_revision)
    prior_decider = (select(actions.c.id).where(actions.c.tenant_id == reports.c.tenant_id,
        actions.c.report_id == reports.c.id, actions.c.actor_id == reviewer_grants.c.reviewer_id,
        actions.c.action != 'appeal', actions.c.result_revision < reviewer_grants.c.appeal_revision).
        correlate(reports, reviewer_grants).exists())
    joined = reviewer_grants.join(reports, and_(reports.c.tenant_id == reviewer_grants.c.tenant_id,
        reports.c.id == reviewer_grants.c.report_id)).join(tenant_memberships, and_(
        tenant_memberships.c.tenant_id == reviewer_grants.c.tenant_id,
        tenant_memberships.c.user_id == reviewer_grants.c.reviewer_id,
        tenant_memberships.c.joined_at == reviewer_grants.c.reviewer_stamp)).join(users,
        users.c.id == reviewer_grants.c.reviewer_id)
    return select(reviewer_grants).select_from(joined).where(reviewer_grants.c.tenant_id == tid,
        users.c.active == 1, reviewer_grants.c.granted_by == ownership['user_id'],
        reviewer_grants.c.owner_revision == ownership['revision'], reviewer_grants.c.grantor_stamp == owner_stamp,
        reviewer_grants.c.expires_at > at, reviewer_grants.c.revoked_at.is_(None),
        reviewer_grants.c.reviewer_id != reports.c.reporter_id, reviewer_grants.c.reviewer_id != reports.c.author_id,
        consent_version == POLICY_VERSION, reviewer_grants.c.consent_revision == consent_revision,
        or_(and_(reviewer_grants.c.scope == 'report', reports.c.state != 'appealed',
                 appeal_revision < reviewer_grants.c.result_revision),
            and_(reviewer_grants.c.scope == 'appeal', reviewer_grants.c.appeal_revision == appeal_revision,
                 appeal_version == POLICY_VERSION, reviewer_grants.c.appeal_consent_revision == appeal_consent_revision,
                 ~prior_decider)))


class ChatModerationStorage:
    def message(self, tx, tid, rid, mid):
        return tx.execute(message_projection().where(messages.c.tenant_id == tid,
            messages.c.room_id == rid, messages.c.id == mid)).mappings().first()

    def report_by_key(self, tx, tid, uid, key):
        return tx.execute(select(reports).where(reports.c.tenant_id == tid,
            reports.c.reporter_id == uid, reports.c.request_key == key)).mappings().first()

    def report_by_message(self, tx, tid, mid, uid, stamp):
        return tx.execute(select(reports).where(reports.c.tenant_id == tid, reports.c.message_id == mid,
            reports.c.reporter_id == uid, reports.c.reporter_stamp == stamp)).mappings().first()

    def add_report(self, tx, row):
        tx.execute(insert(reports).values(**row))

    def report(self, tx, tid, ident):
        return tx.execute(select(reports).where(reports.c.tenant_id == tid, reports.c.id == ident)).mappings().first()

    def reports(self, tx, tid, offset, limit, status=None, *, rid=None, reporter_id=None, stamp=None):
        query = select(reports).where(reports.c.tenant_id == tid)
        if status:
            query = query.where(reports.c.state == status)
        if rid is not None:
            query = query.where(reports.c.room_id == rid)
        if reporter_id is not None:
            query = query.where(reports.c.reporter_id == reporter_id, reports.c.reporter_stamp == stamp)
        return tx.execute(query.order_by(reports.c.created_at.desc(), reports.c.id).offset(offset).limit(limit)).mappings().all()

    def update_report(self, tx, tid, ident, revision, values):
        return tx.execute(update(reports).where(reports.c.tenant_id == tid, reports.c.id == ident,
            reports.c.revision == revision).values(**values, revision=revision + 1)).rowcount == 1

    def moderation_action(self, tx, tid, uid, key):
        return tx.execute(select(actions).where(actions.c.tenant_id == tid, actions.c.actor_id == uid,
            actions.c.request_key == key)).mappings().first()

    def add_moderation_action(self, tx, row):
        tx.execute(insert(actions).values(**row))

    def moderation_history(self, tx, tid, report_id, limit):
        return tx.execute(select(actions, action_access.c.reviewer_shared, action_access.c.consent_revision,
            action_access.c.appeal_revision.label('access_appeal_revision'), action_access.c.actor_role).
            outerjoin(action_access, and_(action_access.c.tenant_id == actions.c.tenant_id,
                                         action_access.c.action_id == actions.c.id)).
            where(actions.c.tenant_id == tid, actions.c.report_id == report_id).
            order_by(actions.c.result_revision.desc()).limit(limit)).mappings().all()

    def latest_consent(self, tx, tid, ident, kind='report', appeal_revision=0):
        return tx.execute(select(consents).where(consents.c.tenant_id == tid, consents.c.report_id == ident,
            consents.c.kind == kind, consents.c.appeal_revision == appeal_revision).
            order_by(consents.c.result_revision.desc()).limit(1)).mappings().first()

    def consent_by_key(self, tx, tid, uid, key):
        return tx.execute(select(consents).where(consents.c.tenant_id == tid, consents.c.actor_id == uid,
            consents.c.request_key == key)).mappings().first()

    def add_moderation_consent(self, tx, row):
        tx.execute(insert(consents).values(**row))

    def latest_appeal(self, tx, tid, ident):
        return tx.execute(select(actions).where(actions.c.tenant_id == tid, actions.c.report_id == ident,
            actions.c.action == 'appeal').order_by(actions.c.result_revision.desc()).limit(1)).mappings().first()

    def prior_decision_actors(self, tx, tid, ident, before=None):
        query = select(actions.c.actor_id).where(actions.c.tenant_id == tid, actions.c.report_id == ident,
                                                actions.c.action != 'appeal')
        if before is not None:
            query = query.where(actions.c.result_revision < before)
        return set(tx.execute(query.distinct()).scalars())

    def author_appeal_reports(self, tx, tid, rid, mid, uid, offset, limit):
        appealed = select(actions.c.id).where(actions.c.tenant_id == reports.c.tenant_id,
            actions.c.report_id == reports.c.id, actions.c.action == 'appeal').correlate(reports).exists()
        return tx.execute(select(reports).where(reports.c.tenant_id == tid, reports.c.room_id == rid,
            reports.c.message_id == mid, reports.c.author_id == uid, appealed).
            order_by(reports.c.appealed_at.desc(), reports.c.id).offset(offset).limit(limit)).mappings().all()

    def add_moderation_action_access(self, tx, row):
        tx.execute(insert(action_access).values(**row))

    def moderation_action_access(self, tx, tid, ident):
        return tx.execute(select(action_access).where(action_access.c.tenant_id == tid,
            action_access.c.action_id == ident)).mappings().first()

    def reviewer_grant(self, tx, tid, ident):
        return tx.execute(select(reviewer_grants).where(reviewer_grants.c.tenant_id == tid,
            reviewer_grants.c.id == ident)).mappings().first()

    def reviewer_grant_by_key(self, tx, tid, uid, key, revoke=False):
        actor = reviewer_grants.c.revoked_by if revoke else reviewer_grants.c.granted_by
        request = reviewer_grants.c.revoke_request_key if revoke else reviewer_grants.c.request_key
        return tx.execute(select(reviewer_grants).where(reviewer_grants.c.tenant_id == tid,
            actor == uid, request == key)).mappings().first()

    def add_reviewer_grant(self, tx, row):
        tx.execute(insert(reviewer_grants).values(**row))

    def revoke_reviewer_grant(self, tx, tid, ident, values):
        return tx.execute(update(reviewer_grants).where(reviewer_grants.c.tenant_id == tid,
            reviewer_grants.c.id == ident, reviewer_grants.c.revoked_at.is_(None)).values(**values)).rowcount == 1

    def reviewer_grant_history(self, tx, tid, ident, offset, limit):
        return tx.execute(select(reviewer_grants).where(reviewer_grants.c.tenant_id == tid,
            reviewer_grants.c.report_id == ident).order_by(reviewer_grants.c.created_at.desc(), reviewer_grants.c.id).
            offset(offset).limit(limit)).mappings().all()

    def eligible_reviewer_grants(self, tx, tid, ownership, owner_stamp, at, *, report_id=None, reviewer_id=None):
        query = eligible_grants_query(tid, ownership, owner_stamp, at)
        if report_id is not None:
            query = query.where(reviewer_grants.c.report_id == report_id)
        if reviewer_id is not None:
            query = query.where(reviewer_grants.c.reviewer_id == reviewer_id)
        return tx.execute(query.order_by(reviewer_grants.c.created_at.desc(), reviewer_grants.c.id)).mappings().all()

    def reviewer_reports(self, tx, tid, uid, ownership, owner_stamp, at, offset, limit, status=None):
        authorized = eligible_grants_query(tid, ownership, owner_stamp, at).where(
            reviewer_grants.c.reviewer_id == uid).with_only_columns(reviewer_grants.c.report_id).correlate(None)
        query = select(reports).where(reports.c.tenant_id == tid, reports.c.id.in_(authorized))
        if status:
            query = query.where(reports.c.state == status)
        return tx.execute(query.order_by(reports.c.created_at.desc(), reports.c.id).offset(offset).limit(limit)).mappings().all()

    def set_visibility(self, tx, tid, rid, mid, report_id, expected, hidden, at):
        values = dict(tenant_id=tid, room_id=rid, message_id=mid, report_id=report_id,
                      hidden=hidden, revision=expected + 1, changed_at=at)
        if expected == 0:
            changed = tx.execute(self._insert(tx, visibility).values(**values).on_conflict_do_nothing(
                index_elements=['tenant_id', 'message_id']).returning(visibility.c.revision)).scalar_one_or_none()
        else:
            changed = tx.execute(update(visibility).where(visibility.c.tenant_id == tid,
                visibility.c.message_id == mid, visibility.c.revision == expected).values(**values).
                returning(visibility.c.revision)).scalar_one_or_none()
        if changed is None:
            return None
        room_revision = tx.execute(self._insert(tx, room_revisions).values(tenant_id=tid, room_id=rid, revision=1).
            on_conflict_do_update(index_elements=['tenant_id', 'room_id'],
                set_={'revision': room_revisions.c.revision + 1}, where=room_revisions.c.revision < 2147483647).
                returning(room_revisions.c.revision)).scalar_one_or_none()
        if room_revision is None:
            return None
        if hidden:
            # Existing dispatch holds the same tenant authority lock. Cancellation
            # retains attempts and never re-enqueues them when visibility returns.
            from app.infrastructure.persistence.tenant_channel_repository import SqlTenantChannels
            channels = SqlTenantChannels()
            channels.cancel_intents(tx, [channels.intents.c.tenant_id == tid, channels.intents.c.message_id == mid])
        return changed, room_revision

    def moderation_revision(self, tx, tid, rid):
        return tx.execute(select(room_revisions.c.revision).where(room_revisions.c.tenant_id == tid,
            room_revisions.c.room_id == rid)).scalar_one_or_none() or 0

    def moderation_changes(self, tx, tid, rid, after, limit):
        query = (message_projection().add_columns(actions.c.room_revision.label('moderation_cursor')).join(actions,
            and_(actions.c.tenant_id == messages.c.tenant_id, actions.c.message_id == messages.c.id)).where(
            actions.c.tenant_id == tid, actions.c.room_id == rid, actions.c.room_revision > after).
            order_by(actions.c.room_revision).limit(limit))
        return tx.execute(query).mappings().all()
