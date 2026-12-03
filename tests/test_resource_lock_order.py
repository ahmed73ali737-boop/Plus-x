"""Application ordering contract: tenant owner before user/request row locks."""
from types import SimpleNamespace
import pytest
from app.application.ports import persistence
from app.application import account_requests, account_service, self_certificate_participants, access
from app.domain import DomainError


@pytest.fixture(autouse=True)
def restore_ports():
    previous=dict(persistence._adapters)
    yield
    persistence._adapters.clear()
    persistence._adapters.update(previous)


@pytest.mark.parametrize('drift',[False,True])
def test_review_locks_scope_before_actor_and_rechecks_locked_request(monkeypatch,drift):
    calls=[]
    actor=dict(id='actor',role='organizer',scope_id='event',active=1)
    snapshot=dict(scope_type='site',scope_id='event',supervisor_id='actor')
    def request(tx,ident,for_update=False):
        calls.append('request-lock' if for_update else 'request-read')
        return {**snapshot,'scope_id':'foreign' if drift and for_update else 'event'}
    def identity(tx,ident,for_update=False):
        calls.append('user-lock')
        return actor
    def authorize(tx,user,row):
        calls.append('owner:'+row['scope_id'])
        return True
    persistence.install(identity=SimpleNamespace(user=identity),account_requests=SimpleNamespace(request=request))
    monkeypatch.setattr(account_requests,'authorized',authorize)
    monkeypatch.setattr(account_requests,'context',lambda *a: (_ for _ in ()).throw(RuntimeError('validated')))
    with pytest.raises(DomainError if drift else RuntimeError):
        account_requests.review(None,actor,'request','approved')
    assert calls[:4]==['request-read','owner:event','user-lock','request-lock']
    assert calls[4:]==([] if drift else ['owner:event'])


@pytest.mark.parametrize('drift',[False,True])
def test_organizer_reset_locks_scope_before_target_and_denies_scope_drift(monkeypatch,drift):
    calls=[]
    actor=dict(id='actor',role='organizer',scope_id='event',active=1)
    def identity(tx,ident,for_update=False):
        calls.append('user-lock' if for_update else 'user-read')
        return dict(id='target',role='agency',active=1,
                    scope_id='foreign' if drift and for_update else 'event')
    def scope(tx,user,ident):
        calls.append('owner:'+ident)
    persistence.install(identity=SimpleNamespace(user=identity))
    monkeypatch.setattr(account_service,'require_scope',scope)
    with pytest.raises(DomainError):
        account_service.admin_reset_password(None,actor,'target',False)
    assert calls[:3]==['user-read','owner:event','user-lock']
    assert calls[3:]==([] if drift else ['owner:event'])


def test_certificate_authority_locks_event_owner_before_legacy_identity(monkeypatch):
    calls=[]
    monkeypatch.setattr(access,'resource_active',lambda tx,kind,ident:calls.append('owner:'+ident))
    persistence.install(self_certificates=SimpleNamespace(
        lock_authority=lambda tx,owner,event:calls.append('user:'+owner)))
    self_certificate_participants.lock_authority(None,'actor','event')
    assert calls==['owner:event','user:actor']


def test_renew_setup_locks_scope_before_request(monkeypatch):
    calls=[]
    actor=dict(id='actor',role='organizer',scope_id='event',active=1)
    row=dict(scope_type='site',scope_id='event',supervisor_id='actor')
    def request(tx,ident,for_update=False):
        calls.append('request-lock' if for_update else 'request-read')
        return row
    def authorize(tx,user,record):
        calls.append('owner:'+record['scope_id'])
        return True
    persistence.install(account_requests=SimpleNamespace(request=request))
    monkeypatch.setattr(account_requests,'authorized',authorize)
    monkeypatch.setattr(account_requests,'context',lambda *a: (_ for _ in ()).throw(RuntimeError('validated')))
    with pytest.raises(RuntimeError):
        account_requests.renew_setup(None,actor,'request')
    assert calls==['request-read','owner:event','request-lock','owner:event']
