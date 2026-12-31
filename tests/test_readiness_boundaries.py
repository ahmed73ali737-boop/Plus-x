"""Targeted administration and privacy transitions with all external effects disabled."""
from uuid import uuid4
from app.application.ports import persistence
from app.domain import now
from tests.test_guest_pass_isolation import environment, isolated_app, register
from tests.test_tenant_billing import system, sandbox_case
from tests.test_tenant_ownership import app, setup_space, login, PREFIX


def test_corrupt_saved_gateway_never_silently_uses_environment(app, monkeypatch):
    url = '/api/admin/integrations/messaging'
    client, uid = login(app, 0)
    member, _ = login(app, 1)
    provider = persistence.phone_verifier
    secret = 'synthetic-local-test-value'
    monkeypatch.setattr(provider, 'environment_config', lambda: ('https://unreachable.invalid', secret))
    monkeypatch.setattr(provider, 'key_from_ref', lambda key: secret if key == 'env:LOCAL_ONLY' else None)
    monkeypatch.setattr(provider, 'probe', lambda *_: (_ for _ in ()).throw(AssertionError('probe attempted')))
    assert client.get(url).json()['source'] == 'environment'
    with app.state.engine.begin() as tx:
        persistence.integration_settings.put(tx, 'messaging', '{broken', now(), uid)
    initial = client.get(url).json()
    assert initial['setting']['invalid'] and not initial['active']
    assert client.post(url+'/test').json()['configured'] is False
    proposed = dict(provider='channel_gateway', url='https://synthetic.invalid', key_ref='env:LOCAL_ONLY')
    assert member.post(url+'/preview', json=proposed).status_code == 403
    assert client.post(url+'/preview', json=proposed, headers={'X-CSRF': 'wrong'}).status_code == 403
    for bad in ['https://[', 'https://example.invalid:99999', 'https://example.invalid:0', 'https://t est.invalid']:
        assert client.post(url+'/preview', json=dict(proposed, url=bad)).status_code == 422
    result = client.post(url+'/preview', json=proposed)
    assert result.json()['would_activate'] and result.headers['cache-control'] == 'no-store'
    assert secret not in result.text and proposed['key_ref'] not in result.text
    assert client.get(url).json() == initial
    assert not client.put(url, json={'provider': 'none'}).json()['active']


def test_retention_owner_fresh_authority_and_policy_change(app):
    owner, _, member, mid, _, _, path, _ = setup_space(app)
    view = path+'/closure/retention-preview'
    before = owner.get(view).raise_for_status().json()
    assert owner.post(path+'/closure', json={'retention_days': 7, 'revision': 0}).is_success
    assert owner.put(path+'/closure/hold', json={'enabled': True, 'revision': 1}).is_success
    held = owner.get(view).raise_for_status().json()
    assert held['preview_hash'] != before['preview_hash'] and 'LEGAL_HOLD_ACTIVE' in held['blockers']
    assert not held['closure']['destruction_authorized']
    assert member.get(view).status_code == 403
    other_path = PREFIX+'/'+member.post(PREFIX, json={'name':'Second','request_key':uuid4().hex}).json()['id']
    assert member.get(other_path+'/closure/retention-preview').json()['preview_hash'] != held['preview_hash']
    assert owner.get(other_path+'/closure/retention-preview').status_code in (403, 404)
    assert owner.get(view).json()['preview_hash'] == held['preview_hash']


def test_consent_revocation_after_peer_leaves_public_directory(environment):
    app, admin, client, peer_id = environment
    cards = [register(client, slug) for slug in ('demo', 'isolation-b')]
    first, second = [dict(number=c['guest_number'], proof=c['pass_token']) for c in cards]
    pair_url = '/api/public/events/demo/guests/link-choice'
    command = dict(first=first, second=second, purpose='self_history_v1', other_event='isolation-b',
                   action='grant', revision=0, consent=True)
    assert client.post(pair_url, json=command).json()['linked']
    with app.state.engine.begin() as tx:
        persistence.admission.lock_policy(tx, peer_id)
        persistence.admission.save_policy(tx, peer_id, {'visibility':'private'}, 2)
    response = client.post('/api/public/events/demo/guests/withdraw-links',
                           json=dict(first, request_key=uuid4().hex, confirm_withdraw_all=True))
    assert response.json() == dict(request_processed=True, grants_access=False, profile_shared=False)
    with app.state.engine.begin() as tx:
        persistence.admission.save_policy(tx, peer_id, {'visibility':'public'}, 3)
    status = client.post(pair_url, json=dict(command, action='status')).json()
    assert not status['linked'] and status['revision'] == 2


def test_closed_space_does_not_start_new_payment_trial_or_mutate_invoice(system):
    _, _, owner, _ = system
    base, trial, command = sandbox_case(system)
    result = owner.post(trial, json=command).raise_for_status().json()['item']
    assert result['simulation_only'] and result['financial_effect'] == 'none'
    state = owner.get(trial).json()
    assert owner.post(base.removesuffix('/billing')+'/closure',
                      json={'revision':0, 'retention_days':30}).is_success
    new = owner.post(trial, json=dict(command, request_key=uuid4().hex, scenario='paid', refund_minor=0))
    assert new.status_code in (403, 409), new.text
    assert owner.get(trial).json() == state
