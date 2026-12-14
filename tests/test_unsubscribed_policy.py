"""Prepared policy review, notice, grace and historical-read acceptance cases."""
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import update

from app.application import unsubscribed_policy as service
from app.domain import unsubscribed_policy as rules
from app.domain.errors import Forbidden
from app.infrastructure.persistence.tables import users
from tests.test_tenants import app, login, PREFIX

ADMIN = '/api/admin/unsubscribed-policy'


def publish_policy(app):
    author, _ = login(app, 0)
    _, reviewer_id = login(app, 1)
    with app.state.engine.begin() as tx:
        tx.execute(update(users).where(users.c.id == reviewer_id).values(role='platform'))
    reviewer, _ = login(app, 1)
    definition = {'mode': 'grace_then_block_new', 'grace_days': 7,
                  'operations': ['chat_messages'], 'notice_ar': 'مهلة اصطناعية ثم منع الرسائل الجديدة'}
    author.put(ADMIN, json={'revision': 0, 'definition': definition}).raise_for_status()
    author.post(ADMIN + '/submit', json={'revision': 1}).raise_for_status()
    body = {'revision': 2, 'action': 'approve', 'reason': 'Independent policy review', 'request_key': uuid4().hex}
    assert author.post(ADMIN + '/review', json=body).status_code == 403
    result = reviewer.post(ADMIN + '/review', json=body)
    result.raise_for_status()
    assert reviewer.post(ADMIN + '/review', json=body).json()['replayed']
    return author, reviewer, result.json()['publication']


def test_publishing_does_not_implicitly_rollout_and_grace_preserves_history(app, monkeypatch):
    author, reviewer, policy = publish_policy(app)
    owner, owner_id = login(app, 2)
    tenant = owner.post(PREFIX, json={'name': 'Explicit transition', 'request_key': uuid4().hex}).json()
    base = PREFIX + '/' + tenant['id']
    assert owner.get(base + '/access-transition').json()['state'] == 'unmetered'
    room = owner.post(base + '/chat/rooms', json={'name': 'Preserved history', 'participant_ids': [owner_id], 'request_key': uuid4().hex})
    room.raise_for_status()
    message_path = base + '/chat/rooms/' + room.json()['id'] + '/messages'
    assert owner.post(message_path, json={'body': 'Before transition', 'request_key': uuid4().hex}).is_success
    preview = owner.post(base + '/access-transition/preview', json={'version': policy['version']}).json()
    body = {'version': policy['version'], 'revision': preview['transition_revision'], 'preview_hash': preview['preview_hash'],
            'request_key': uuid4().hex, 'reason': 'Explicit owner adoption', 'notify_in_app': True}
    result = owner.post(base + '/access-transition/apply', json=body)
    result.raise_for_status()
    deadline = result.json()['grace_until']
    assert owner.post(message_path, json={'body': 'During grace', 'request_key': uuid4().hex}).is_success
    monkeypatch.setattr(service, 'now', lambda: (datetime.fromisoformat(deadline) + timedelta(seconds=1)).isoformat())
    blocked = owner.post(message_path, json={'body': 'After grace', 'request_key': uuid4().hex})
    assert blocked.status_code == 403 and blocked.json()['detail'] == 'UNSUBSCRIBED_GRACE_ENDED'
    history = owner.get(base + '/chat/rooms/' + room.json()['id'])
    history.raise_for_status()
    assert {item['body'] for item in history.json()['messages']} == {'Before transition', 'During grace'}
    assert owner.post(base + '/access-transition/apply', json=body).json()['grace_until'] == deadline
    assert owner.post(base + '/access-transition/preview', json={'version': policy['version']}).status_code == 403


def test_transition_requires_fresh_impact_preview_and_internal_notice(app):
    _, _, policy = publish_policy(app)
    owner, _ = login(app, 2)
    tenant = owner.post(PREFIX, json={'name': 'Preview binding', 'request_key': uuid4().hex}).json()
    base = PREFIX + '/' + tenant['id'] + '/access-transition'
    preview = owner.post(base + '/preview', json={'version': policy['version']}).json()
    body = {'version': policy['version'], 'revision': 0, 'preview_hash': preview['preview_hash'],
            'request_key': uuid4().hex, 'reason': 'Synthetic', 'notify_in_app': True}
    assert owner.post(base + '/apply', json={**body, 'notify_in_app': False}).status_code == 422
    assert owner.post(base + '/apply', json={**body, 'preview_hash': 'stale'}).status_code == 409
    assert owner.get(base).json()['transition'] is None


def test_scope_is_new_operations_only_and_boundary_is_exact():
    definition = rules.definition({'mode': 'grace_then_block_new', 'grace_days': 1,
                                  'operations': ['chat_messages'], 'notice_ar': 'Notice'})
    row = {'definition': definition, 'grace_until': '2026-12-15T00:00:00+00:00'}
    rules.require_operation(row, 'chat_messages', '2026-12-14T23:59:59+00:00')
    with pytest.raises(Forbidden):
        rules.require_operation(row, 'chat_messages', row['grace_until'])
    rules.require_operation(row, 'sites', '2027-01-01T00:00:00+00:00')
    assert rules.state(row, '2027-01-01T00:00:00+00:00', subscribed=True) == 'subscription_rules'
