"""Local campaign editing, independent review and published ad projection."""
from __future__ import annotations

import copy
from datetime import timedelta

from app.application.access import can_manage, require_read_scope, require_scope, resource_tenant
from app.application.audit_service import AuditedDenial, write_audit
from app.application.ports import persistence
from app.application.publishing import get_site_version
from app.domain import ad_campaigns as rules
from app.domain.errors import Conflict, Forbidden, InvalidInput, NotFound
from app.domain.submissions import ad_payload
from app.domain.values import code, new_id, now, text


def _scope(tx, user, site_id, *, manage=False, optional=False):
    site = (require_scope if manage else require_read_scope)(tx, user, site_id)
    tenant_id = resource_tenant(tx, site['kind'], site['id'])
    if site['kind'] not in ('event', 'agency') or not tenant_id:
        if optional:
            return site, None
        raise Conflict('AD_CAMPAIGN_TENANT_MAPPING_REQUIRED')
    return site, tenant_id


def _actors(rows, extra=()):
    ids = set(extra)
    for row in rows:
        if row.get('snapshot'):
            ids.add(row['snapshot']['payload']['submitted_by'])
        if row.get('approval'):
            ids.add(row['approval']['approved_by'])
    return ids


def _context(tx, site, rows, extra=()):
    return persistence.ad_campaigns.authority_context(tx, site, _actors(rows, extra))


def _allowed(row, user, manageable, context, site, at):
    if not manageable:
        return []
    actions = [action for action, states in rules.TRANSITIONS.items() if row['state'] in states]
    if not rules.independent(row, user['id']):
        actions = [action for action in actions if action not in ('approve', 'reject')]
    if row['state'] in ('approved', 'paused') and rules.delivery_state(row, context, site, at) in ('authority_changed', 'expired'):
        actions = [action for action in actions if action not in ('schedule', 'resume')]
    return actions


def _view(row, user, manageable, context, site, at, *, full=False):
    result = {key: row[key] for key in ('id', 'site_id', 'record_code', 'name', 'state', 'revision',
              'created_by', 'created_at', 'updated_at', 'submitted_revision', 'approved_revision', 'reason_code')}
    result.update(delivery_state=rules.delivery_state(row, context, site, at),
                  actions=_allowed(row, user, manageable, context, site, at),
                  independent_review=rules.independent(row, user['id']))
    if row['approval']:
        result['review'] = {key: row['approval'][key] for key in ('approved_by', 'approved_at', 'snapshot_hash')}
    if full:
        result['draft'] = copy.deepcopy(row['draft'])
        result['snapshot'] = rules.snapshot_view(row['snapshot'])
    return result


def listing(tx, user, site_id, *, limit=50, after='', state=''):
    if type(limit) is not int or not 1 <= limit <= 100 or state and state not in rules.STATES:
        raise InvalidInput('AD_CAMPAIGN_FILTER_INVALID')
    after = text(after, 64)
    site, tenant_id = _scope(tx, user, site_id, optional=True)
    manageable = can_manage(tx, user, site)
    base = {'available': bool(tenant_id), 'can_manage': manageable, 'site_id': site_id,
            'site_revision': site['draft_rev'], 'policy_version': rules.POLICY_VERSION,
            'source_options': rules.SOURCES, 'states': rules.STATES, 'campaign_limit': rules.MAX_CAMPAIGNS}
    if not tenant_id:
        return {**base, 'reason': 'AD_CAMPAIGN_TENANT_MAPPING_REQUIRED', 'campaigns': [], 'records': [],
                'counts': {}, 'next_after': None}
    rows = persistence.ad_campaigns.list(tx, tenant_id, site_id, limit, after, state)
    selected = rows[:limit]
    context, at = _context(tx, site, selected), now()
    # Binding choices expose only this site's saved ad records. Archived bindings
    # remain reserved; changing a site draft cannot remove the campaign guard.
    bindings = persistence.ad_campaigns.delivery_rows(tx, site_id)
    used = {row['record_code'] for row in bindings}
    records = [{'code': item['code'], 'title': item['title'], 'bound': item['code'] in used}
               for item in site['draft']['records'] if item['kind'] == 'ad']
    return {**base, 'tenant_id': tenant_id, 'campaigns': [_view(row, user, manageable, context, site, at) for row in selected],
            'records': records, 'counts': persistence.ad_campaigns.state_counts(tx, tenant_id, site_id),
            'next_after': selected[-1]['id'] if len(rows) > limit else None}


