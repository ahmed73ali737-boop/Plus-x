"""Prepared delegation regression scenarios. Execution is deferred by the owner.

All accounts, messages, files, clocks, and tenants here are synthetic. No provider
activation, hosted CI, external delivery, or production migration is involved.
"""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.application import tenant_chat_moderation as moderation
from app.domain import tenant_chat_moderation as rules
from app.infrastructure.persistence.tables import audit
from app.infrastructure.persistence.tenant_chat_moderation_tables import consents, reports, reviewer_grants, actions
from tests.test_tenant_chat_files import app, base_app
from tests.test_tenant_support import actors, space, join
from tests.test_tenant_chat_moderation import setup_chat, submit_report, decision


def report_path(env, ident):
    return env['base'] + '/chat/moderation/' + ident


def join_reviewer(env):
    join(env['owner'], env['other'], env['base'])


def assignment(env, ident, **changes):
    detail = env['owner'].get(report_path(env, ident)).json()
    return {'request_key': uuid4().hex, 'reviewer_id': env['other_id'],
            'scope': 'appeal' if detail['report']['state'] == 'appealed' else 'report',
            'duration_minutes': 60, 'expected_revision': detail['report']['revision'], **changes}


def assign(env, ident, **changes):
    payload = assignment(env, ident, **changes)
    response = env['owner'].post(report_path(env, ident) + '/reviewers', json=payload)
    return response, payload


def change_report_consent(env, ident, version, **changes):
    current = env['reporter'].get(env['path'] + '/reports').json()
    report = next(row for row in current['reports'] if row['id'] == ident)
    payload = {'request_key': uuid4().hex, 'consent': True, 'consent_version': version,
               'expected_revision': report['revision'], **changes}
    response = env['reporter'].post(env['path'] + '/reports/' + ident + '/consent', json=payload)
    return response, payload


def author_appeal(env, *, version=rules.POLICY_VERSION):
    endpoint = env['path'] + '/messages/' + env['message_id']
    status = env['author'].get(endpoint + '/moderation').json()
    payload = {'request_key': uuid4().hex, 'reason': 'PRIVATE_APPEAL_REASON',
               'expected_revision': status['report']['revision'],
               'expected_visibility_revision': status['visibility_revision']}
    if version is not None:
        payload.update(consent=True, consent_version=version)
    result = env['author'].post(endpoint + '/appeal', json=payload)
    result.raise_for_status()
    return result.json(), payload


def renew_appeal_consent(env, version=rules.POLICY_VERSION):
    endpoint = env['path'] + '/messages/' + env['message_id']
    status = env['author'].get(endpoint + '/moderation').json()
    payload = {'request_key': uuid4().hex, 'consent': True, 'consent_version': version,
               'expected_revision': status['report']['revision']}
    result = env['author'].post(endpoint + '/appeal-consent', json=payload)
    return result, payload


def test_v1_is_owner_only_until_reporter_explicitly_renews_and_original_receipt_stays_intact(actors, app):
    env = setup_chat(actors)
    join_reviewer(env)
    report, original = submit_report(env, consent_version=rules.LEGACY_POLICY_VERSION)
    denied, _ = assign(env, report['id'])
    assert denied.status_code == 409 and denied.json()['detail'] == 'CHAT_REVIEWER_CONSENT_REQUIRED'
    assert env['other'].get(report_path(env, report['id'])).status_code == 404
    with app.state.engine.connect() as tx:
        before = dict(tx.execute(select(reports).where(reports.c.id == report['id'])).mappings().one())
    bad, payload = change_report_consent(env, report['id'], rules.POLICY_VERSION, consent=False)
    assert bad.status_code == 422
    endpoint = env['path'] + '/reports/' + report['id'] + '/consent'
    assert env['author'].post(endpoint, json={**payload, 'consent': True}).status_code == 404
    renewed, payload = change_report_consent(env, report['id'], rules.POLICY_VERSION)
    renewed.raise_for_status()
    assert env['reporter'].post(endpoint, json=payload).json() == renewed.json()
    granted, _ = assign(env, report['id'])
    granted.raise_for_status()
    assert env['other'].get(report_path(env, report['id'])).json()['report']['consent_version'] == rules.POLICY_VERSION
    old_retry = env['reporter'].post(env['path'] + '/messages/' + env['message_id'] + '/report', json=original)
    assert old_retry.is_success and old_retry.json()['report']['id'] == report['id']
    with app.state.engine.connect() as tx:
        after = dict(tx.execute(select(reports).where(reports.c.id == report['id'])).mappings().one())
        for field in ('body_snapshot', 'consent_version', 'consented_at', 'request_hash', 'reason'):
            assert after[field] == before[field]
        assert tx.execute(select(consents.c.id)).all() and after['consent_version'] == rules.LEGACY_POLICY_VERSION


