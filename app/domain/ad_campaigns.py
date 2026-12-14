"""Local site advertising editorial rules. No paid placement or person targeting.

The existing ``ad`` record is the creative value object. A campaign binds its
site/code permanently; submitted snapshots and approvals are append-only.
"""
from __future__ import annotations

import copy
import re
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json

from app.domain.authorization import can_manage_site
from app.domain.errors import Conflict, InvalidInput, NotFound
from app.domain.site_config import SECTIONS, normalize_record
from app.domain.values import code, stamp, text

STATES = ('draft', 'submitted', 'rejected', 'approved', 'scheduled', 'paused', 'revoked', 'ended', 'archived')
SOURCES = ('web', 'qr', 'kiosk')
REASONS = ('creative_changes', 'targeting_changes', 'schedule_changes', 'scope_changes',
           'not_suitable', 'maintenance', 'withdrawn', 'completed', 'other')
TRANSITIONS = {
    'save': ('draft', 'rejected'), 'submit': ('draft', 'rejected'),
    'approve': ('submitted',), 'reject': ('submitted',),
    'schedule': ('approved',), 'pause': ('scheduled',), 'resume': ('paused',),
    'revise': ('submitted', 'approved', 'scheduled', 'paused', 'revoked'),
    'revoke': ('approved', 'scheduled', 'paused'),
    'end': ('approved', 'scheduled', 'paused'),
    'archive': ('draft', 'rejected', 'revoked', 'ended'),
}
AD_FIELDS = frozenset(('kind', 'code', 'title', 'body', 'media', 'url', 'order', 'enabled',
                       'start', 'end', 'tag', 'subtype', 'placement', 'media_type', 'format'))
MAX_CAMPAIGNS = 200
MAX_CONTRIBUTORS = 32
MAX_WINDOW_DAYS = 366
PUBLIC_FRESH_SECONDS = 30
POLICY_VERSION = 'local-site-campaign-v1'


def fingerprint(value) -> str:
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def aware_time(value) -> datetime:
    return datetime.fromisoformat(stamp(value).replace('Z', '+00:00')).astimezone(timezone.utc)


def normalized_time(value) -> str:
    return aware_time(value).isoformat(timespec='microseconds') if value else ''


def request_fields(body, action: str) -> tuple[str, int]:
    allowed = {'request_key', 'revision'}
    if action == 'create':
        allowed |= {'record_code', 'site_revision', 'name', 'sources'}
    elif action == 'save':
        allowed |= {'name', 'creative', 'sources'}
    elif action in ('reject', 'revoke', 'pause', 'end', 'revise', 'archive'):
        allowed.add('reason_code')
    if not isinstance(body, dict) or set(body) - allowed:
        raise InvalidInput('AD_CAMPAIGN_INPUT_INVALID')
    key = text(body.get('request_key'), 96, True)
    if not re.fullmatch(r'[A-Za-z0-9_.-]{16,96}', key):
        raise InvalidInput('AD_CAMPAIGN_REQUEST_KEY_INVALID')
    revision = body.get('revision')
    minimum = 0 if action == 'create' else 1
    if type(revision) is not int or not minimum <= revision < 2_000_000_000:
        raise InvalidInput('AD_CAMPAIGN_REVISION_INVALID')
    if action == 'create' and (revision != 0 or type(body.get('site_revision')) is not int
                               or body['site_revision'] < 1):
        raise InvalidInput('AD_CAMPAIGN_REVISION_INVALID')
    return key, revision


def source(value) -> str:
    if value not in SOURCES:
        raise InvalidInput('AD_CAMPAIGN_SOURCE_INVALID')
    return value


def selected_sources(value) -> list[str]:
    if (not isinstance(value, list) or not 1 <= len(value) <= len(SOURCES)
            or any(item not in SOURCES for item in value) or len(set(value)) != len(value)):
        raise InvalidInput('AD_CAMPAIGN_TARGETING_INVALID')
    return [item for item in SOURCES if item in value]


