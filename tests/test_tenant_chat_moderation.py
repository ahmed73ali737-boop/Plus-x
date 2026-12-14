"""Reported-message moderation acceptance; synthetic private rooms and no transport."""
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.application.ports import persistence
from app.domain import tenant_chat_moderation as rules
from app.domain.errors import Conflict, InvalidInput
from app.infrastructure.persistence.tables import audit
from app.infrastructure.persistence.tenant_chat_tables import messages, outbox
from app.infrastructure.persistence.tenant_chat_moderation_tables import reports, actions, visibility
from app.infrastructure.persistence.tenant_channel_tables import intents
from tests.test_tenant_chat import room
from tests.test_tenant_chat_files import app, base_app
from tests.test_tenant_support import actors, space, join


def setup_chat(actors, *, with_channel=False):
    (other, xid), (owner, oid), (author, aid), (reporter, rid) = actors
    base = space(owner)
    for member in (author, reporter):
        join(owner, member, base)
    path = room(owner, base, [aid, rid])
    if with_channel:
        owner.put(base + '/channels/email', json={'enabled': True, 'provider_ref': 'mail_primary'}).raise_for_status()
        reporter.put(base + '/channel-operations/preferences/email', json={'enabled': True}).raise_for_status()
    first = author.post(path + '/messages', json={'body': 'PRIVATE_REPORTED_BODY', 'request_key': uuid4().hex})
    first.raise_for_status()
    second = author.post(path + '/messages', json={'body': 'UNREPORTED_BODY', 'request_key': uuid4().hex})
    second.raise_for_status()
    return dict(owner=owner, author=author, reporter=reporter, other=other, base=base, path=path,
                author_id=aid, reporter_id=rid, owner_id=oid, other_id=xid, message_id=first.json()['id'],
                other_message_id=second.json()['id'], tenant_id=base.rsplit('/', 1)[1])


def report_body(**values):
    return {'request_key': uuid4().hex, 'reason_code': 'privacy', 'reason': 'PRIVATE_REPORT_REASON',
            'consent': True, 'consent_version': rules.POLICY_VERSION, **values}


def submit_report(env, **values):
    payload = report_body(**values)
    endpoint = env['path'] + '/messages/' + env['message_id'] + '/report'
    response = env['reporter'].post(endpoint, json=payload)
    response.raise_for_status()
    return response.json()['report'], payload


def decision(env, ident, action, *, reviewer=None, **values):
    endpoint = env['base'] + '/chat/moderation/' + ident
    client = reviewer or env['owner']
    detail = client.get(endpoint)
    detail.raise_for_status()
    detail = detail.json()
    body = {'request_key': uuid4().hex, 'action': action, 'reason_code': 'other',
            'reason': 'PRIVATE_DECISION_REASON', 'expected_revision': detail['report']['revision'],
            'expected_visibility_revision': detail['visibility']['revision'], **values}
    return client.post(endpoint + '/decision', json=body), body


def independent_appeal_reviewer(env, ident):
    join(env['owner'], env['other'], env['base'])
    endpoint = env['base'] + '/chat/moderation/' + ident
    detail = env['owner'].get(endpoint).json()
    result = env['owner'].post(endpoint + '/reviewers', json={
        'request_key': uuid4().hex, 'reviewer_id': env['other_id'], 'scope': 'appeal',
        'duration_minutes': 60, 'expected_revision': detail['report']['revision']})
    result.raise_for_status()
    return env['other']