def test_delegate_queue_and_actions_are_one_report_without_room_search_or_file_authority(actors, app, monkeypatch):
    env = setup_chat(actors)
    join_reviewer(env)
    report, _ = submit_report(env)
    unrelated = env['reporter'].post(env['path'] + '/messages/' + env['other_message_id'] + '/report', json={
        'request_key': uuid4().hex, 'reason_code': 'other', 'reason': 'UNRELATED_REASON',
        'consent': True, 'consent_version': rules.POLICY_VERSION})
    unrelated.raise_for_status()
    if os.name != 'posix':
        # Keep production storage fail-closed. Exercise the authorization and
        # attachment metadata on Windows with synthetic bytes held in memory.
        from app.infrastructure.tenant_chat_artifacts import PrivateChatArtifacts
        from app.domain.errors import Unavailable
        with pytest.raises(Unavailable, match='CHAT_FILES_POSIX_REQUIRED'):
            PrivateChatArtifacts(None)
        files = {}
        def write(_store, data):
            key = uuid4().hex + '.blob'
            files[key] = data
            return key
        monkeypatch.setattr(PrivateChatArtifacts, '__init__', lambda self, root: None)
        monkeypatch.setattr(PrivateChatArtifacts, 'write', write)
        monkeypatch.setattr(PrivateChatArtifacts, 'close', lambda self: None)
    attached = env['author'].post(env['path'] + '/messages/' + env['message_id'] + '/files',
        params={'filename': 'secret.txt', 'media_type': 'text/plain', 'request_key': uuid4().hex}, content=b'PRIVATE_FILE')
    attached.raise_for_status()
    grant, payload = assign(env, report['id'])
    grant.raise_for_status()
    assert env['owner'].post(report_path(env, report['id']) + '/reviewers', json=payload).json() == grant.json()
    assert assign(env, report['id'])[0].status_code == 409
    queue = env['other'].get(env['base'] + '/chat/moderation', params={'status': ''})
    assert 'no-store' in queue.headers['cache-control']
    assert [row['id'] for row in queue.json()['reports']] == [report['id']]
    assert queue.json()['reviewer_role'] == 'reviewer'
    for secret in ('PRIVATE_REPORTED_BODY', 'PRIVATE_REPORT_REASON', 'UNRELATED_REASON'):
        assert secret not in queue.text
    detail = env['other'].get(report_path(env, report['id'])).json()
    assert detail['message_snapshot']['body'] == 'PRIVATE_REPORTED_BODY'
    assert detail['access']['grant']['id'] == grant.json()['grant']['id']
    assert detail['access']['room_access_granted'] is False and detail['access']['can_manage_reviewers'] is False
    assert 'UNREPORTED_BODY' not in json.dumps(detail) and 'secret.txt' not in json.dumps(detail)
    assert env['other'].get(report_path(env, unrelated.json()['report']['id'])).status_code == 404
    for suffix in ('', '/files', '/search?q=BODY', '/files/' + attached.json()['id']):
        assert env['other'].get(env['path'] + suffix).status_code == 404
    assert env['other'].get(report_path(env, report['id']) + '/reviewer-candidates').status_code == 403
    hidden, hide_payload = decision(env, report['id'], 'hide', reviewer=env['other'])
    hidden.raise_for_status()
    assert env['other'].post(report_path(env, report['id']) + '/decision', json=hide_payload).json() == hidden.json()
    with app.state.engine.connect() as tx:
        logged = json.dumps(list(tx.execute(select(audit.c.details).where(audit.c.action.like('tenant_chat_%'))).scalars()))
        for secret in ('PRIVATE_REPORTED_BODY', 'PRIVATE_REPORT_REASON', 'PRIVATE_DECISION_REASON', 'PRIVATE_FILE'):
            assert secret not in logged