def detail(tx, user, site_id, campaign_id):
    site, tenant_id = _scope(tx, user, site_id)
    row = rules.require_found(persistence.ad_campaigns.get(tx, tenant_id, site_id, campaign_id))
    at, context = now(), _context(tx, site, [row])
    result = _view(row, user, can_manage(tx, user, site), context, site, at, full=True)
    result['snapshots'] = persistence.ad_campaigns.snapshots(tx, campaign_id)
    history = persistence.ad_campaigns.history(tx, campaign_id)
    result['history'] = history[:50]
    result['history_before'] = history[49]['revision'] if len(history) > 50 else None
    result['site_published'] = bool(site['published_version'])
    published = get_site_version(tx, site)['config']['records'] if site['published_version'] else []
    result['site_record_published'] = any(item['code'] == row['record_code'] and item['kind'] == 'ad'
                                         and item['enabled'] for item in published)
    if result['delivery_state'] == 'running' and not result['site_record_published']:
        result['delivery_state'] = 'not_published'
    return {'campaign': result, 'policy_version': rules.POLICY_VERSION}


def history(tx, user, site_id, campaign_id, *, before=None, limit=50):
    _site, tenant_id = _scope(tx, user, site_id)
    rules.require_found(persistence.ad_campaigns.get(tx, tenant_id, site_id, campaign_id))
    if type(limit) is not int or not 1 <= limit <= 100 or before is not None and (type(before) is not int or before < 1):
        raise InvalidInput('AD_CAMPAIGN_FILTER_INVALID')
    rows = persistence.ad_campaigns.history(tx, campaign_id, limit, before)
    return {'history': rows[:limit], 'before': rows[limit - 1]['revision'] if len(rows) > limit else None}


def snapshot(tx, user, site_id, campaign_id, revision):
    _site, tenant_id = _scope(tx, user, site_id)
    rules.require_found(persistence.ad_campaigns.get(tx, tenant_id, site_id, campaign_id))
    saved = rules.require_found(persistence.ad_campaigns.snapshot(tx, campaign_id, revision))
    return {'snapshot': rules.snapshot_view(saved)}


def _replay(tx, user, tenant_id, site_id, campaign_id, action, body):
    key, revision = rules.request_fields(body, action)
    membership_stamp = persistence.tenants.membership_stamp(tx, tenant_id, user['id'])
    if not membership_stamp:
        raise AuditedDenial('FORBIDDEN_SCOPE', Forbidden, action='scope_denied', user=user, site_id=site_id)
    fingerprint = rules.fingerprint({'action': action, 'campaign_id': campaign_id, 'body': body})
    old = persistence.ad_campaigns.receipt(tx, tenant_id, site_id, user['id'], membership_stamp, key)
    if old and old['fingerprint'] != fingerprint:
        raise Conflict('AD_CAMPAIGN_IDEMPOTENCY_CONFLICT')
    return key, revision, membership_stamp, fingerprint, old