def test_consent_grants_only_reported_snapshot_and_never_room_or_attachments(actors, app):
    env = setup_chat(actors)
    policy = env['reporter'].get(env['base'] + '/chat/moderation/policy').json()
    assert policy['scope'] == 'reported_message_snapshot_only' and policy['attachments_shared'] is False
    assert policy['temporary_delegation'] is True and policy['owner_only_policy']['temporary_delegation'] is False
    report, payload = submit_report(env)
    endpoint = env['path'] + '/messages/' + env['message_id'] + '/report'
    assert env['reporter'].post(endpoint, json=payload).json()['report']['id'] == report['id']
    assert env['reporter'].post(endpoint, json={**payload, 'reason': 'changed'}).status_code == 409
    queue_path = env['base'] + '/chat/moderation'
    assert env['reporter'].get(queue_path).json()['reports'] == []
    queue = env['owner'].get(queue_path)
    assert queue.is_success and 'no-store' in queue.headers['cache-control']
    assert 'PRIVATE_REPORTED_BODY' not in queue.text
    detail = env['owner'].get(queue_path + '/' + report['id'])
    assert detail.json()['message_snapshot']['body'] == 'PRIVATE_REPORTED_BODY'
    assert 'UNREPORTED_BODY' not in detail.text and 'files' not in detail.json()
    assert env['owner'].get(env['path']).status_code == 404
    assert env['owner'].get(env['path'] + '/search', params={'q': 'BODY'}).status_code == 404
    assert env['owner'].get(env['path'] + '/files').status_code == 404
    own = env['reporter'].get(env['path'] + '/reports').json()
    assert [row['id'] for row in own['reports']] == [report['id']]
    assert env['author'].get(env['path'] + '/reports').json()['reports'] == []
    with app.state.engine.connect() as tx:
        logged = list(tx.execute(select(audit.c.details).where(audit.c.action.like('tenant_chat_%'))).scalars())
        encoded = json.dumps(logged)
        assert 'PRIVATE_REPORTED_BODY' not in encoded and 'PRIVATE_REPORT_REASON' not in encoded
        assert tx.execute(select(reports.c.body_snapshot)).scalar_one() == 'PRIVATE_REPORTED_BODY'


@pytest.mark.parametrize('change', [{'consent': False}, {'consent_version': 'old-policy'}, {'reason': ''},
                                   {'reason_code': 'unknown'}, {'include_room': True}])
def test_report_inputs_fail_without_creating_a_snapshot(actors, app, change):
    env = setup_chat(actors)
    response = env['reporter'].post(env['path'] + '/messages/' + env['message_id'] + '/report',
                                    json=report_body(**change))
    assert response.status_code == 422
    with app.state.engine.connect() as tx:
        assert tx.execute(select(reports.c.id)).first() is None


def test_hide_appeal_restore_is_reversible_and_updates_existing_poll_cursor(actors, app):
    env = setup_chat(actors)
    before = env['reporter'].get(env['path']).json()
    report, payload = submit_report(env)
    hidden, hide_body = decision(env, report['id'], 'hide')
    assert hidden.is_success, hidden.text
    endpoint = env['base'] + '/chat/moderation/' + report['id'] + '/decision'
    assert env['owner'].post(endpoint, json=hide_body).json() == hidden.json()
    polled = env['reporter'].get(env['path'], params={'after': before['next_cursor'], 'after_moderation': 0}).json()
    assert polled['messages'] == [] and polled['moderation_changes'][0]['hidden'] is True
    assert polled['moderation_changes'][0]['body'] == '' and 'PRIVATE_REPORTED_BODY' not in json.dumps(polled)
    current = env['reporter'].get(env['path']).json()
    assert next(row for row in current['messages'] if row['id'] == env['message_id'])['body'] == ''
    assert env['reporter'].get(env['path'] + '/search', params={'q': 'PRIVATE_REPORTED_BODY'}).json()['messages'] == []
    assert env['reporter'].post(env['path'] + '/messages/' + env['message_id'] + '/report', json=payload).json()['report']['state'] == 'hidden'
    author_path = env['path'] + '/messages/' + env['message_id']
    author_status = env['author'].get(author_path + '/moderation').json()
    assert author_status['can_appeal'] is True and 'reporter_id' not in author_status['report']
    assert 'PRIVATE_REPORT_REASON' not in json.dumps(author_status)
    assert env['reporter'].get(author_path + '/moderation').status_code == 404
    appeal_body = {'request_key': uuid4().hex, 'reason': 'PRIVATE_APPEAL_REASON',
                  'consent': True, 'consent_version': rules.POLICY_VERSION,
                  'expected_revision': author_status['report']['revision'],
                  'expected_visibility_revision': author_status['visibility_revision']}
    appealed = env['author'].post(author_path + '/appeal', json=appeal_body)
    assert appealed.is_success, appealed.text
    assert env['author'].post(author_path + '/appeal', json=appeal_body).json() == appealed.json()
    stale = env['owner'].post(endpoint, json={**hide_body, 'request_key': uuid4().hex, 'action': 'restore'})
    assert stale.status_code == 409
    reviewer = independent_appeal_reviewer(env, report['id'])
    restored, _ = decision(env, report['id'], 'restore', reviewer=reviewer)
    assert restored.is_success and restored.json()['hidden'] is False
    restored_poll = env['author'].get(env['path'], params={'after': 2,
        'after_moderation': polled['next_moderation_cursor']}).json()
    assert restored_poll['moderation_changes'][0]['body'] == 'PRIVATE_REPORTED_BODY'
    with app.state.engine.connect() as tx:
        assert tx.execute(select(messages.c.body).where(messages.c.id == env['message_id'])).scalar_one() == 'PRIVATE_REPORTED_BODY'
        assert len(tx.execute(select(actions)).all()) == 3
        assert tx.execute(select(visibility.c.hidden)).scalar_one() is False
        encoded = json.dumps(list(tx.execute(select(audit.c.details).where(audit.c.action.like('tenant_chat_%'))).scalars()))
        for secret in ('PRIVATE_REPORTED_BODY', 'PRIVATE_REPORT_REASON', 'PRIVATE_DECISION_REASON', 'PRIVATE_APPEAL_REASON'):
            assert secret not in encoded