@pytest.mark.parametrize('duration', [0, 14, 1441, True, '60', 15.5])
def test_grant_duration_is_explicitly_bounded(actors, app, duration):
    env = setup_chat(actors)
    join_reviewer(env)
    report, _ = submit_report(env)
    response, _ = assign(env, report['id'], duration_minutes=duration)
    assert response.status_code == 422
    with app.state.engine.connect() as tx:
        assert tx.execute(select(reviewer_grants.c.id)).first() is None


def test_author_reporter_owner_and_foreign_member_cannot_be_assigned(actors, app):
    env = setup_chat(actors)
    report, _ = submit_report(env)
    assert assign(env, report['id'])[0].status_code == 404
    for target in ('author_id', 'reporter_id', 'owner_id'):
        response, _ = assign(env, report['id'], reviewer_id=env[target])
        assert response.status_code == 409
    candidates = env['owner'].get(report_path(env, report['id']) + '/reviewer-candidates').json()
    assert candidates['reviewers'] == []
    join_reviewer(env)
    candidates = env['owner'].get(report_path(env, report['id']) + '/reviewer-candidates').json()
    assert [row['user_id'] for row in candidates['reviewers']] == [env['other_id']]


def test_revoke_prevents_snapshot_and_replay_and_expiry_is_checked_without_worker(actors, app, monkeypatch):
    env = setup_chat(actors)
    join_reviewer(env)
    report, _ = submit_report(env)
    grant, _ = assign(env, report['id'], duration_minutes=15)
    grant.raise_for_status()
    hidden, payload = decision(env, report['id'], 'hide', reviewer=env['other'])
    hidden.raise_for_status()
    path = report_path(env, report['id'])
    revoke = {'request_key': uuid4().hex, 'expected_revision': hidden.json()['revision']}
    revoked = env['owner'].post(path + '/reviewers/' + grant.json()['grant']['id'] + '/revoke', json=revoke)
    revoked.raise_for_status()
    assert env['owner'].post(path + '/reviewers/' + grant.json()['grant']['id'] + '/revoke', json=revoke).json() == revoked.json()
    assert env['other'].get(path).status_code == 404
    assert env['other'].get(path + '/access').status_code == 404
    assert env['other'].post(path + '/decision', json=payload).status_code == 404
    grant2, _ = assign(env, report['id'], duration_minutes=15)
    grant2.raise_for_status()
    assert env['other'].post(path + '/decision', json=payload).status_code == 409
    monkeypatch.setattr(moderation, 'now', lambda: grant2.json()['grant']['expires_at'])
    assert env['other'].get(path).status_code == 404
    assert env['other'].get(env['base'] + '/chat/moderation', params={'status': ''}).json()['reports'] == []
    history = env['owner'].get(path + '/reviewers').json()['grants']
    assert history[0]['status'] == 'expired' and history[1]['status'] == 'revoked'
    with app.state.engine.connect() as tx:
        assert tx.execute(select(reports.c.body_snapshot)).scalar_one() == 'PRIVATE_REPORTED_BODY'
        assert len(tx.execute(select(actions)).all()) == 1


def test_consent_withdrawal_is_reversible_but_old_grants_never_revive(actors, app):
    env = setup_chat(actors)
    join_reviewer(env)
    report, _ = submit_report(env)
    grant, _ = assign(env, report['id'])
    grant.raise_for_status()
    change_report_consent(env, report['id'], rules.LEGACY_POLICY_VERSION)[0].raise_for_status()
    assert env['other'].get(report_path(env, report['id'])).status_code == 404
    assert env['owner'].get(report_path(env, report['id'])).is_success
    change_report_consent(env, report['id'], rules.POLICY_VERSION)[0].raise_for_status()
    assert env['other'].get(report_path(env, report['id'])).status_code == 404
    replacement, _ = assign(env, report['id'])
    replacement.raise_for_status()
    assert replacement.json()['grant']['id'] != grant.json()['grant']['id']
    assert env['other'].get(report_path(env, report['id'])).is_success


