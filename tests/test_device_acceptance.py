import pytest
from sqlalchemy import insert
from app.db import make_engine, metadata, sites, users
from app.domain import default_config, DomainError
from app.application import access, device_service
from app.application import device_acceptance as ops
from app.infrastructure.persistence import device_acceptance_tables

@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setattr(access, 'now', lambda: '2026-12-03T12:00:00+00:00')
    engine = make_engine('sqlite:///:memory:')
    metadata.create_all(engine)
    with engine.begin() as tx:
        user = {'id':'owner','role':'platform','scope_id':None,'active':1}
        tx.execute(insert(users).values(id='owner',email='owner@test.local',name='Owner',role='platform',password_hash='unused',active=1))
        for sid in ('a','b'):
            tx.execute(insert(sites).values(id=sid,slug=sid,kind='event',event_id=sid,draft=default_config(sid,'event'),draft_rev=1,published_version=0))
        did = device_service.create_device(tx,'a','Scanner','operator','old-secret')
        yield tx,user,did
    engine.dispose()

def body(report, **changes):
    return {'expected_revision':report['revision'],'expected_fingerprint':report['fingerprint'],'request_key':'request-12345678',**changes}

def test_evidence_is_explicit_and_stales_after_policy_change(setup):
    tx,user,did=setup
    report=ops.report(tx,user,'a',did)
    assert not report['automatic']['ready'] and report['acceptance']['status']=='not_recorded'
    evidence={key:{'result':'pass','notes':'Operator observed on physical device'} for key in ops.CHECKS}
    saved=ops.record(tx,user,'a',did,body(report,checks=evidence))
    assert saved['acceptance']['status']=='recorded' and not saved['automatic']['ready']
    assert saved['acceptance']['source']=='operator_reported'
    device_service.update_device(tx,did,status='disabled')
    device_service.update_device(tx,did,status='active')
    assert ops.report(tx,user,'a',did)['acceptance']['status']=='stale'

def test_rotation_replay_never_reveals_secret_twice_and_invalidates_old(setup):
    tx,user,did=setup
    from app.application.ports import persistence
    persistence.devices.update(tx,did,{'last_seen_at':access.now(),'last_sync_at':access.now()})
    before=ops.report(tx,user,'a',did)
    assert before['automatic']['ready']
    request=body(before)
    rotated=ops.rotate(tx,user,'a',did,request)
    assert not ops.report(tx,user,'a',did)['automatic']['ready']
    assert device_service.authenticate_device(tx,rotated['device_token'])['id']==did
    with pytest.raises(DomainError): device_service.authenticate_device(tx,'old-secret')
    replay=ops.rotate(tx,user,'a',did,request)
    assert replay['replayed'] and 'device_token' not in replay
    with pytest.raises(DomainError,match='DEVICE_REVISION_CONFLICT'):
        ops.rotate(tx,user,'a',did,{**request,'request_key':'another-request-key'})
    with pytest.raises(DomainError,match='DEVICE_REQUEST_KEY_CONFLICT'):
        ops.rotate(tx,user,'a',did,{**request,'expected_revision':99})

def test_scope_and_evidence_validation(setup,monkeypatch):
    tx,user,did=setup
    with pytest.raises(DomainError,match='DEVICE_NOT_FOUND'): ops.report(tx,user,'b',did)
    report=ops.report(tx,user,'a',did)
    with pytest.raises(DomainError): ops.record(tx,user,'a',did,body(report,checks={}))
    monkeypatch.setattr(access,'resource_allowed',lambda *a:False)
    with pytest.raises(DomainError): ops.report(tx,user,'a',did)

def test_fresh_telemetry_never_creates_physical_evidence(setup,monkeypatch):
    tx,user,did=setup
    monkeypatch.setattr(device_service,'now',access.now)
    device_service.heartbeat(tx,'old-secret',{'synced':True,'metadata':{'camera':'pass','printer':'pass','offline_recovery':'pass'}})
    report=ops.report(tx,user,'a',did)
    assert report['automatic']['ready'] and report['acceptance']['status']=='not_recorded'
    monkeypatch.setattr(access,'now',lambda:'2026-12-03T12:06:00+00:00')
    assert not ops.report(tx,user,'a',did)['automatic']['heartbeat_fresh']

def test_token_rotation_during_auth_lock_cannot_use_old_token(setup,monkeypatch):
    from app.application.ports import persistence
    from app.core.security import digest
    tx,user,did=setup
    original=persistence.devices.get
    def racing_get(tx,device_id,*,for_update=False):
        if for_update:persistence.devices.update(tx,device_id,{'token_hash':digest('replacement')})
        return original(tx,device_id,for_update=for_update)
    monkeypatch.setattr(persistence.devices,'get',racing_get)
    with pytest.raises(DomainError,match='DEVICE_TOKEN_INVALID'):
        device_service.heartbeat(tx,'old-secret',{})

def test_fingerprint_conflict_rotation_and_reset_stale_evidence(setup):
    tx,user,did=setup
    report=ops.report(tx,user,'a',did)
    with pytest.raises(DomainError,match='DEVICE_REVISION_CONFLICT'):
        ops.rotate(tx,user,'a',did,{**body(report),'expected_fingerprint':'wrong'})
    recorded=ops.record(tx,user,'a',did,body(report,checks={k:{'result':'not_tested','notes':''} for k in ops.CHECKS}))
    ops.rotate(tx,user,'a',did,{**body(recorded),'request_key':'rotate-new-secret'})
    report=ops.report(tx,user,'a',did)
    assert report['acceptance']['status']=='stale'
    reset=ops.record(tx,user,'a',did,{**body(report),'request_key':'reset-evidence-key','reset':True})
    assert reset['acceptance']['status']=='not_recorded'

@pytest.mark.parametrize('for_update',[False,True])
@pytest.mark.parametrize('change',['rotation','disabled','shift'])
def test_auth_reloads_after_tenant_authorization_wait(setup,monkeypatch,for_update,change):
    from app.application.ports import persistence
    from app.core.security import digest
    tx,user,did=setup
    original=device_service._site_binding
    def authorize_after_change(tx,site_id):
        binding=original(tx,site_id)
        # Simulate a concurrent update becoming visible while tenant authority
        # was awaited, after the first by-token lookup returned an older row.
        values={'rotation':{'token_hash':digest('replacement')},
                'disabled':{'status':'disabled'},
                'shift':{'metadata_json':{'valid_until':'2026-12-03T11:00:00+00:00'}}}[change]
        persistence.devices.update(tx,did,values)
        return binding
    monkeypatch.setattr(device_service,'_site_binding',authorize_after_change)
    with pytest.raises(DomainError,match='DEVICE_SHIFT_INACTIVE' if change=='shift' else 'DEVICE_TOKEN_INVALID'):
        device_service.authenticate_device(tx,'old-secret',for_update=for_update)
