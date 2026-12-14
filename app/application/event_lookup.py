"""Event lookups shared by the guest, invitation and gate use cases."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from app.application.ports import persistence
from app.application.event_visibility import require_active_event
from app.domain.errors import fail
from app.domain.sites import (NOTICE_FIELDS, notice_receipt, require_event_record,
                              require_notice_version, require_published_event)


def event_by_id_or_slug(tx, event_id: str | None = None, slug: str | None = None) -> dict:
    event = persistence.sites.get(tx, event_id) if event_id else persistence.sites.event_by_slug(tx, slug)
    event = require_event_record(event)
    require_active_event(tx, event['id'])
    return event


def published_event(tx, event: dict) -> dict:
    """The event as the public sees it: its draft replaced by the published config."""
    version = persistence.sites.get_version(tx, event['id'], event['published_version']) if event['published_version'] else None
    config = require_published_event(event, version)['config']
    notices = {key: config[key] for key in NOTICE_FIELDS if config.get(key)}
    result = {**event, 'draft': config}
    if notices:
        result['published_notice'] = {'version': event['published_version'], **notices}
    return result


def consent_notice_receipt(tx, event, body, *, attested_by=None):
    """Keep legacy version links distinct from an explicitly acknowledged notice.

    The new notice_consent flag is sent only by forms with a separate unchecked
    notice acknowledgement. A historic phone/attendance consent does not prove
    acceptance of the notice. An operator attestation is labelled by this server
    argument, never by a client-supplied assurance or actor identifier.
    """
    explicit = body.get('notice_consent') is True
    if 'notice_consent' in body and type(body['notice_consent']) is not bool:
        fail('PUBLISHED_NOTICE_ACK_INVALID')
    if explicit and (body.get('consent') is not True or 'notice_version' not in body):
        fail('PUBLISHED_NOTICE_ACK_INVALID')
    if body.get('consent') is not True or 'notice_version' not in body:
        return {}
    version = body['notice_version']
    require_notice_version(version, event['published_version'])
    published = persistence.sites.get_version(tx, event['id'], version)
    receipt = notice_receipt(version, published)
    if not explicit:
        return receipt
    content = {'format': 'published-notice-ack-v1', 'site_id': event['id'], 'version': version,
               'texts': {key: published['config'].get(key, '') for key in NOTICE_FIELDS}}
    digest = hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()
    acknowledgement = {'format': content['format'], 'notice_hash': digest,
        'site_id': event['id'], 'published_at': published['published_at'],
        'received_at': datetime.now(timezone.utc).isoformat(),
        'assurance': ('operator_attested' if attested_by else 'self_declared'),
        'version_rule': 'presented_published_version', 'identity_verified': False}
    if attested_by:
        acknowledgement['attested_by'] = attested_by
    return {**receipt, 'notice_acknowledgement': acknowledgement}
