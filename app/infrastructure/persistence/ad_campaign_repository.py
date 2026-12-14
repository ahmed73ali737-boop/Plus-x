"""SQL adapter. Campaign mutation locks follow tenant -> campaign -> receipt.

Public callers already hold the tenant lock through their public-resource
authorization. Current authority facts are loaded in sets, never per campaign.
"""
from sqlalchemy import and_, case, func, insert, select, update

from app.infrastructure.persistence.ad_campaign_tables import approvals, campaigns, events, receipts, snapshots
from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships
from app.infrastructure.persistence.tables import assignments, event_participations, memberships, submissions, users
from app.infrastructure.persistence.tenant_tables import tenant_memberships, tenant_ownerships
from app.infrastructure.persistence.authority_epochs import generations, membership_subject


def _one(tx, statement):
    row = tx.execute(statement).mappings().first()
    return dict(row) if row else None


def _all(tx, statement):
    return [dict(row) for row in tx.execute(statement).mappings()]


def _joined():
    snapshot_revision = func.coalesce(campaigns.c.approved_revision, campaigns.c.submitted_revision)
    relation = campaigns.outerjoin(snapshots, and_(snapshots.c.campaign_id == campaigns.c.id,
                                                   snapshots.c.revision == snapshot_revision))
    relation = relation.outerjoin(approvals, and_(approvals.c.campaign_id == campaigns.c.id,
                                                  approvals.c.revision == campaigns.c.approved_revision))
    return select(campaigns, snapshots.c.revision.label('snapshot_revision'),
                  snapshots.c.payload.label('snapshot_payload'), snapshots.c.snapshot_hash,
                  snapshots.c.created_at.label('snapshot_created_at'), approvals.c.approved_by,
                  approvals.c.authority.label('approval_authority'),
                  approvals.c.snapshot_hash.label('approval_hash'), approvals.c.approved_at).select_from(relation)


def _hydrate(row):
    if row is None:
        return None
    snapshot_revision = row.pop('snapshot_revision')
    snapshot = {'campaign_id': row['id'], 'revision': snapshot_revision,
                'payload': row.pop('snapshot_payload'), 'snapshot_hash': row.pop('snapshot_hash'),
                'created_at': row.pop('snapshot_created_at')}
    approval = {'campaign_id': row['id'], 'revision': row['approved_revision'],
                'approved_by': row.pop('approved_by'), 'authority': row.pop('approval_authority'),
                'snapshot_hash': row.pop('approval_hash'), 'approved_at': row.pop('approved_at')}
    row['snapshot'] = snapshot if snapshot_revision is not None else None
    row['approval'] = approval if approval['approved_by'] else None
    return row


