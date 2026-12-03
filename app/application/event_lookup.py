"""Event lookups shared by the guest, invitation and gate use cases."""
from __future__ import annotations

from app.application.ports import persistence
from app.application.event_visibility import require_active_event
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


def consent_notice_receipt(tx, event, body):
    """Link an explicit acknowledgement to a published version belonging to this event."""
    if body.get('consent') is not True or 'notice_version' not in body:
        return {}
    version = body['notice_version']
    require_notice_version(version, event['published_version'])
    published = persistence.sites.get_version(tx, event['id'], version)
    return notice_receipt(version, published)
