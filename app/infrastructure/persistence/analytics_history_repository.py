"""SQL adapter with per-owner/site mutation serialization on both supported DBs."""
from sqlalchemy import and_, case, delete, func, insert, or_, select, update
from app.infrastructure.persistence.analytics_history_tables import events, locks, rules, snapshots, handoffs
from app.infrastructure.persistence.tenant_closure_tables import closures
from app.infrastructure.persistence.tenant_repository import insert_once
from app.infrastructure.persistence.analytics_schedule_repository import SqlAnalyticsSchedules


def owner_scope(table, owner_id, site_id):
    return and_(table.c.owner_id == owner_id, table.c.site_id == site_id)


def snapshot_held(table=snapshots):
    # Use the artifact's recorded tenant, including after resource remapping.
    # SQL NULL never matches a tenant hold, preserving platform retention.
    return select(closures.c.tenant_id).where(closures.c.tenant_id == table.c.tenant_id,
                                             closures.c.legal_hold == 1).exists()


class SqlAnalyticsHistory(SqlAnalyticsSchedules):
    def authority_generations(self, tx, owner_id, site_ids, organization_ids):
        from app.infrastructure.persistence.authority_epochs import generations, membership_subject
        from app.infrastructure.persistence.tables import assignments, event_participations

        subjects = {('user', owner_id)}
        assignment_ids = tx.execute(select(assignments.c.id).where(assignments.c.user_id == owner_id,
            assignments.c.site_id.in_(site_ids))).scalars()
        subjects.update(('assignment', ident) for ident in assignment_ids)
        participations = tx.execute(select(event_participations.c.id, event_participations.c.organization_id).where(or_(
            event_participations.c.agency_site_id.in_(site_ids),
            and_(event_participations.c.event_id.in_(site_ids), event_participations.c.organization_id.in_(organization_ids))
        ))).mappings().all()
        organizations = set(organization_ids) | {row['organization_id'] for row in participations}
        subjects.update(('participation', row['id']) for row in participations)
        subjects.update(('organization', ident) for ident in organizations)
        subjects.update(('membership', membership_subject(ident, owner_id)) for ident in organizations)
        current = generations(tx, sorted(subjects))
        return [[kind, ident, current.get((kind, ident), 0)] for kind, ident in sorted(subjects)]

    def snapshot_tenant_ids(self, tx, owner_id, site_id):
        scopes = [select(t.c.tenant_id).where(owner_scope(t, owner_id, site_id),
                  t.c.tenant_id.is_not(None)) for t in (snapshots, events)]
        return sorted(tx.execute(scopes[0].union(scopes[1])).scalars())

    def snapshot_retention(self, tx, owner_id, site_id, tenant_id):
        count, held = tx.execute(select(func.count(), func.coalesce(func.sum(case((snapshot_held(), 1), else_=0)), 0))
            .select_from(snapshots).where(owner_scope(snapshots, owner_id, site_id))).one()
        current_held = tenant_id is not None and tx.execute(select(closures.c.tenant_id).where(
            closures.c.tenant_id == tenant_id, closures.c.legal_hold == 1)).first() is not None
        return {'retained_count': count, 'held_count': held, 'current_tenant_held': current_held,
                'legal_hold': current_held or held > 0}

    def lock(self, tx, owner_id, site_id):
        insert_once(tx, locks, {'owner_id': owner_id, 'site_id': site_id, 'revision': 0}, ['owner_id', 'site_id'])
        # An UPDATE obtains a write lock in SQLite too, before reading cooldown
        # or quota state. PostgreSQL holds the same row lock until commit.
        return tx.execute(update(locks).where(owner_scope(locks, owner_id, site_id))
                          .values(revision=locks.c.revision + 1).returning(locks.c.revision)).scalar_one()

    def prune(self, tx, owner_id, site_id, at, event_cutoff, snapshot_limit, event_limit):
        tx.execute(delete(snapshots).where(owner_scope(snapshots, owner_id, site_id),
                                          snapshots.c.expires_at <= at, ~snapshot_held()))
        tx.execute(delete(events).where(owner_scope(events, owner_id, site_id), events.c.created_at < event_cutoff, ~snapshot_held(events)))
        for table, limit in ((snapshots, snapshot_limit), (events, event_limit)):
            retained = list(tx.execute(select(table.c.id).where(owner_scope(table, owner_id, site_id))
                                      .order_by(table.c.sequence.desc()).limit(limit)).scalars())
            statement = delete(table).where(owner_scope(table, owner_id, site_id), table.c.id.not_in(retained))
            tx.execute(statement.where(~snapshot_held(table)))

    def snapshots(self, tx, owner_id, site_id, scope_hash, at, limit):
        columns = [snapshots.c[name] for name in ('id', 'title', 'filters', 'schema_version', 'size_bytes', 'created_at', 'expires_at')]
        columns.append(snapshot_held().label('legal_hold'))
        columns.append(snapshots.c.tenant_id.is_(None).label('unmapped'))
        return [dict(row) for row in tx.execute(select(*columns).where(owner_scope(snapshots, owner_id, site_id),
            snapshots.c.scope_hash == scope_hash, snapshots.c.expires_at > at)
            .order_by(snapshots.c.sequence.desc()).limit(limit)).mappings()]

    def snapshot(self, tx, owner_id, site_id, ident):
        row = tx.execute(select(snapshots, snapshot_held().label('legal_hold')).where(
            owner_scope(snapshots, owner_id, site_id), snapshots.c.id == ident)).mappings().first()
        return dict(row) if row else None

    def snapshot_by_key(self, tx, owner_id, site_id, request_key):
        row = tx.execute(select(snapshots, snapshot_held().label('legal_hold')).where(
            owner_scope(snapshots, owner_id, site_id), snapshots.c.request_key == request_key)).mappings().first()
        return dict(row) if row else None

    def add_snapshot(self, tx, row):
        tx.execute(insert(snapshots).values(**row))

    def delete_snapshot(self, tx, owner_id, site_id, ident):
        return tx.execute(delete(snapshots).where(owner_scope(snapshots, owner_id, site_id),
            snapshots.c.id == ident, ~snapshot_held()).returning(snapshots.c.id)).first() is not None

    def rules(self, tx, owner_id, site_id, scope_hash=None):
        query = select(rules).where(owner_scope(rules, owner_id, site_id))
        if scope_hash is not None:
            query = query.where(rules.c.scope_hash == scope_hash)
        return [dict(row) for row in tx.execute(query.order_by(rules.c.created_at.desc(), rules.c.id.desc())).mappings()]

    def rule(self, tx, owner_id, site_id, ident):
        row = tx.execute(select(rules).where(owner_scope(rules, owner_id, site_id), rules.c.id == ident)).mappings().first()
        return dict(row) if row else None

    def rule_by_key(self, tx, owner_id, site_id, request_key):
        row = tx.execute(select(rules).where(owner_scope(rules, owner_id, site_id), rules.c.request_key == request_key)).mappings().first()
        return dict(row) if row else None

    def add_rule(self, tx, row):
        tx.execute(insert(rules).values(**row))

    def update_rule(self, tx, owner_id, site_id, ident, expected_revision, changes):
        return tx.execute(update(rules).where(owner_scope(rules, owner_id, site_id), rules.c.id == ident,
            rules.c.revision == expected_revision).values(**changes, revision=expected_revision + 1).returning(rules.c.id)).first() is not None

    def delete_rule(self, tx, owner_id, site_id, ident, expected_revision):
        return tx.execute(delete(rules).where(owner_scope(rules, owner_id, site_id), rules.c.id == ident,
            rules.c.revision == expected_revision).returning(rules.c.id)).first() is not None

    def events(self, tx, owner_id, site_id, scope_hash, cutoff, limit):
        # Held rows beyond the normal history window remain private even after a scope change.
        window = select(events.c.id).where(owner_scope(events, owner_id, site_id),
            events.c.created_at >= cutoff).order_by(events.c.sequence.desc()).limit(limit).subquery()
        query = select(events, handoffs.c.state.label('handoff_state'), handoffs.c.attempt,
                       handoffs.c.updated_at.label('handoff_at')).join(window, events.c.id == window.c.id).outerjoin(
            handoffs, handoffs.c.event_id == events.c.id).where(
            events.c.scope_hash == scope_hash).order_by(events.c.sequence.desc())
        return [dict(row) for row in tx.execute(query).mappings()]

    def add_event(self, tx, row):
        tx.execute(insert(events).values(**row))

    def review_target(self, tx, owner_id, site_id, ident):
        return tx.execute(select(events).where(owner_scope(events, owner_id, site_id),
            events.c.id == ident)).mappings().first()

    def update_review(self, tx, owner_id, site_id, ident, scope_hash, revision, changes):
        return tx.execute(update(events).where(owner_scope(events, owner_id, site_id),
            events.c.id == ident, events.c.scope_hash == scope_hash,
            events.c.review_revision == revision).values(**changes)).rowcount == 1

    def reserve_handoff(self, tx, ident, at, expired):
        from app.infrastructure.persistence.analytics_history_tables import handoffs as t
        # Called under the owner/site mutation lock. Never hold it during external I/O.
        row = tx.execute(select(t).where(t.c.event_id == ident).with_for_update()).mappings().first()
        if row and (row['state'] == 'accepted' or
                    (row['state'] == 'sending' and row['updated_at'] > expired)):
            return row['state'], None
        attempt = row['attempt'] + 1 if row else 1
        stmt = update(t).where(t.c.event_id == ident) if row else insert(t).values(event_id=ident)
        tx.execute(stmt.values(state='sending', attempt=attempt, updated_at=at))
        return 'sending', attempt

    def finish_handoff(self, tx, ident, attempt, state, at):
        from app.infrastructure.persistence.analytics_history_tables import handoffs as t
        return tx.execute(update(t).where(t.c.event_id == ident, t.c.attempt == attempt,
            t.c.state == 'sending').values(state=state, updated_at=at)).rowcount == 1

    def confirm_handoff(self, tx, ident, attempt, state, at):
        if state not in ('retry_required','sending'):
            return False
        c = handoffs.c
        return tx.execute(update(handoffs).where(c.event_id == ident, c.attempt == attempt,
            c.state == state).values(state='accepted',updated_at=at).returning(c.event_id)).first() is not None