def _record(tx, user, row, action, previous, key, membership_stamp, fingerprint, at, snapshot=None):
    result = {'id': row['id'], 'revision': row['revision'], 'state': row['state'], 'action': action}
    persistence.ad_campaigns.add_receipt(tx, {'tenant_id': row['tenant_id'], 'site_id': row['site_id'],
        'user_id': user['id'], 'membership_stamp': membership_stamp, 'request_key': key,
        'campaign_id': row['id'], 'fingerprint': fingerprint, 'action': action, 'result': result, 'created_at': at})
    persistence.ad_campaigns.add_event(tx, {'campaign_id': row['id'], 'revision': row['revision'],
        'actor_id': user['id'], 'action': action, 'from_state': previous, 'to_state': row['state'],
        'reason_code': row['reason_code'], 'snapshot_revision': snapshot['revision'] if snapshot else None,
        'snapshot_hash': snapshot['snapshot_hash'] if snapshot else None, 'created_at': at})
    # No title, creative, media/link URL, request body, or membership generation
    # is copied to the generic audit stream or retry acknowledgement.
    write_audit(tx, user, row['site_id'], 'ad_campaign_' + action, {
        'tenant_id': row['tenant_id'], 'campaign_id': row['id'], 'revision': row['revision'],
        'state': row['state'], 'reason_code': row['reason_code'],
        'snapshot_hash': snapshot['snapshot_hash'] if snapshot else None})
    return result


def create(tx, user, site_id, body):
    site, tenant_id = _scope(tx, user, site_id, manage=True)
    key, _revision, membership_stamp, fingerprint, old = _replay(tx, user, tenant_id, site_id, None, 'create', body)
    if old:
        return {**detail(tx, user, site_id, old['campaign_id']), 'receipt': old['result'], 'replayed': True}
    if site['draft_rev'] != body['site_revision']:
        raise Conflict('AD_CAMPAIGN_SITE_REVISION_CONFLICT')
    record_code = code(body.get('record_code'))
    record = next((item for item in site['draft']['records'] if item['code'] == record_code and item['kind'] == 'ad'), None)
    if not record:
        raise NotFound('AD_CAMPAIGN_RECORD_NOT_FOUND')
    store = persistence.ad_campaigns
    if store.bound(tx, site_id, record_code):
        raise Conflict('AD_CAMPAIGN_RECORD_ALREADY_BOUND')
    if store.count(tx, site_id) >= rules.MAX_CAMPAIGNS:
        raise Conflict('AD_CAMPAIGN_LIMIT')
    draft = rules.draft_fields({'name': body.get('name') or record['title'], 'creative': record,
                               'sources': body.get('sources', list(rules.SOURCES))}, record_code)
    at = now()
    row = {'id': new_id(), 'tenant_id': tenant_id, 'site_id': site_id, 'record_code': record_code,
           'name': draft['name'], 'state': 'draft', 'revision': 1, 'draft': draft,
           'contributors': [user['id']], 'created_by': user['id'], 'created_at': at, 'updated_at': at,
           'submitted_revision': None, 'approved_revision': None, 'reason_code': ''}
    store.add(tx, row)
    receipt = _record(tx, user, row, 'create', None, key, membership_stamp, fingerprint, at)
    return {**detail(tx, user, site_id, row['id']), 'receipt': receipt, 'replayed': False}


def _require_snapshot_author(tx, row, context, site, at):
    snapshot = rules.require_found(row['snapshot'])
    value = snapshot['payload']
    if (snapshot['snapshot_hash'] != rules.fingerprint(value)
            or value['tenant_id'] != row['tenant_id'] or value['site_id'] != site['id']
            or rules.authority_guard(context, site, value['submitted_by'], at) != value['authority']):
        raise Conflict('AD_CAMPAIGN_AUTHORITY_CHANGED')
    rules.require_ready(value, at)
    return snapshot


def _require_publication(tx, site, record_code):
    if not site['published_version']:
        raise Conflict('AD_CAMPAIGN_PUBLISH_REQUIRED')
    record = next((item for item in get_site_version(tx, site)['config']['records'] if item['code'] == record_code), None)
    if not record or record['kind'] != 'ad' or not record['enabled']:
        raise Conflict('AD_CAMPAIGN_PUBLISH_REQUIRED')