def test_scope_csrf_revocation_and_membership_generation_are_preserved(actors, app):
    env = setup_chat(actors)
    foreign = space(env['other'])
    endpoint = env['path'] + '/messages/' + env['message_id'] + '/report'
    assert env['reporter'].post(endpoint, json=report_body(), headers={'X-CSRF': 'wrong'}).status_code == 403
    assert env['owner'].post(endpoint, json=report_body()).status_code == 404
    report, _ = submit_report(env)
    assert env['other'].get(foreign + '/chat/moderation/' + report['id']).status_code == 404
    assert env['other'].post(foreign + '/chat/moderation/' + report['id'] + '/decision', json={
        'request_key': uuid4().hex, 'action': 'hide', 'reason_code': 'privacy', 'reason': 'reason',
        'expected_revision': 1, 'expected_visibility_revision': 0}).status_code == 404
    hidden, _ = decision(env, report['id'], 'hide')
    hidden.raise_for_status()
    env['owner'].delete(env['path'] + '/participants/' + env['reporter_id']).raise_for_status()
    assert env['reporter'].get(env['path'], params={'after': 2, 'after_moderation': 0}).status_code == 404
    assert env['reporter'].get(env['path'] + '/reports').status_code == 404
    env['owner'].delete(env['base'] + '/members/' + env['reporter_id']).raise_for_status()
    join(env['owner'], env['reporter'], env['base'])
    assert env['reporter'].get(env['path']).status_code == 404
    env['owner'].put(env['path'] + '/participants/' + env['reporter_id']).raise_for_status()
    assert env['reporter'].get(env['path'] + '/reports').json()['reports'] == []
    env['owner'].delete(env['path'] + '/participants/' + env['author_id']).raise_for_status()
    assert env['author'].post(env['path'] + '/messages/' + env['message_id'] + '/appeal', json={
        'request_key': uuid4().hex, 'reason': 'appeal', 'expected_revision': 2,
        'expected_visibility_revision': 1}).status_code == 404


def test_owner_transfer_revokes_queue_authority_without_adding_room_access(actors, app):
    env = setup_chat(actors)
    report, _ = submit_report(env)
    transfer = env['owner'].post(env['base'] + '/ownership-transfers', json={
        'target_user_id': env['reporter_id'], 'request_key': uuid4().hex})
    transfer.raise_for_status()
    env['reporter'].post(env['base'] + '/ownership-transfers/' + transfer.json()['transfer']['id'] + '/accept').raise_for_status()
    assert env['owner'].get(env['base'] + '/chat/moderation/' + report['id']).status_code == 404
    assert env['owner'].get(env['path']).status_code == 404
    assert env['reporter'].get(env['base'] + '/chat/moderation/' + report['id']).is_success