class SqlAdCampaignRepository:
    def scope_owner(self, tx, site):
        relation = tenant_ownerships.join(resource_ownerships,
                                          tenant_ownerships.c.tenant_id == resource_ownerships.c.tenant_id)
        return _one(tx, select(tenant_ownerships).select_from(relation).where(
            resource_ownerships.c.kind == site['kind'], resource_ownerships.c.resource_id == site['id']))

    def authority_context(self, tx, site, user_ids):
        owner = self.scope_owner(tx, site)
        result = {'owner': owner, 'actors': {}, 'assignments': [], 'memberships': [], 'participations': []}
        ids = sorted(set(user_ids))
        if not owner or not ids:
            return result
        actor_membership = users.join(tenant_memberships, tenant_memberships.c.user_id == users.c.id)
        # Preserve actors without site grants and all grants of each active
        # tenant member. Keep the site restriction in ON, not WHERE.
        relation = actor_membership.outerjoin(assignments, and_(
            assignments.c.user_id == users.c.id, assignments.c.site_id == site['id']))
        grant_keys = ('id', 'user_id', 'role', 'status', 'valid_from', 'valid_until', 'created_at')
        query = select(users.c.id, users.c.role, users.c.scope_id, users.c.active,
                       tenant_memberships.c.joined_at,
                       *(assignments.c[key].label('grant_' + key) for key in grant_keys)
                       ).select_from(relation).where(users.c.id.in_(ids), users.c.active == 1,
                                                     tenant_memberships.c.tenant_id == owner['tenant_id'])
        for row in tx.execute(query).mappings():
            result['actors'][row['id']] = {key: row[key] for key in ('id', 'role', 'scope_id', 'active', 'joined_at')}
            if row['grant_id'] is not None:
                result['assignments'].append({key: row['grant_' + key] for key in grant_keys})
        result['participations'] = _all(tx, select(*[event_participations.c[key] for key in (
            'id', 'organization_id', 'agency_site_id', 'event_id', 'status', 'valid_from', 'valid_until', 'created_at')]).where(
                event_participations.c.agency_site_id == site['id']))
        # Only memberships linked to this page can affect its management policy.
        # A join avoids a parameter per organization and never selects people data.
        relation = memberships.join(event_participations,
                                      memberships.c.organization_id == event_participations.c.organization_id)
        result['memberships'] = _all(tx, select(*[memberships.c[key] for key in (
            'user_id', 'organization_id', 'role', 'status', 'created_at')]).select_from(relation).where(
                event_participations.c.agency_site_id == site['id'], memberships.c.user_id.in_(ids)).distinct())
        subjects = [('user', ident) for ident in result['actors']]
        subjects += [('assignment', row['id']) for row in result['assignments']]
        subjects += [('membership', membership_subject(row['organization_id'], row['user_id'])) for row in result['memberships']]
        subjects += [('participation', row['id']) for row in result['participations']]
        subjects += [('organization', row['organization_id']) for row in result['participations']]
        epochs = generations(tx, subjects)
        for ident, actor in result['actors'].items():
            actor['authority_epoch'] = epochs.get(('user', ident), 0)
        for row in result['assignments']:
            row['authority_epoch'] = epochs.get(('assignment', row['id']), 0)
        for row in result['memberships']:
            row['authority_epoch'] = epochs.get(('membership', membership_subject(row['organization_id'], row['user_id'])), 0)
        for row in result['participations']:
            row['authority_epoch'] = epochs.get(('participation', row['id']), 0)
            row['organization_epoch'] = epochs.get(('organization', row['organization_id']), 0)
        return result

    def list(self, tx, tenant_id, site_id, limit, after='', state=''):
        query = _joined().where(campaigns.c.tenant_id == tenant_id, campaigns.c.site_id == site_id)
        if after:
            query = query.where(campaigns.c.id > after)
        if state:
            query = query.where(campaigns.c.state == state)
        return [_hydrate(row) for row in _all(tx, query.order_by(campaigns.c.id).limit(limit + 1))]

    def state_counts(self, tx, tenant_id, site_id):
        rows = _all(tx, select(campaigns.c.state, func.count().label('count')).where(
            campaigns.c.tenant_id == tenant_id, campaigns.c.site_id == site_id).group_by(campaigns.c.state))
        return {row['state']: row['count'] for row in rows}

    def count(self, tx, site_id):
        return tx.execute(select(func.count()).select_from(campaigns).where(campaigns.c.site_id == site_id)).scalar_one()

    def bound(self, tx, site_id, record_code):
        return _hydrate(_one(tx, _joined().where(campaigns.c.site_id == site_id,
                                                 campaigns.c.record_code == record_code)))

    def get(self, tx, tenant_id, site_id, campaign_id, lock=False):
        query = _joined().where(campaigns.c.tenant_id == tenant_id, campaigns.c.site_id == site_id,
                                campaigns.c.id == campaign_id)
        if lock:
            query = query.with_for_update(of=campaigns)
        return _hydrate(_one(tx, query))

    def delivery_rows(self, tx, site_id):
        return [_hydrate(row) for row in _all(tx, _joined().where(campaigns.c.site_id == site_id))]

    def add(self, tx, row):
        tx.execute(insert(campaigns).values(**row))

    def change(self, tx, campaign_id, revision, values):
        return tx.execute(update(campaigns).where(campaigns.c.id == campaign_id, campaigns.c.revision == revision)
                          .values(**values, revision=revision + 1).returning(campaigns.c.id)).first() is not None

    def snapshot(self, tx, campaign_id, revision):
        return _one(tx, select(snapshots).where(snapshots.c.campaign_id == campaign_id, snapshots.c.revision == revision))

    def snapshots(self, tx, campaign_id, limit=50):
        return _all(tx, select(snapshots.c.revision, snapshots.c.snapshot_hash, snapshots.c.created_at).where(
            snapshots.c.campaign_id == campaign_id).order_by(snapshots.c.revision.desc()).limit(limit))

    def add_snapshot(self, tx, row):
        tx.execute(insert(snapshots).values(**row))

    def approval(self, tx, campaign_id, revision):
        return _one(tx, select(approvals).where(approvals.c.campaign_id == campaign_id, approvals.c.revision == revision))

    def add_approval(self, tx, row):
        tx.execute(insert(approvals).values(**row))

    def receipt(self, tx, tenant_id, site_id, user_id, membership_stamp, request_key):
        return _one(tx, select(receipts).where(receipts.c.tenant_id == tenant_id, receipts.c.site_id == site_id,
            receipts.c.user_id == user_id, receipts.c.membership_stamp == membership_stamp, receipts.c.request_key == request_key))

    def add_receipt(self, tx, row):
        tx.execute(insert(receipts).values(**row))

    def history(self, tx, campaign_id, limit=50, before=None):
        query = select(events).where(events.c.campaign_id == campaign_id)
        if before is not None:
            query = query.where(events.c.revision < before)
        return _all(tx, query.order_by(events.c.revision.desc()).limit(limit + 1))

    def add_event(self, tx, row):
        tx.execute(insert(events).values(**row))

    def measurement(self, tx, tenant_id, site_id, campaign_id, since, until, revision=None):
        snapshot_revision = submissions.c.payload['approved_revision'].as_integer()
        conditions = [submissions.c.site_id == site_id, submissions.c.kind.in_(('ad_view', 'ad_click')),
                      submissions.c.received_at >= since, submissions.c.received_at < until,
                      submissions.c.payload['campaign_id'].as_string() == campaign_id,
                      submissions.c.payload['tenant_id'].as_string() == tenant_id]
        if revision is not None:
            conditions.append(snapshot_revision == revision)
        aggregates = (func.sum(case((submissions.c.kind == 'ad_view', 1), else_=0)).label('views'),
                      func.sum(case((submissions.c.kind == 'ad_click', 1), else_=0)).label('clicks'),
                      func.max(submissions.c.received_at).label('latest_received_at'))
        totals = _one(tx, select(*aggregates).where(*conditions))
        totals['views'], totals['clicks'] = int(totals['views'] or 0), int(totals['clicks'] or 0)
        breakdown = _all(tx, select(snapshot_revision.label('approved_revision'), submissions.c.source, *aggregates)
                         .where(*conditions).group_by(snapshot_revision, submissions.c.source)
                         .order_by(snapshot_revision.desc(), submissions.c.source).limit(101))
        return {'totals': totals, 'breakdown': breakdown[:100], 'breakdown_truncated': len(breakdown) > 100}