def test_removal_rejoin_and_owner_roundtrip_do_not_restore_old_authority(actors, app):
    env = setup_chat(actors)
    join_reviewer(env)
    report, _ = submit_report(env)
    grant, payload = assign(env, report['id'])
    grant.raise_for_status()
    path = report_path(env, report['id'])
    env['owner'].delete(env['base'] + '/members/' + env['other_id']).raise_for_status()
    assert env['other'].get(path).status_code == 404
    join_reviewer(env)
    assert env['other'].get(path).status_code == 404
    replay = env['owner'].post(path + '/reviewers', json=payload)
    assert replay.json()['grant']['id'] == grant.json()['grant']['id'] and replay.json()['grant']['status'] == 'invalidated'
    fresh, fresh_payload = assign(env, report['id'])
    fresh.raise_for_status()
    offer = env['owner'].post(env['base'] + '/ownership-transfers', json={
        'target_user_id': env['reporter_id'], 'request_key': uuid4().hex}).json()['transfer']
    env['reporter'].post(env['base'] + '/ownership-transfers/' + offer['id'] + '/accept').raise_for_status()
    assert env['other'].get(path).status_code == 404
    returned = env['reporter'].post(env['base'] + '/ownership-transfers', json={
        'target_user_id': env['owner_id'], 'request_key': uuid4().hex}).json()['transfer']
    env['owner'].post(env['base'] + '/ownership-transfers/' + returned['id'] + '/accept').raise_for_status()
    assert env['other'].get(path).status_code == 404
    assert env['owner'].post(path + '/reviewers', json=fresh_payload).status_code == 409
    assert env['owner'].get(env['path']).status_code == 404


def test_appeal_requires_independent_actor_and_its_authors_separate_consent(actors, app):
    env = setup_chat(actors)
    join_reviewer(env)
    report, _ = submit_report(env)
    decision(env, report['id'], 'hide')[0].raise_for_status()
    author_appeal(env, version=None)
    path = report_path(env, report['id'])
    detail = env['owner'].get(path).json()
    assert detail['access']['allowed_actions'] == []
    assert detail['access']['decision_block'] == 'CHAT_APPEAL_INDEPENDENT_REVIEW_REQUIRED'
    assert decision(env, report['id'], 'uphold')[0].status_code == 403
    refused, _ = assign(env, report['id'])
    assert refused.status_code == 409 and refused.json()['detail'] == 'CHAT_APPEAL_CONSENT_REQUIRED'
    renewed, payload = renew_appeal_consent(env)
    renewed.raise_for_status()
    appeal_path = env['path'] + '/messages/' + env['message_id'] + '/appeal-consent'
    assert env['author'].post(appeal_path, json=payload).json() == renewed.json()
    assert env['reporter'].post(appeal_path, json=payload).status_code == 404
    grant, _ = assign(env, report['id'])
    grant.raise_for_status()
    detail = env['other'].get(path).json()
    assert detail['report']['appeal_reason'] == 'PRIVATE_APPEAL_REASON'
    assert detail['access']['grant']['scope'] == 'appeal'
    assert set(detail['access']['allowed_actions']) == {'restore', 'uphold'}
    restored, receipt = decision(env, report['id'], 'restore', reviewer=env['other'])
    restored.raise_for_status()
    assert env['other'].post(path + '/decision', json=receipt).json() == restored.json()
    closed = env['other'].get(path).json()
    assert closed['access']['allowed_actions'] == [] and closed['access']['decision_block'] == 'CHAT_APPEAL_REVIEW_CLOSED'
    assert env['other'].get(env['path']).status_code == 404