def creative(raw, record_code: str) -> dict:
    if not isinstance(raw, dict) or set(raw) - AD_FIELDS:
        raise InvalidInput('AD_CAMPAIGN_CREATIVE_INVALID')
    value = normalize_record(raw)
    if value['kind'] != 'ad' or value['code'] != code(record_code):
        raise InvalidInput('AD_CAMPAIGN_RECORD_MISMATCH')
    if value['placement'] not in {'all', *(key for key, _ in SECTIONS)}:
        raise InvalidInput('AD_CAMPAIGN_PLACEMENT_INVALID')
    value['start'], value['end'] = normalized_time(value['start']), normalized_time(value['end'])
    return value


def draft_fields(body, record_code: str) -> dict:
    return {'name': text(body.get('name'), 160, True),
            'creative': creative(body.get('creative'), record_code),
            'sources': selected_sources(body.get('sources'))}


def require_ready(draft: dict, at: str) -> None:
    record = draft['creative']
    if not record['enabled']:
        raise InvalidInput('AD_CAMPAIGN_CREATIVE_DISABLED')
    if not record['start'] or not record['end']:
        raise InvalidInput('AD_CAMPAIGN_WINDOW_REQUIRED')
    start, end = aware_time(record['start']), aware_time(record['end'])
    if not start < end or end - start > timedelta(days=MAX_WINDOW_DAYS):
        raise InvalidInput('AD_CAMPAIGN_WINDOW_INVALID')
    if end <= aware_time(at):
        raise Conflict('AD_CAMPAIGN_WINDOW_EXPIRED')
    # The ordinary uploader uses the digest as the filename. An approval cannot
    # freeze a mutable remote image/video, and never fetches one on the user's behalf.
    if record['media'] and not re.fullmatch(r'/media/[a-f0-9]{64}\.(png|jpg|webp|mp4)', record['media']):
        raise InvalidInput('AD_CAMPAIGN_IMMUTABLE_MEDIA_REQUIRED')
    if record['media'] and (record['media'].endswith('.mp4') != (record['media_type'] == 'video')):
        raise InvalidInput('AD_CAMPAIGN_MEDIA_TYPE_INVALID')


def require_found(row):
    if row is None:
        raise NotFound('AD_CAMPAIGN_NOT_FOUND')
    return row


def require_revision(row: dict, revision: int) -> None:
    if row['revision'] != revision:
        raise Conflict('AD_CAMPAIGN_REVISION_CONFLICT')


def require_transition(row: dict, action: str) -> None:
    if row['state'] not in TRANSITIONS.get(action, ()):
        raise Conflict('AD_CAMPAIGN_STATE_CONFLICT')


def independent(row: dict, user_id: str) -> bool:
    return user_id != row['created_by'] and user_id not in row['contributors']


def reason(body, action: str) -> str:
    value = body.get('reason_code') or ('completed' if action == 'end' else '')
    if value and value not in REASONS or action in ('reject', 'revoke') and not value:
        raise InvalidInput('AD_CAMPAIGN_REASON_REQUIRED')
    return value


class SiteFacts:
    """Set-loaded authorization facts implement the existing site policy port."""

    def __init__(self, context, user_id):
        self.links = context['participations']
        self.grants = [row for row in context['assignments'] if row['user_id'] == user_id]
        self.members = [row for row in context['memberships'] if row['user_id'] == user_id]

    def participations_for_agency_site(self):
        return self.links

    def memberships_in(self, organization_ids):
        return [row for row in self.members if row['organization_id'] in organization_ids]

    def assignments(self, roles=None):
        return [row for row in self.grants if roles is None or row['role'] in roles]

    def active_membership_org_ids(self, roles):
        return [row['organization_id'] for row in self.members
                if row['status'] == 'active' and row['role'] in roles]

    def participations_of(self, organization_ids, active_only=False):
        return [row for row in self.links if row['organization_id'] in organization_ids
                and (not active_only or row['status'] == 'active')]


