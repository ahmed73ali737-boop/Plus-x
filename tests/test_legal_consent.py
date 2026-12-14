"""Prepared acceptance cases. Execution deferred until continuation implementation ends."""
from uuid import uuid4

import pytest
from sqlalchemy import select, func

from app.application.ports import persistence
from app.domain.errors import DomainError, fail
from app.domain.legal_consent import policy_projection, validate_acceptances
from app.domain.legal_consent import normalize_policy
from app.infrastructure.persistence.legal_consent_tables import receipts
from app.infrastructure.persistence.tables import submissions
from tests.test_tenants import app, login


def configured(app):
    client, _ = login(app, 0)
    sites = client.get('/api/admin/sites').json()['sites']
    site = next(row for row in sites if row['kind'] == 'agency')
    path = '/api/admin/sites/' + site['id']
    value = client.get(path).json()
    config = value['draft']
    config.update(privacy='سياسة اصطناعية للاختبار', terms_ar='شروط اصطناعية',
                  legal_policy={'mode': 'required', 'actions': ['follow', 'feedback'], 'channels': ['web', 'qr', 'kiosk']})
    saved = client.put(path, json={'draft_rev': value['draft_rev'], 'config': config})
    saved.raise_for_status()
    client.post(path + '/publish', json={'draft_rev': saved.json()['draft_rev']}).raise_for_status()
    version = client.get(path).json()['published_version']
    body = {'id': str(uuid4()), 'site_id': site['id'], 'version': version, 'kind': 'follow',
            'visitor_id': str(uuid4()), 'session_id': str(uuid4()), 'source': 'web', 'target': '',
            'payload': {'name': 'Synthetic', 'message': 'Acceptance', 'consent': True, 'marketing': False}}
    return client, path, body


def consent(client, body):
    result = client.post('/api/public/legal-context', json=body)
    result.raise_for_status()
    return [{key: policy[key] for key in ('site_id', 'version', 'hash')} | {'accepted': True, 'language': 'ar'}
            for policy in result.json()['policies'] if policy['mode'] == 'required']


def send(client, body):
    return client.post('/api/collect', json={'items': [body]}).json()['receipts'][0]


def test_required_policy_cannot_be_bypassed_with_old_content_version(app):
    client, _, body = configured(app)
    original = {**body, 'version': 1}
    assert send(client, original)['error'] == 'LEGAL_CONSENT_REQUIRED'
    original['legal_consent'] = consent(client, original)
    assert send(client, original)['status'] == 'accepted'
    with app.state.engine.connect() as tx:
        row = tx.execute(select(receipts).where(receipts.c.submission_id == body['id'])).mappings().one()
        assert row['content_version'] == 1
        assert row['policy_version'] == body['version']
        assert row['policy_snapshot']['subject_assurance'] == 'browser_identifier_unverified'


def test_policy_change_retains_content_and_requires_explicit_new_acceptance(app):
    client, path, body = configured(app)
    body['legal_consent'] = consent(client, body)
    value = client.get(path).json()
    value['draft']['privacy'] = 'نص جديد مختلف'
    saved = client.put(path, json={'draft_rev': value['draft_rev'], 'config': value['draft']}).json()
    client.post(path + '/publish', json={'draft_rev': saved['draft_rev']}).raise_for_status()
    assert send(client, body)['error'] == 'LEGAL_POLICY_CHANGED'
    body['legal_consent'] = consent(client, body)
    assert send(client, body)['status'] == 'accepted'
    assert send(client, body)['status'] == 'duplicate'
    with app.state.engine.connect() as tx:
        assert tx.execute(select(func.count()).select_from(receipts).where(receipts.c.submission_id == body['id'])).scalar_one() == 1


def test_evidence_failure_rolls_back_the_submission(app, monkeypatch):
    client, _, body = configured(app)
    body['legal_consent'] = consent(client, body)
    def broken(*args):
        fail('CONTROLLED_CONSENT_WRITE_FAILURE')
    monkeypatch.setattr(persistence.legal_consent, 'add', broken)
    assert send(client, body)['error'] == 'CONTROLLED_CONSENT_WRITE_FAILURE'
    with app.state.engine.connect() as tx:
        assert tx.execute(select(submissions.c.id).where(submissions.c.id == body['id'])).first() is None


def test_evidence_requires_site_management_and_omits_subject_identifiers(app):
    client, path, body = configured(app)
    body['legal_consent'] = consent(client, body)
    assert send(client, body)['status'] == 'accepted'
    result = client.get(path + '/legal-consent')
    assert body['visitor_id'] not in result.text and body['session_id'] not in result.text
    ident = result.json()['receipts'][0]['id']
    detail = client.get(path + '/legal-consent/' + ident)
    assert detail.json()['policy_snapshot']['texts']['privacy'] == 'سياسة اصطناعية للاختبار'
    assert body['visitor_id'] not in detail.text and body['session_id'] not in detail.text
    stranger, _ = login(app, 3)
    assert stranger.get(path + '/legal-consent/' + ident).status_code in (403, 404)


@pytest.mark.parametrize('mutation', [{'accepted': False}, {'version': True}, {'hash': 'forged'}, {'site_id': 'another-site'}])
def test_claim_is_exact_scoped_and_explicit(mutation):
    policy = policy_projection('site-a', 3, {'privacy': 'Text', 'legal_policy': {'mode': 'required'}})
    claim = {'site_id': 'site-a', 'version': 3, 'hash': policy['hash'], 'accepted': True, 'language': 'ar'}
    with pytest.raises(DomainError):
        validate_acceptances([policy], [{**claim, **mutation}], 'follow', 'web')


def test_client_channel_claim_cannot_exempt_mandatory_acceptance():
    with pytest.raises(DomainError, match='LEGAL_POLICY_CHANNEL_ASSURANCE_REQUIRED'):
        normalize_policy({'mode': 'required', 'actions': ['follow'], 'channels': ['web']})
    policy = policy_projection('site-a', 3, {'privacy': 'Text', 'legal_policy': {'mode': 'required'}})
    for channel in ('web', 'qr', 'kiosk'):
        with pytest.raises(DomainError, match='LEGAL_CONSENT_REQUIRED'):
            validate_acceptances([policy], [], 'follow', channel)