def test_primary_grant_ends_on_appeal_and_does_not_revive_after_independent_resolution(actors, app):
    env = setup_chat(actors)
    join_reviewer(env)
    report, _ = submit_report(env)
    assign(env, report['id'])[0].raise_for_status()
    decision(env, report['id'], 'hide', reviewer=env['other'])[0].raise_for_status()
    author_appeal(env)
    path = report_path(env, report['id'])
    assert env['other'].get(path).status_code == 404
    denied, _ = assign(env, report['id'])
    assert denied.status_code == 409 and denied.json()['detail'] == 'CHAT_APPEAL_INDEPENDENT_REVIEW_REQUIRED'
    # The owner did not make the appealed decision and can review independently.
    decision(env, report['id'], 'restore')[0].raise_for_status()
    assert env['other'].get(path).status_code == 404
    assert env['owner'].get(path + '/reviewers').json()['grants'][0]['status'] == 'invalidated'


def test_appeal_consent_narrowing_and_next_appeal_do_not_reuse_an_old_grant(actors, app):
    env = setup_chat(actors)
    join_reviewer(env)
    report, _ = submit_report(env)
    decision(env, report['id'], 'hide')[0].raise_for_status()
    author_appeal(env)
    grant, _ = assign(env, report['id'])
    grant.raise_for_status()
    renew_appeal_consent(env, rules.LEGACY_POLICY_VERSION)[0].raise_for_status()
    path = report_path(env, report['id'])
    assert env['other'].get(path).status_code == 404
    renew_appeal_consent(env)[0].raise_for_status()
    assert env['other'].get(path).status_code == 404
    assign(env, report['id'])[0].raise_for_status()
    decision(env, report['id'], 'uphold', reviewer=env['other'])[0].raise_for_status()
    author_appeal(env)
    assert env['other'].get(path).status_code == 404
    assert env['owner'].get(path + '/reviewer-candidates').json()['reviewers'] == []
    assert assign(env, report['id'])[0].status_code == 409


def test_legacy_decision_reasons_and_appeal_text_are_not_silently_expanded(actors, app):
    env = setup_chat(actors)
    join_reviewer(env)
    report, _ = submit_report(env, consent_version=rules.LEGACY_POLICY_VERSION)
    decision(env, report['id'], 'hide')[0].raise_for_status()
    author_appeal(env, version=None)
    change_report_consent(env, report['id'], rules.POLICY_VERSION)[0].raise_for_status()
    assert assign(env, report['id'])[0].json()['detail'] == 'CHAT_APPEAL_CONSENT_REQUIRED'
    renew_appeal_consent(env)[0].raise_for_status()
    assign(env, report['id'])[0].raise_for_status()
    detail = env['other'].get(report_path(env, report['id'])).json()
    assert detail['report']['appeal_reason'] == 'PRIVATE_APPEAL_REASON'
    assert detail['report']['decision_reason'] is None
    assert 'PRIVATE_DECISION_REASON' not in json.dumps(detail)
    assert all(item['reason'] is None for item in detail['history'])
    assert 'PRIVATE_DECISION_REASON' in env['owner'].get(report_path(env, report['id'])).text


def test_owner_conflict_is_visible_but_never_allows_a_self_decision(actors, app):
    env = setup_chat(actors)
    report, _ = submit_report(env)
    offer = env['owner'].post(env['base'] + '/ownership-transfers', json={
        'target_user_id': env['reporter_id'], 'request_key': uuid4().hex}).json()['transfer']
    env['reporter'].post(env['base'] + '/ownership-transfers/' + offer['id'] + '/accept').raise_for_status()
    path = report_path(env, report['id'])
    detail = env['reporter'].get(path).json()
    assert detail['access']['can_manage_reviewers'] is True and detail['access']['allowed_actions'] == []
    assert detail['access']['decision_block'] == 'CHAT_REVIEWER_CONFLICT_OF_INTEREST'
    payload = {'request_key': uuid4().hex, 'action': 'hide', 'reason_code': 'other', 'reason': 'self decision',
               'expected_revision': detail['report']['revision'], 'expected_visibility_revision': detail['visibility']['revision']}
    assert env['reporter'].post(path + '/decision', json=payload).status_code == 403
    candidates = env['reporter'].get(path + '/reviewer-candidates').json()['reviewers']
    assert [candidate['user_id'] for candidate in candidates] == [env['owner_id']]