def authority_guard(context, site, user_id, at):
    owner = context.get('owner')
    actor = context['actors'].get(user_id)
    if not owner or owner['state'] != 'active' or not actor or not actor['joined_at']:
        return None
    facts = SiteFacts(context, user_id)
    if not can_manage_site(actor, site, facts, at):
        return None
    # Tenant membership generations, ownership and lifecycle revisions fence
    # old approvals. Current site grants must still match the reviewed facts.
    grant = {'role': actor['role'], 'scope_id': actor['scope_id'], 'user_epoch': actor.get('authority_epoch', 0),
             'assignments': sorted(facts.grants, key=lambda item: item['id']),
             'memberships': sorted(facts.members, key=lambda item: item['organization_id']),
             'participations': sorted(facts.links, key=lambda item: item['id'])}
    return {'tenant_id': owner['tenant_id'], 'owner_id': owner['user_id'],
            'owner_revision': owner['revision'], 'state_revision': owner['state_revision'],
            'user_id': user_id, 'joined_at': actor['joined_at'], 'site_authority': fingerprint(grant)}


def approval_current(row, context, site, at) -> bool:
    snapshot, approval = row.get('snapshot'), row.get('approval')
    if not snapshot or not approval or row.get('approved_revision') != snapshot['revision']:
        return False
    value = snapshot['payload']
    if (value['tenant_id'] != row['tenant_id'] or value['site_id'] != site['id']
            or value['record_code'] != row['record_code'] or snapshot['snapshot_hash'] != fingerprint(value)
            or approval['snapshot_hash'] != snapshot['snapshot_hash']):
        return False
    author = authority_guard(context, site, value['submitted_by'], at)
    reviewer = authority_guard(context, site, approval['approved_by'], at)
    return bool(author and reviewer and author == value['authority'] and reviewer == approval['authority'])


def delivery_state(row, context, site, at) -> str:
    if row['state'] not in ('approved', 'scheduled', 'paused'):
        return row['state']
    if not approval_current(row, context, site, at):
        return 'authority_changed'
    record = row['snapshot']['payload']['creative']
    current = aware_time(at)
    if current >= aware_time(record['end']):
        return 'expired'
    if row['state'] != 'scheduled':
        return row['state']
    return 'scheduled' if current < aware_time(record['start']) else 'running'


def public_creative(row, context, site, published_record, source_value, at):
    if (not published_record or published_record.get('kind') != 'ad'
            or not published_record.get('enabled') or delivery_state(row, context, site, at) != 'running'):
        return None
    snapshot = row['snapshot']
    value = snapshot['payload']
    if source_value not in value['sources']:
        return None
    result = copy.deepcopy(value['creative'])
    result['campaign'] = {'id': row['id'], 'site_id': site['id'], 'approved_revision': snapshot['revision'],
                          'snapshot_hash': snapshot['snapshot_hash'], 'sources': value['sources']}
    return result


def measurement_window(start, end, at):
    until = aware_time(end or at)
    since = aware_time(start) if start else until - timedelta(days=30)
    if until <= since or until - since > timedelta(days=MAX_WINDOW_DAYS) or until > aware_time(at):
        raise InvalidInput('AD_CAMPAIGN_MEASUREMENT_WINDOW_INVALID')
    return since.isoformat(timespec='microseconds'), until.isoformat(timespec='microseconds')


def snapshot_view(snapshot):
    if not snapshot:
        return None
    value = snapshot['payload']
    return {'revision': snapshot['revision'], 'snapshot_hash': snapshot['snapshot_hash'],
            'created_at': snapshot['created_at'], **{key: copy.deepcopy(value[key]) for key in (
                'name', 'creative', 'sources', 'site_id', 'record_code', 'site_version', 'site_draft_revision', 'template')}}
