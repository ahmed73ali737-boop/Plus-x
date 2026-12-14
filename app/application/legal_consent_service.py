"""Published policy projection and atomic, explicitly accepted evidence."""
from __future__ import annotations

import uuid

from app.application.access import get_site, require_scope, resource_tenant
from app.application.audit_service import write_audit
from app.application.event_visibility import event_id_for_site, require_public_event
from app.application.ports import persistence
from app.application.publishing import get_site_version
from app.domain import Forbidden, NotFound, fail, now, submissions, text
from app.domain.legal_consent import ACTIONS, policy_projection, validate_acceptances
from app.domain.submissions import kind_and_source, published_version_number


def _scope(tx, body):
    site = get_site(tx, text(body.get('site_id'), 64, True))
    require_public_event(tx, event_id_for_site(tx, site))
    get_site_version(tx, site, published_version_number(body))
    kind, source = kind_and_source(body)
    scopes = [site]
    if kind == 'feedback':
        target = text(body.get('target'), 150).partition(':')[0]
        if target != site['id']:
            other = get_site(tx, target)
            if submissions.feedback_targets_other_site(site, target):
                submissions.require_feedback_scope(site, other)
            if resource_tenant(tx, site['kind'], site['id']) != resource_tenant(tx, other['kind'], other['id']):
                fail('FEEDBACK_SCOPE', Forbidden)
            require_public_event(tx, event_id_for_site(tx, other))
            scopes.append(other)
    return scopes, kind, source


def current_context(tx, body, *, lock=False):
    sites, kind, source = _scope(tx, body)
    if kind not in ACTIONS:
        return {'policies': [], 'kind': kind, 'source': source}
    if lock:
        # Serialize receipt-time policy checks with publication in stable order.
        persistence.sites.lock_for_consent(tx, sorted(site['id'] for site in sites))
    policies = []
    for old in sites:
        site = get_site(tx, old['id']) if lock else old
        version = get_site_version(tx, site)
        policies.append(policy_projection(site['id'], version['version'], version['config'], version['published_at']))
    return {'policies': policies, 'kind': kind, 'source': source}


def prepare_receipts(tx, body, submission):
    if submission['kind'] not in ACTIONS:
        if body.get('legal_consent'):
            fail('LEGAL_CONSENT_SCOPE')
        return []
    context = current_context(tx, body, lock=True)
    submission['received_at'] = now()
    rows = []
    for policy, language in validate_acceptances(context['policies'], body.get('legal_consent'),
                                                submission['kind'], submission['source']):
        site = get_site(tx, policy['site_id'])
        rows.append({'id': str(uuid.uuid4()), 'submission_id': submission['id'],
            'source_site_id': submission['site_id'], 'policy_site_id': site['id'],
            'tenant_id': resource_tenant(tx, site['kind'], site['id']),
            'content_version': submission['version'], 'policy_version': policy['version'],
            'policy_hash': policy['hash'], 'policy_snapshot': policy, 'kind': submission['kind'],
            'source': submission['source'], 'visitor_id': submission['visitor_id'],
            'session_id': submission['session_id'], 'language': language, 'received_at': submission['received_at']})
    return rows


def admin_receipts(tx, user, site_id, offset=0, limit=30):
    require_scope(tx, user, site_id)
    if type(offset) is not int or type(limit) is not int or offset < 0 or not 1 <= limit <= 100:
        fail('PAGINATION_INVALID')
    return {'receipts': persistence.legal_consent.list(tx, site_id, offset, limit),
            'summary': persistence.legal_consent.summary(tx, site_id), 'offset': offset, 'limit': limit,
            'subject_assurance': 'browser_identifier_unverified', 'historical_consent_backfilled': False}


def admin_receipt(tx, user, site_id, ident):
    require_scope(tx, user, site_id)
    row = persistence.legal_consent.get(tx, site_id, ident)
    if not row:
        fail('LEGAL_RECEIPT_NOT_FOUND', NotFound)
    write_audit(tx, user, site_id, 'legal_consent_evidence_read', {'receipt_id': ident})
    return {key: value for key, value in row.items() if key not in ('visitor_id', 'session_id')}