@pytest.fixture(params=['native', 'memory'] if os.name == 'posix' else ['memory'])
def moderation_storage(request, monkeypatch):
    # Keep the production size and digest verification in PrivateChatArtifacts.read.
    if request.param == 'native':
        return
    from app.infrastructure.tenant_chat_artifacts import PrivateChatArtifacts
    from app.domain.errors import Unavailable
    if os.name != 'posix':
        with pytest.raises(Unavailable, match='CHAT_FILES_POSIX_REQUIRED'):
            PrivateChatArtifacts(None)
    files = {}

    def write(_store, data):
        key = uuid4().hex + '.blob'
        files[key] = data
        return key

    def open_blob(store, key, size):
        return io.BytesIO(files[store._name(key)])

    monkeypatch.setattr(PrivateChatArtifacts, '__init__', lambda self, root: None)
    monkeypatch.setattr(PrivateChatArtifacts, 'write', write)
    monkeypatch.setattr(PrivateChatArtifacts, 'open', open_blob)
    monkeypatch.setattr(PrivateChatArtifacts, 'close', lambda self: None)



def test_hidden_attachments_cannot_be_listed_downloaded_or_uploaded_and_restore_keeps_bytes(actors, app, moderation_storage):
    env = setup_chat(actors)
    upload = env['path'] + '/messages/' + env['message_id'] + '/files'
    params = {'filename': 'private.txt', 'media_type': 'text/plain', 'request_key': uuid4().hex}
    attached = env['author'].post(upload, params=params, content=b'PRIVATE_FILE_CONTENT')
    attached.raise_for_status()
    download = env['path'] + '/files/' + attached.json()['id']
    assert env['reporter'].get(download).content == b'PRIVATE_FILE_CONTENT'
    report, _ = submit_report(env)
    detail = env['owner'].get(env['base'] + '/chat/moderation/' + report['id'])
    assert 'PRIVATE_FILE_CONTENT' not in detail.text and 'private.txt' not in detail.text
    assert env['owner'].get(download).status_code == 404
    hidden, _ = decision(env, report['id'], 'hide')
    hidden.raise_for_status()
    assert env['reporter'].get(download).status_code == 404
    assert env['reporter'].get(env['path'] + '/files').json()['files'] == []
    assert env['author'].post(upload, params={**params, 'request_key': uuid4().hex}, content=b'new').status_code == 404
    restored, _ = decision(env, report['id'], 'restore')
    restored.raise_for_status()
    assert env['reporter'].get(download).content == b'PRIVATE_FILE_CONTENT'


def test_hide_cancels_pending_notifications_without_sending_or_reviving_them(actors, app):
    env = setup_chat(actors, with_channel=True)
    report, _ = submit_report(env)
    hidden, _ = decision(env, report['id'], 'hide')
    hidden.raise_for_status()
    with app.state.engine.begin() as tx:
        row = tx.execute(select(intents).where(intents.c.message_id == env['message_id'])).mappings().one()
        assert row['state'] == 'cancelled'
        legacy = tx.execute(select(outbox.c.id).where(outbox.c.message_id == env['message_id'])).scalar_one()
        assert persistence.tenant_chat.claim(tx, legacy, 'unused', '2090-01-01', '2090-01-02') is None
    restored, _ = decision(env, report['id'], 'restore')
    restored.raise_for_status()
    with app.state.engine.begin() as tx:
        assert tx.execute(select(intents.c.state).where(intents.c.id == row['id'])).scalar_one() == 'cancelled'
        assert persistence.tenant_chat.claim(tx, legacy, 'unused', '2090-01-01', '2090-01-02') is None
        assert tx.execute(select(messages.c.id).where(messages.c.room_id == env['path'].rsplit('/', 1)[1])).all()


