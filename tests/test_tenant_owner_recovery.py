"""Prepared local owner-recovery acceptance. Execution deliberately deferred.

Synthetic accounts, disposable databases and an injected clock only. These cases
must run after the coordinated SQL061/SQL062 and route/metadata integration.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select

from app.application import tenant_owner_recovery as service_module
from app.application.ports import persistence
from app.core.security import hash_password
from app.domain import tenant_owner_recovery as rules
from app.infrastructure.persistence.tables import audit, notifications, users
from app.infrastructure.persistence.tenant_owner_recovery_tables import cases, actions, attestations
from app.infrastructure.persistence.tenant_tables import tenants, tenant_memberships, tenant_ownerships
from tests.test_tenant_chat import room
from tests.test_tenant_ownership import app
from tests.test_tenant_support import actors, space, join

ADMIN = '/api/admin/tenant-owner-recovery'


@pytest.fixture
def env(app, actors, monkeypatch):
    (examiner, eid), (owner, oid), (requester, rid), (successor, sid) = actors
    clock = {'at': datetime.now(timezone.utc).isoformat()}
    monkeypatch.setattr(service_module, 'now', lambda: clock['at'])
    tenant_base = space(owner)
    join(owner, requester, tenant_base)
    join(owner, successor, tenant_base)
    with ExitStack() as stack:
        added = {}
        for label, role in (('approver', 'platform'), ('executor', 'platform'), ('observer', 'member')):
            ident, password = str(uuid4()), 'Synthetic-Recovery-Password-' + label
            email = 'recovery-' + uuid4().hex + '@example.test'
            with app.state.engine.begin() as tx:
                tx.execute(insert(users).values(id=ident, email=email, name='Synthetic ' + label,
                    role=role, scope_id=None, password_hash=hash_password(password), active=1, must_change_password=0))
            client = stack.enter_context(TestClient(app))
            login = client.post('/api/auth/login', json={'email': email, 'password': password})
            login.raise_for_status()
            client.headers['X-CSRF'] = login.json()['csrf']
            added[label], added[label + '_id'] = client, ident
        join(owner, added['observer'], tenant_base)
        yield {**added, 'owner': owner, 'owner_id': oid, 'requester': requester, 'requester_id': rid,
               'successor': successor, 'successor_id': sid, 'examiner': examiner, 'examiner_id': eid,
               'tenant': tenant_base, 'tenant_id': tenant_base.rsplit('/', 1)[1],
               'base': tenant_base + '/owner-recovery', 'clock': clock, 'app': app}


def request_body(env, **changes):
    return {'request_key': uuid4().hex, 'successor_id': env['successor_id'], 'reason_code': 'account_access_unresolved',
            'claim_reference': 'SYNTHETIC_CLAIM_REF', 'notice_acknowledged': True,
            'policy_version': rules.POLICY_VERSION, **changes}


def create_case(env, **changes):
    body = request_body(env, **changes)
    result = env['requester'].post(env['base'], json=body)
    result.raise_for_status()
    env['case_id'] = result.json()['case']['id']
    return result.json(), body


def detail(env, role='owner'):
    prefix = ADMIN if role in ('examiner', 'approver', 'executor') else env['base']
    response = env[role].get(prefix + '/' + env['case_id'])
    response.raise_for_status()
    return response.json()['case']


def command(env, role, action, **values):
    current = detail(env, role)
    body = {'request_key': uuid4().hex, 'expected_revision': current['revision'], **values}
    prefix = ADMIN if role in ('examiner', 'approver', 'executor') else env['base']
    result = env[role].post(prefix + '/' + env['case_id'] + '/' + action, json=body)
    return result, body


def accept(env):
    result, _ = command(env, 'successor', 'accept', accept_ownership_responsibility=True, policy_version=rules.POLICY_VERSION)
    result.raise_for_status()


def evidence_values(**changes):
    return {'no_conflict_attested': True, 'operator_attested': True, 'references_not_verified_acknowledged': True,
            'identity_reference': 'PRIVATE_IDENTITY_REF', 'authority_reference': 'PRIVATE_AUTHORITY_REF',
            'account_recovery_status': 'attempted_unresolved', 'account_recovery_reference': 'PRIVATE_ACCOUNT_REF',
            'policy_reference': 'PRIVATE_POLICY_REF', 'objection_hours': 24, 'policy_authority_attested': True, **changes}


def record_evidence(env, **changes):
    return command(env, 'examiner', 'evidence', **evidence_values(**changes))


def approve(env):
    current = detail(env, 'approver')
    result, payload = command(env, 'approver', 'approve', evidence_id=current['evidence_id'],
        evidence_digest=current['evidence_digest'], no_conflict_attested=True, evidence_reviewed=True,
        policy_approved=True, references_not_verified_acknowledged=True)
    return result, payload


def owner_acknowledge(env):
    current = detail(env)
    body = {'request_key': uuid4().hex, 'owner_revision': current['owner_revision'],
            'approval_id': current['approval_id'], 'notice_received_not_transfer_consent': True}
    result = env['owner'].post(env['base'] + '/' + env['case_id'] + '/acknowledge', json=body)
    result.raise_for_status()
    return result, body


def open_window(env, *, manual_notice=False):
    current = detail(env, 'approver')
    values = {'approval_id': current['approval_id'], 'notice_source': 'operator_attested' if manual_notice else 'owner_acknowledged',
              'no_conflict_attested': True, 'notice_basis_approved': True, 'duration_policy_confirmed': True}
    if manual_notice:
        notice = current['protected_evidence']['notice']
        values.update(notice_id=notice['id'], notice_digest=notice['digest'])
    return command(env, 'approver', 'open-window', **values)


def ready_case(env, *, manual_notice=False):
    create_case(env)
    accept(env)
    record_evidence(env)[0].raise_for_status()
    approve(env)[0].raise_for_status()
    if manual_notice:
        current = detail(env, 'examiner')
        recorded, _ = command(env, 'examiner', 'notice', approval_id=current['approval_id'],
            notice_reference='PRIVATE_NOTICE_REF', notified_at=env['clock']['at'], no_conflict_attested=True,
            approved_terms_provided_attested=True, delivery_not_verified_acknowledged=True)
        recorded.raise_for_status()
    else:
        owner_acknowledge(env)
    result, _ = open_window(env, manual_notice=manual_notice)
    result.raise_for_status()
    return result.json()['case']


def application(env, preview=None, **changes):
    preview = preview or env['executor'].get(ADMIN + '/' + env['case_id'] + '/apply-preview').json()
    return {'request_key': uuid4().hex, 'expected_revision': preview['revision'], 'preview_token': preview['preview_token'],
            'no_conflict_attested': True, 'confirm_ownership_change': True, 'preserve_memberships_and_history': True, **changes}


def object_body(env, **changes):
    current = detail(env)
    return {'request_key': uuid4().hex, 'owner_revision': current['owner_revision'],
            'reason_code': 'request_not_authorized', 'object_to_recovery': True, **changes}


def test_complete_independent_local_journey_preserves_membership_creator_finances_and_private_chat(env):
    chat_path = room(env['owner'], env['tenant'], [env['requester_id']])
    env['requester'].post(chat_path + '/messages', json={'body': 'PRIVATE_ROOM_BODY', 'request_key': uuid4().hex}).raise_for_status()
    with env['app'].state.engine.connect() as tx:
        original_members = list(tx.execute(select(tenant_memberships).where(tenant_memberships.c.tenant_id == env['tenant_id'])))
        original_creator = tx.execute(select(tenants.c.owner_user_id).where(tenants.c.id == env['tenant_id'])).scalar_one()
        original_billing = persistence.tenant_billing.get(tx, env['tenant_id'])
        original_invoices = list(persistence.tenant_billing.invoices(tx, env['tenant_id']))
    current = ready_case(env, manual_notice=True)
    assert current['identity_status'] == 'not_independently_verified'
    assert current['owner_notice']['external_delivery_verified'] is False
    assert current['owner_notice']['owner_acknowledged'] is False
    preview_path = ADMIN + '/' + env['case_id'] + '/apply-preview'
    before = env['executor'].get(preview_path).json()
    assert before['can_apply'] is False and 'OWNER_RECOVERY_WINDOW_OPEN' in before['blocking_codes']
    env['clock']['at'] = current['objection_until']
    assert 'OWNER_RECOVERY_INDEPENDENT_EXECUTOR_REQUIRED' in env['approver'].get(preview_path).json()['blocking_codes']
    assert 'OWNER_RECOVERY_INDEPENDENT_EXECUTOR_REQUIRED' in env['examiner'].get(preview_path).json()['blocking_codes']
    preview = env['executor'].get(preview_path).json()
    assert preview['can_apply'] is True and preview['history_deletion'] is False and preview['financial_changes'] is False
    payload = application(env, preview)
    result = env['executor'].post(ADMIN + '/' + env['case_id'] + '/apply', json=payload)
    result.raise_for_status()
    assert result.json()['case']['state'] == 'applied'
    assert env['executor'].post(ADMIN + '/' + env['case_id'] + '/apply', json=payload).json()['receipt'] == result.json()['receipt']
    assert env['successor'].get(env['tenant']).json()['tenant']['role'] == 'owner'
    assert env['owner'].get(env['tenant']).json()['tenant']['role'] == 'member'
    for actor in ('successor', 'examiner', 'approver', 'executor'):
        assert env[actor].get(chat_path).status_code == 404
        assert env[actor].get(chat_path + '/files').status_code == 404
        assert env[actor].get(chat_path + '/search', params={'q': 'PRIVATE_ROOM_BODY'}).status_code == 404
    with env['app'].state.engine.connect() as tx:
        assert list(tx.execute(select(tenant_memberships).where(tenant_memberships.c.tenant_id == env['tenant_id']))) == original_members
        assert tx.execute(select(tenants.c.owner_user_id).where(tenants.c.id == env['tenant_id'])).scalar_one() == original_creator
        assert persistence.tenant_billing.get(tx, env['tenant_id']) == original_billing
        assert list(persistence.tenant_billing.invoices(tx, env['tenant_id'])) == original_invoices
        assert tx.execute(select(tenant_ownerships.c.revision).where(tenant_ownerships.c.tenant_id == env['tenant_id'])).scalar_one() == 2


def test_account_party_scope_and_operator_metadata_are_separate_from_tenant_content(env):
    create_case(env)
    accept(env)
    record_evidence(env)[0].raise_for_status()
    for role in ('owner', 'requester', 'successor'):
        response = env[role].get(env['base'] + '/' + env['case_id'])
        assert 'no-store' in response.headers['cache-control']
        assert 'protected_evidence' not in response.json()['case']
        for value in ('PRIVATE_IDENTITY_REF', 'PRIVATE_AUTHORITY_REF', 'PRIVATE_ACCOUNT_REF', 'PRIVATE_POLICY_REF', 'password_hash', 'actor_identity'):
            assert value not in response.text
    assert detail(env, 'approver')['protected_evidence']['evidence']['value']['identity_reference'] == 'PRIVATE_IDENTITY_REF'
    assert env['observer'].get(env['base']).json()['cases'] == []
    assert env['observer'].get(env['base'] + '/' + env['case_id']).status_code == 404
    assert env['requester'].get(ADMIN + '/' + env['case_id']).status_code == 403
    with env['app'].state.engine.connect() as tx:
        logged = json.dumps(list(tx.execute(select(audit.c.details).where(audit.c.action.like('tenant_owner_recovery_%'))).scalars()))
        assert 'PRIVATE_' not in logged and 'SYNTHETIC_CLAIM_REF' not in logged
        inbox = json.dumps(list(tx.execute(select(notifications.c.body)).scalars()))
        assert 'PRIVATE_' not in inbox


def test_request_requires_existing_active_member_and_explicit_successor_acceptance(env):
    payload = request_body(env, successor_id=env['executor_id'])
    assert env['requester'].post(env['base'], json=payload).status_code == 404
    assert env['owner'].post(env['base'], json=request_body(env)).status_code == 409
    create_case(env)
    record_evidence(env)[0].raise_for_status()
    assert approve(env)[0].json()['detail'] == 'OWNER_RECOVERY_SUCCESSOR_ACCEPTANCE_REQUIRED'
    result, _ = command(env, 'requester', 'accept', accept_ownership_responsibility=True, policy_version=rules.POLICY_VERSION)
    assert result.status_code == 403
    result, _ = command(env, 'successor', 'accept', accept_ownership_responsibility=False, policy_version=rules.POLICY_VERSION)
    assert result.status_code == 422
    accept(env)
    approve(env)[0].raise_for_status()


@pytest.mark.parametrize('hours', [None, 0, 23, 721, True, '24', 24.5])
def test_objection_duration_has_no_silent_policy_default(env, hours):
    create_case(env)
    response, _ = record_evidence(env, objection_hours=hours)
    assert response.status_code == 422
    assert detail(env)['policy_status'] == 'explicit_input_required'
    with env['app'].state.engine.connect() as tx:
        assert tx.execute(select(attestations.c.id)).first() is None


def test_references_are_operator_attestations_and_never_remote_fetch_or_claimed_verified_identity(env):
    create_case(env)
    response, _ = record_evidence(env, identity_reference='https://example.test/identity')
    assert response.status_code == 422
    response, _ = record_evidence(env, references_not_verified_acknowledged=False)
    assert response.status_code == 422
    response, _ = record_evidence(env)
    response.raise_for_status()
    assert response.json()['case']['evidence_status'] == 'operator_attested_unverified'
    current = detail(env, 'examiner')
    assert current['identity_status'] == 'not_independently_verified'
    assert current['protected_evidence']['evidence']['value']['verification'] == 'operator_attested_not_independently_verified'


def test_same_person_cannot_attest_approve_and_execute_and_tenant_members_cannot_review(env):
    create_case(env)
    accept(env)
    record_evidence(env)[0].raise_for_status()
    current = detail(env, 'examiner')
    rejected, _ = command(env, 'examiner', 'approve', evidence_id=current['evidence_id'], evidence_digest=current['evidence_digest'],
        no_conflict_attested=True, evidence_reviewed=True, policy_approved=True, references_not_verified_acknowledged=True)
    assert rejected.status_code == 403
    join(env['owner'], env['executor'], env['tenant'])
    assert env['executor'].get(ADMIN).json()['cases'] == []
    assert env['executor'].get(ADMIN + '/' + env['case_id']).status_code == 403
    env['owner'].delete(env['tenant'] + '/members/' + env['executor_id']).raise_for_status()
    assert env['executor'].get(ADMIN + '/' + env['case_id']).status_code == 403
    assert env['executor'].get(ADMIN).json()['cases'] == []


def test_inbox_read_is_not_owner_acknowledgement_or_notice_delivery_proof(env):
    create_case(env)
    accept(env)
    record_evidence(env)[0].raise_for_status()
    approve(env)[0].raise_for_status()
    inbox = env['owner'].get('/api/account/notifications').json()['items']
    for item in inbox:
        env['owner'].post('/api/account/notifications/' + item['id'] + '/read', json={}).raise_for_status()
    current = detail(env)
    assert current['owner_notice']['approved_terms_recorded'] is True
    assert current['owner_notice']['owner_acknowledged'] is False
    assert open_window(env)[0].json()['detail'] == 'OWNER_RECOVERY_NOTICE_BASIS_REQUIRED'
    owner_acknowledge(env)
    result, _ = open_window(env)
    result.raise_for_status()
    assert result.json()['case']['state'] == 'objection_window'
    assert env['owner'].get(env['tenant']).json()['tenant']['role'] == 'owner'


def test_owner_objection_blocks_approval_retry_application_and_new_request_keys(env):
    create_case(env)
    accept(env)
    record_evidence(env)[0].raise_for_status()
    approved, approval_payload = approve(env)
    approved.raise_for_status()
    objection = object_body(env)
    result = env['owner'].post(env['base'] + '/' + env['case_id'] + '/object', json=objection)
    result.raise_for_status()
    assert result.json()['case']['state'] == 'objected'
    assert env['owner'].post(env['base'] + '/' + env['case_id'] + '/object', json=objection).json()['receipt'] == result.json()['receipt']
    replay = env['approver'].post(ADMIN + '/' + env['case_id'] + '/approve', json=approval_payload)
    assert replay.is_success and replay.json()['case']['state'] == 'objected'
    assert env['requester'].post(env['base'], json=request_body(env)).json()['detail'] == 'OWNER_RECOVERY_OBJECTION_HOLD'
    preview = env['executor'].get(ADMIN + '/' + env['case_id'] + '/apply-preview').json()
    assert preview['can_apply'] is False and 'OWNER_RECOVERY_OBJECTION_HOLD' in preview['blocking_codes']
    assert env['owner'].get(env['tenant']).json()['tenant']['role'] == 'owner'


def test_objection_after_window_expiry_still_blocks_and_late_objection_never_reverts_ownership(env):
    current = ready_case(env)
    env['clock']['at'] = current['objection_until']
    payload = application(env)
    env['executor'].post(ADMIN + '/' + env['case_id'] + '/apply', json=payload).raise_for_status()
    objection = object_body(env, reason_code='ownership_disputed')
    disputed = env['owner'].post(env['base'] + '/' + env['case_id'] + '/object', json=objection)
    disputed.raise_for_status()
    assert disputed.json()['case']['state'] == 'applied_disputed'
    replay = env['executor'].post(ADMIN + '/' + env['case_id'] + '/apply', json=payload)
    assert replay.is_success and replay.json()['case']['state'] == 'applied_disputed'
    assert env['successor'].get(env['tenant']).json()['tenant']['role'] == 'owner'


def test_owner_objection_does_not_require_a_fresh_case_revision(env):
    current = ready_case(env)
    body = object_body(env)
    env['clock']['at'] = current['objection_until']
    response = env['owner'].post(env['base'] + '/' + env['case_id'] + '/object', json=body)
    response.raise_for_status()
    preview = env['executor'].get(ADMIN + '/' + env['case_id'] + '/apply-preview').json()
    assert not preview['can_apply'] and detail(env)['state'] == 'objected'


def test_membership_rejoin_and_owner_transfer_round_trip_invalidate_the_snapshot(env):
    create_case(env)
    env['owner'].delete(env['tenant'] + '/members/' + env['successor_id']).raise_for_status()
    join(env['owner'], env['successor'], env['tenant'])
    assert env['successor'].get(env['base'] + '/' + env['case_id']).status_code == 404
    current = detail(env, 'executor')
    assert current['state'] == 'invalidated' and 'OWNER_RECOVERY_MEMBERSHIP_CHANGED' in current['remaining']
    command(env, 'executor', 'invalidate')[0].raise_for_status()
    create_case(env)
    first = env['owner'].post(env['tenant'] + '/ownership-transfers', json={
        'target_user_id': env['requester_id'], 'request_key': uuid4().hex}).json()['transfer']
    env['requester'].post(env['tenant'] + '/ownership-transfers/' + first['id'] + '/accept').raise_for_status()
    second = env['requester'].post(env['tenant'] + '/ownership-transfers', json={
        'target_user_id': env['owner_id'], 'request_key': uuid4().hex}).json()['transfer']
    env['owner'].post(env['tenant'] + '/ownership-transfers/' + second['id'] + '/accept').raise_for_status()
    current = detail(env, 'executor')
    assert current['state'] == 'invalidated' and 'OWNER_RECOVERY_OWNER_CHANGED' in current['remaining']


def test_suspended_restored_operator_identity_never_revives_a_durable_review(env):
    ready_case(env)
    with env['app'].state.engine.begin() as tx:
        persistence.identity.set_active(tx, env['examiner_id'], False)
        persistence.identity.set_active(tx, env['examiner_id'], True)
    current = detail(env, 'executor')
    assert current['state'] == 'invalidated' and 'OWNER_RECOVERY_REVIEW_AUTHORITY_CHANGED' in current['remaining']
    assert env['executor'].get(ADMIN + '/' + env['case_id'] + '/apply-preview').json()['can_apply'] is False


def test_credential_recovery_does_not_transfer_ownership_and_invalidates_old_recovery_claim(env):
    create_case(env)
    with env['app'].state.engine.begin() as tx:
        user = persistence.identity.user(tx, env['owner_id'])
        assert persistence.identity.change_password(tx, env['owner_id'], user['password_hash'], hash_password('Synthetic-New-Owner-Password'))
    current = detail(env, 'executor')
    assert current['state'] == 'invalidated' and 'OWNER_RECOVERY_IDENTITY_CHANGED' in current['remaining']
    with env['app'].state.engine.connect() as tx:
        assert tx.execute(select(tenant_ownerships.c.user_id).where(tenant_ownerships.c.tenant_id == env['tenant_id'])).scalar_one() == env['owner_id']


def test_cancel_expire_invalidate_and_reject_preserve_receipts_and_free_only_the_case_slot(env):
    create_case(env)
    cancelled, payload = command(env, 'requester', 'cancel', reason_code='withdrawn')
    cancelled.raise_for_status()
    assert env['requester'].post(env['base'] + '/' + env['case_id'] + '/cancel', json=payload).json()['receipt'] == cancelled.json()['receipt']
    create_case(env)
    rejected, _ = command(env, 'approver', 'reject', no_conflict_attested=True, reason_code='evidence_insufficient')
    rejected.raise_for_status()
    create_case(env)
    expiry = detail(env)['expires_at']
    env['clock']['at'] = expiry
    current = detail(env)
    assert current['state'] == 'expired' and current['permissions']['expire'] is True
    command(env, 'requester', 'expire')[0].raise_for_status()
    with env['app'].state.engine.connect() as tx:
        states = list(tx.execute(select(cases.c.state).where(cases.c.tenant_id == env['tenant_id'])).scalars())
        assert set(states) == {'cancelled', 'rejected', 'expired'}
        assert len(tx.execute(select(actions)).all()) == 6
        assert tx.execute(select(tenant_ownerships.c.user_id).where(tenant_ownerships.c.tenant_id == env['tenant_id'])).scalar_one() == env['owner_id']


def test_case_api_rejects_csrf_foreign_tenant_and_replays_without_duplicate_notices(env):
    body = request_body(env)
    assert env['requester'].post(env['base'], json=body, headers={'X-CSRF': 'wrong'}).status_code == 403
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda _: env['requester'].post(env['base'], json=body), range(2)))
    assert all(reply.is_success for reply in replies), [reply.text for reply in replies]
    assert replies[0].json()['receipt'] == replies[1].json()['receipt']
    env['case_id'] = replies[0].json()['case']['id']
    foreign = space(env['owner']) + '/owner-recovery/' + env['case_id']
    assert env['owner'].get(foreign).status_code == 404
    assert env['requester'].post(env['base'], json={**body, 'claim_reference': 'CHANGED_REF'}).status_code == 409
    with env['app'].state.engine.connect() as tx:
        assert len(tx.execute(select(cases)).all()) == 1
        assert len(tx.execute(select(actions)).all()) == 1
        assert len(tx.execute(select(notifications).where(notifications.c.user_id == env['owner_id'])).all()) == 1


def test_apply_and_objection_serialize_to_a_block_or_preserved_late_dispute(env):
    current = ready_case(env)
    env['clock']['at'] = current['objection_until']
    payload, objection = application(env), object_body(env)
    with ThreadPoolExecutor(2) as pool:
        apply_future = pool.submit(env['executor'].post, ADMIN + '/' + env['case_id'] + '/apply', json=payload)
        object_future = pool.submit(env['owner'].post, env['base'] + '/' + env['case_id'] + '/object', json=objection)
        applied, objected = apply_future.result(), object_future.result()
    assert objected.is_success
    assert applied.status_code in (200, 409)
    final = detail(env)
    assert final['objected_at'] and final['state'] == ('applied_disputed' if applied.is_success else 'objected')
    with env['app'].state.engine.connect() as tx:
        count = len(tx.execute(select(actions).where(actions.c.action == 'apply')).all())
        assert count == int(applied.is_success)