def change(tx, user, site_id, campaign_id, action, body):
    if action not in rules.TRANSITIONS:
        raise InvalidInput('AD_CAMPAIGN_ACTION_INVALID')
    site, tenant_id = _scope(tx, user, site_id, manage=True)
    key, revision, membership_stamp, fingerprint, old = _replay(tx, user, tenant_id, site_id, campaign_id, action, body)
    if old:
        return {**detail(tx, user, site_id, campaign_id), 'receipt': old['result'], 'replayed': True}
    store = persistence.ad_campaigns
    row = rules.require_found(store.get(tx, tenant_id, site_id, campaign_id, lock=True))
    rules.require_revision(row, revision)
    rules.require_transition(row, action)
    if action in ('approve', 'reject') and not rules.independent(row, user['id']):
        raise AuditedDenial('AD_CAMPAIGN_INDEPENDENT_REVIEW_REQUIRED', Forbidden,
                           action='ad_campaign_review_denied', user=user, site_id=site_id)
    at = now()
    values = {'updated_at': at, 'reason_code': rules.reason(body, action)}
    snapshot = row['snapshot']
    if action == 'save':
        draft = rules.draft_fields(body, row['record_code'])
        contributors = sorted(set(row['contributors']) | {user['id']})
        if len(contributors) > rules.MAX_CONTRIBUTORS:
            raise Conflict('AD_CAMPAIGN_CONTRIBUTOR_LIMIT')
        values.update(name=draft['name'], draft=draft, contributors=contributors, state='draft',
                      submitted_revision=None, approved_revision=None)
        snapshot = None
    elif action == 'submit':
        rules.require_ready(row['draft'], at)
        context = _context(tx, site, [], [user['id']])
        guard = rules.authority_guard(context, site, user['id'], at)
        if not guard:
            raise Conflict('AD_CAMPAIGN_AUTHORITY_CHANGED')
        contributors = sorted(set(row['contributors']) | {user['id']})
        if len(contributors) > rules.MAX_CONTRIBUTORS:
            raise Conflict('AD_CAMPAIGN_CONTRIBUTOR_LIMIT')
        value = {**copy.deepcopy(row['draft']), 'policy_version': rules.POLICY_VERSION,
                 'tenant_id': tenant_id, 'site_id': site_id, 'record_code': row['record_code'],
                 'site_version': site['published_version'], 'site_draft_revision': site['draft_rev'],
                 'template': site['draft'].get('template', 'fintech'),
                 'submitted_by': user['id'], 'authority': guard, 'contributors': contributors}
        snapshot = {'campaign_id': campaign_id, 'revision': revision + 1, 'payload': value,
                    'snapshot_hash': rules.fingerprint(value), 'created_at': at}
        store.add_snapshot(tx, snapshot)
        values.update(state='submitted', submitted_revision=revision + 1, approved_revision=None, contributors=contributors)
    elif action == 'approve':
        context = _context(tx, site, [row], [user['id']])
        snapshot = _require_snapshot_author(tx, row, context, site, at)
        guard = rules.authority_guard(context, site, user['id'], at)
        if not guard:
            raise Conflict('AD_CAMPAIGN_AUTHORITY_CHANGED')
        store.add_approval(tx, {'campaign_id': campaign_id, 'revision': snapshot['revision'],
            'approved_by': user['id'], 'authority': guard, 'snapshot_hash': snapshot['snapshot_hash'], 'approved_at': at})
        values.update(state='approved', approved_revision=snapshot['revision'])
    elif action == 'reject':
        values.update(state='rejected', approved_revision=None)
    elif action in ('schedule', 'resume'):
        context = _context(tx, site, [row])
        if not rules.approval_current(row, context, site, at):
            raise Conflict('AD_CAMPAIGN_AUTHORITY_CHANGED')
        rules.require_ready(snapshot['payload'], at)
        _require_publication(tx, site, row['record_code'])
        values['state'] = 'scheduled'
    elif action == 'pause':
        values['state'] = 'paused'
    elif action == 'revise':
        values.update(state='draft', approved_revision=None, submitted_revision=None, contributors=[user['id']])
    elif action == 'revoke':
        values.update(state='revoked', approved_revision=None)
    elif action == 'end':
        values['state'] = 'ended'
    elif action == 'archive':
        values['state'] = 'archived'
    if not store.change(tx, campaign_id, revision, values):
        raise Conflict('AD_CAMPAIGN_REVISION_CONFLICT')
    updated = {**row, **values, 'revision': revision + 1}
    receipt = _record(tx, user, updated, action, row['state'], key, membership_stamp, fingerprint, at, snapshot)
    return {**detail(tx, user, site_id, campaign_id), 'receipt': receipt, 'replayed': False}