def test_grant_and_consent_routes_keep_csrf_tenant_scope_and_atomic_replay(actors, app):
    env = setup_chat(actors)
    join_reviewer(env)
    report, _ = submit_report(env)
    path = report_path(env, report['id'])
    payload = assignment(env, report['id'])
    assert env['owner'].post(path + '/reviewers', json=payload, headers={'X-CSRF': 'wrong'}).status_code == 403
    foreign = space(env['other']) + '/chat/moderation/' + report['id']
    assert env['other'].get(foreign).status_code == 404
    assert env['other'].post(foreign + '/reviewers', json=payload).status_code == 404
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda _: env['owner'].post(path + '/reviewers', json=payload), range(2)))
    assert all(reply.is_success for reply in replies) and replies[0].json() == replies[1].json()
    assert env['owner'].post(path + '/reviewers', json={**payload, 'duration_minutes': 120}).status_code == 409
    env['owner'].post(env['base'] + '/lifecycle', json={'state': 'suspended', 'revision': 1}).raise_for_status()
    assert env['other'].get(path).status_code == 403
    assert env['owner'].get(path + '/reviewers').status_code == 403
    with app.state.engine.connect() as tx:
        assert len(tx.execute(select(reviewer_grants)).all()) == 1


def test_author_can_narrow_a_previous_reports_appeal_after_visibility_moves_to_another_report(actors, app):
    env = setup_chat(actors)
    join_reviewer(env)
    first, _ = submit_report(env)
    decision(env, first['id'], 'hide')[0].raise_for_status()
    author_appeal(env)
    assign(env, first['id'])[0].raise_for_status()
    decision(env, first['id'], 'restore', reviewer=env['other'])[0].raise_for_status()
    endpoint = env['path'] + '/messages/' + env['message_id']
    second = env['author'].post(endpoint + '/report', json={
        'request_key': uuid4().hex, 'reason_code': 'other', 'reason': 'Another report',
        'consent': True, 'consent_version': rules.POLICY_VERSION}).json()['report']
    decision(env, second['id'], 'hide')[0].raise_for_status()
    scopes = env['author'].get(endpoint + '/appeals')
    assert scopes.is_success and 'PRIVATE_REPORT_REASON' not in scopes.text
    previous = scopes.json()['appeals'][0]
    assert previous['report_id'] == first['id'] and previous['can_change'] is True
    changed = env['author'].post(endpoint + '/appeals/' + first['id'] + '/consent', json={
        'request_key': uuid4().hex, 'consent': True, 'consent_version': rules.LEGACY_POLICY_VERSION,
        'expected_revision': previous['revision']})
    changed.raise_for_status()
    assert env['other'].get(report_path(env, first['id'])).status_code == 404
    assert env['reporter'].get(endpoint + '/appeals').status_code == 404


def test_rejoining_does_not_inherit_report_or_appeal_consent_controls(actors, app):
    env = setup_chat(actors)
    join_reviewer(env)
    report, _ = submit_report(env)
    decision(env, report['id'], 'hide')[0].raise_for_status()
    author_appeal(env, version=None)
    for role in ('reporter', 'author'):
        uid = env[role + '_id']
        env['owner'].delete(env['base'] + '/members/' + uid).raise_for_status()
        join(env['owner'], env[role], env['base'])
        env['owner'].put(env['path'] + '/participants/' + uid).raise_for_status()
    body = {'request_key': uuid4().hex, 'consent': True, 'consent_version': rules.POLICY_VERSION,
            'expected_revision': env['owner'].get(report_path(env, report['id'])).json()['report']['revision']}
    assert env['reporter'].post(env['path'] + '/reports/' + report['id'] + '/consent', json=body).status_code == 404
    endpoint = env['path'] + '/messages/' + env['message_id']
    assert env['author'].post(endpoint + '/appeal-consent', json=body).status_code == 404
    assert env['author'].get(endpoint + '/appeals').json()['appeals'][0]['can_change'] is False