def test_multiple_reports_cannot_override_a_newer_message_visibility_decision(actors, app):
    env = setup_chat(actors)
    first, _ = submit_report(env)
    endpoint = env['path'] + '/messages/' + env['message_id'] + '/report'
    second = env['author'].post(endpoint, json=report_body())
    second.raise_for_status()
    other_id = second.json()['report']['id']
    hidden, _ = decision(env, first['id'], 'hide')
    hidden.raise_for_status()
    endpoint = env['base'] + '/chat/moderation/' + other_id + '/decision'
    response = env['owner'].post(endpoint, json={
        'request_key': uuid4().hex, 'action': 'hide', 'reason_code': 'privacy', 'reason': 'stale view',
        'expected_revision': 1, 'expected_visibility_revision': 0})
    assert response.status_code == 409
    assert env['author'].get(env['path'] + '/messages/' + env['message_id'] + '/moderation').json()['report']['id'] == first['id']


def test_parallel_reports_replay_and_only_one_competing_decision_commits(actors, app):
    env = setup_chat(actors)
    endpoint = env['path'] + '/messages/' + env['message_id'] + '/report'
    payload = report_body()
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda _: env['reporter'].post(endpoint, json=payload), range(2)))
    assert all(reply.is_success for reply in replies), [reply.text for reply in replies]
    assert replies[0].json() == replies[1].json()
    ident = replies[0].json()['report']['id']
    endpoint = env['base'] + '/chat/moderation/' + ident + '/decision'
    bodies = [{'request_key': uuid4().hex, 'action': action, 'reason_code': 'other', 'reason': 'reviewed',
               'expected_revision': 1, 'expected_visibility_revision': 0} for action in ('hide', 'dismiss')]
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda body: env['owner'].post(endpoint, json=body), bodies))
    assert sorted(reply.status_code for reply in replies) == [200, 409]
    with app.state.engine.connect() as tx:
        assert tx.execute(select(reports.c.revision).where(reports.c.id == ident)).scalar_one() == 2
        assert len(tx.execute(select(actions)).all()) == 1


def test_dismissal_and_upheld_appeal_keep_reasoned_reversible_history(actors, app):
    env = setup_chat(actors)
    report, _ = submit_report(env)
    assert decision(env, report['id'], 'restore')[0].status_code == 409
    assert decision(env, report['id'], 'dismiss', reason='')[0].status_code == 422
    dismissed, _ = decision(env, report['id'], 'dismiss')
    assert dismissed.is_success and dismissed.json()['hidden'] is False
    with app.state.engine.connect() as tx:
        assert tx.execute(select(visibility)).first() is None
    hidden, _ = decision(env, report['id'], 'hide')
    hidden.raise_for_status()
    endpoint = env['path'] + '/messages/' + env['message_id']
    current = env['author'].get(endpoint + '/moderation').json()
    env['author'].post(endpoint + '/appeal', json={'request_key': uuid4().hex, 'reason': 'Please reconsider',
        'consent': True, 'consent_version': rules.POLICY_VERSION,
        'expected_revision': current['report']['revision'],
        'expected_visibility_revision': current['visibility_revision']}).raise_for_status()
    reviewer = independent_appeal_reviewer(env, report['id'])
    upheld, _ = decision(env, report['id'], 'uphold', reviewer=reviewer)
    assert upheld.is_success and upheld.json()['state'] == 'hidden'
    assert env['author'].get(env['path'] + '/search', params={'q': 'PRIVATE_REPORTED_BODY'}).json()['messages'] == []
    decision(env, report['id'], 'restore')[0].raise_for_status()
    detail = env['owner'].get(env['base'] + '/chat/moderation/' + report['id']).json()
    assert [item['action'] for item in detail['history']] == ['restore', 'uphold', 'appeal', 'hide', 'dismiss']
    assert all(item['reason'] for item in detail['history'])


def test_moderation_rules_reject_invalid_revisions_and_preserve_tombstone_sequence():
    for value in (True, -1, 2.5, '1', 2147483647):
        with pytest.raises(InvalidInput):
            rules.revision(value)
    row = {'id': 'message', 'author_id': 'author', 'sequence': 7, 'body': 'PRIVATE_BODY',
           'created_at': 'date', 'hidden': True, 'visibility_revision': 2}
    view = rules.participant_message(row)
    assert view['sequence'] == 7 and view['body'] == '' and view['hidden'] is True
    with pytest.raises(Conflict):
        rules.unchanged({'revision': 2}, row, 1, 2)
