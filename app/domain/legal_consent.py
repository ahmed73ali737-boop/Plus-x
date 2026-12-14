"""Versioned public consent rules; a browser identifier is not verified identity."""
from __future__ import annotations

import hashlib
import json

from app.domain.errors import Conflict, Forbidden, NotFound, fail
from app.domain.values import text

ACTIONS = ('survey', 'poll', 'feedback', 'profile', 'follow')
CHANNELS = ('web', 'qr', 'kiosk')
TEXT_FIELDS = ('privacy', 'privacy_en', 'terms_ar', 'terms_en')
FORMAT = 'public-legal-consent-v1'


def normalize_policy(raw=None):
    if raw is None:
        raw = {}
    if not isinstance(raw, dict) or set(raw) - {'mode', 'actions', 'channels'}:
        fail('LEGAL_POLICY_INVALID')
    mode = raw.get('mode', 'notice')
    if mode not in ('notice', 'required'):
        fail('LEGAL_POLICY_INVALID')
    result = {'mode': mode}
    for key, allowed in (('actions', ACTIONS), ('channels', CHANNELS)):
        values = raw.get(key, list(allowed))
        if not isinstance(values, list) or len(values) > len(allowed) or any(x not in allowed for x in values):
            fail('LEGAL_POLICY_INVALID')
        if len(set(values)) != len(values) or mode == 'required' and not values:
            fail('LEGAL_POLICY_INVALID')
        result[key] = [x for x in allowed if x in values]
    # web/qr/kiosk are supplied by the public client. A claimed channel must
    # never provide an opt-out from mandatory policy. Channel-specific waiver
    # needs an independently authenticated ingress contract, not a query flag.
    if mode == 'required' and set(result['channels']) != set(CHANNELS):
        fail('LEGAL_POLICY_CHANNEL_ASSURANCE_REQUIRED')
    return result


def policy_projection(site_id, version, config, published_at=None):
    settings = normalize_policy(config.get('legal_policy'))
    texts = {key: str(config.get(key) or '') for key in TEXT_FIELDS}
    canonical = json.dumps({'format': FORMAT, 'settings': settings, 'texts': texts},
                           ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return {'format': FORMAT, 'site_id': site_id, 'version': version,
            'title': config.get('title') or '', 'published_at': published_at,
            'hash': hashlib.sha256(canonical.encode()).hexdigest(),
            **settings, 'texts': texts,
            'subject_assurance': 'browser_identifier_unverified',
            'channel_assurance': 'client_reported_not_authority',
            'offline_rule': 'current_policy_required_at_server_receipt'}


def required(policy, kind, source):
    return policy['mode'] == 'required' and kind in policy['actions'] and source in policy['channels']


def validate_acceptances(policies, raw, kind, source):
    if raw is None:
        raw = []
    if not isinstance(raw, list) or len(raw) > 2:
        fail('LEGAL_CONSENT_INVALID')
    accepted = {}
    for item in raw:
        if not isinstance(item, dict) or set(item) - {'site_id', 'version', 'hash', 'accepted', 'language'}:
            fail('LEGAL_CONSENT_INVALID')
        ident = text(item.get('site_id'), 64, True)
        if ident in accepted or item.get('accepted') is not True or item.get('language') not in ('ar', 'en'):
            fail('LEGAL_CONSENT_INVALID')
        accepted[ident] = item
    if set(accepted) - {p['site_id'] for p in policies}:
        fail('LEGAL_CONSENT_SCOPE')
    result = []
    for policy in policies:
        item = accepted.get(policy['site_id'])
        if not item:
            if required(policy, kind, source):
                fail('LEGAL_CONSENT_REQUIRED')
            continue
        if (type(item.get('version')) is not int or item['version'] != policy['version']
                or item.get('hash') != policy['hash']):
            fail('LEGAL_POLICY_CHANGED', Conflict)
        language = item['language']
        keys = ('privacy', 'terms_ar') if language == 'ar' else ('privacy_en', 'terms_en')
        if not any(policy['texts'][key].strip() for key in keys):
            fail('LEGAL_CONSENT_LANGUAGE_UNAVAILABLE')
        result.append((policy, language))
    return result


def require_same_tenant(source, target):
    if source != target:
        fail('FEEDBACK_SCOPE', Forbidden)


def requires_receipts(kind, body):
    if kind in ACTIONS:
        return True
    if body.get('legal_consent'):
        fail('LEGAL_CONSENT_SCOPE')
    return False


def require_receipt(row):
    if not row:
        fail('LEGAL_RECEIPT_NOT_FOUND', NotFound)


def require_page(offset, limit):
    if type(offset) is not int or type(limit) is not int or offset < 0 or not 1 <= limit <= 100:
        fail('PAGINATION_INVALID')