def public_projection(tx, site, config, *, source='web', at=None, embedded=False):
    """Project only approved immutable material after the caller's public scope check.

    Anonymous bundles never receive campaign drafts, contributor identities,
    authorization stamps, or review notes. A missing binding leaves legacy ads
    unchanged; an inactive binding never falls back to the mutable site record.
    """
    rules.source(source)
    at = at or now()
    rows = persistence.ad_campaigns.delivery_rows(tx, site['id']) if site['kind'] in ('event', 'agency') else []
    bound = {row['record_code']: row for row in rows}
    context = _context(tx, site, rows) if rows and not embedded else None
    records, codes = [], []
    for record in config.get('records', []):
        campaign = bound.get(record['code'])
        if not campaign:
            records.append(record)
            continue
        codes.append(record['code'])
        approved = None if embedded else rules.public_creative(campaign, context, site, record, source, at)
        if approved:
            records.append(approved)
    meta = {'policy_version': rules.POLICY_VERSION, 'source': source, 'bound_codes': sorted(codes),
            'as_of': at, 'fresh_until': (rules.aware_time(at) + timedelta(seconds=rules.PUBLIC_FRESH_SECONDS)).isoformat()}
    return {**config, 'records': records}, meta


def collection_payload(tx, site, seen_config, target, source, payload):
    """Attribute existing ad_view/ad_click facts to a server-approved snapshot.

    Old unbound clients keep their historic measurement semantics. A bound code
    requires the exact served approval context and current display authority;
    stale offline observations are rejected rather than attributed to a new ad.
    """
    clean = ad_payload(seen_config, target)
    bound = persistence.ad_campaigns.bound(tx, site['id'], target)
    if not bound:
        return clean
    # This helper also enforces current page/parent/participation availability.
    from app.application.public_service import require_public_ad_scope
    live = require_public_ad_scope(tx, site)
    config, _meta = public_projection(tx, site, live['config'], source=source)
    visible = next((item for item in config['records'] if item['code'] == target and item.get('campaign')), None)
    if not visible:
        raise Conflict('AD_CAMPAIGN_NOT_DELIVERABLE')
    marker = visible['campaign']
    if (not isinstance(payload, dict) or type(payload.get('approved_revision')) is not int
            or any(payload.get(key) != marker[field] for key, field in (
                ('campaign_id', 'id'), ('approved_revision', 'approved_revision'), ('snapshot_hash', 'snapshot_hash')))):
        raise Conflict('AD_CAMPAIGN_REFRESH_REQUIRED')
    return {**clean, 'campaign_id': marker['id'], 'approved_revision': marker['approved_revision'],
            'snapshot_hash': marker['snapshot_hash'], 'tenant_id': bound['tenant_id']}


def measurement(tx, user, site_id, campaign_id, *, received_from=None, received_until=None, revision=None):
    _site, tenant_id = _scope(tx, user, site_id)
    rules.require_found(persistence.ad_campaigns.get(tx, tenant_id, site_id, campaign_id))
    if revision is not None and (type(revision) is not int or revision < 1):
        raise InvalidInput('AD_CAMPAIGN_REVISION_INVALID')
    if revision is not None:
        rules.require_found(persistence.ad_campaigns.approval(tx, campaign_id, revision))
    at = now()
    since, until = rules.measurement_window(received_from, received_until, at)
    result = persistence.ad_campaigns.measurement(tx, tenant_id, site_id, campaign_id, since, until, revision)
    totals = result['totals']
    result.update(as_of=at, received_from=since, received_until=until, approved_revision=revision,
                  click_to_view_ratio=totals['clicks'] / totals['views'] if totals['views'] else None,
                  measurement='client_reported_not_verified_reach',
                  attribution='accepted_campaign_snapshot_only', unique_people=None)
    return result
