from concurrent.futures import ThreadPoolExecutor
import json
import os
import pytest
from sqlalchemy import select,update

from app.infrastructure.analytics_relay import AnalyticsRelay
from app.infrastructure.persistence.analytics_history_tables import handoffs,events
from app.infrastructure.persistence.tables import audit
from tools.analytics_inbox import inbox
from tools.analytics_receipts import scan
from test_tenant_billing import system


def receipt_fixture(system,tmp_path,monkeypatch):
    app,admin,_,_=system
    api='/api/admin/sites/platform/metrics'
    options=admin.get(api).json()['local_alert_options']
    metric=next(o for o in options if o['section']=='counts' and o['metric']=='visit')
    api+='/history'
    rule=admin.post(api+'/rules',json=dict(title='Receipt',metric_id=metric['id'],threshold=0,
        operator='gte',cooldown_minutes=15,request_key='receipt1')).json()['rule']
    admin.post(api+'/rules/'+rule['id']+'/evaluate').raise_for_status()
    ident=admin.get(api).json()['events'][0]['id']
    with app.state.engine.connect() as tx:
        uid=tx.execute(select(events.c.owner_id).where(events.c.id==ident)).scalar_one()
    folder=tmp_path/'inbox'
    folder.mkdir(mode=0o700)
    monkeypatch.setenv('PX_ANALYTICS_LOCAL_ROUTES',json.dumps([dict(site_id='platform',owner_id=uid,directory=str(folder))]))
    relay=AnalyticsRelay.configured()
    app.state.analytics_delivery_adapter=relay
    result=admin.post(api+'/events/'+ident+'/handoff',json=dict(consent=True,purpose='rule_trigger_v1'))
    assert result.json()['status']=='retry_required'
    return admin,api,uid,ident,folder,relay


def test_match_receipt_without_republishing_and_concurrent_retry(system,tmp_path,monkeypatch):
    if os.name!='posix':
        with pytest.raises(RuntimeError,match='INVALID_ANALYTICS_LOCAL_ROUTES'):
            receipt_fixture(system,tmp_path,monkeypatch)
        assert not list((tmp_path/'inbox').iterdir())
        return
    admin,api,uid,ident,folder,relay=receipt_fixture(system,tmp_path,monkeypatch)
    engine=system[0].state.engine
    path=api+'/receipts/reconcile'
    assert admin.get(api).json()['receipt_sync']
    assert admin.post(path,headers={'X-CSRF':'wrong'}).status_code==403
    assert admin.post(path).json()['matched']==0
    request,=folder.iterdir()
    inbox('platform',uid,accept=request.stem)
    before={p.name:p.read_bytes() for p in folder.iterdir()}
    monkeypatch.setattr(relay,'deliver',lambda *a,**kw:pytest.fail('unexpected delivery'))
    preview=scan(engine,relay,0,25,False)
    assert preview['matched']==1 and preview['accepted']==preview['sent']==0
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:admin.post(path),range(2)))
    assert all(r.is_success for r in results),[r.text for r in results]
    assert sum(r.json()['accepted'] for r in results)==1
    engine.dispose()
    value=admin.get(api).json()['events'][0]['handoff']
    assert value['status']=='accepted' and value['attempt']==1
    assert scan(engine,relay,0,25,True)['eligible']==0
    assert {p.name:p.read_bytes() for p in folder.iterdir()}==before
    with engine.connect() as tx:
        assert len(tx.execute(select(audit.c.id).where(audit.c.action=='metrics_local_receipt_matched')).all())==1


def test_orphan_ack_and_newer_attempt_never_marked(system,tmp_path,monkeypatch):
    if os.name!='posix':
        monkeypatch.setenv('PX_ANALYTICS_LOCAL_ROUTES',json.dumps([dict(
            site_id='site',owner_id='owner',directory=str(tmp_path/'missing'))]))
        with pytest.raises(RuntimeError,match='INVALID_ANALYTICS_LOCAL_ROUTES'):
            inbox('site','owner',accept='0'*64)
        assert not (tmp_path/'missing').exists()
        return
    admin,api,uid,ident,folder,relay=receipt_fixture(system,tmp_path,monkeypatch)
    engine=system[0].state.engine
    request,=folder.iterdir()
    inbox('platform',uid,accept=request.stem)
    data=request.read_bytes()
    request.unlink()
    assert scan(engine,relay,0,25,True)['matched']==0
    assert not request.exists()
    request.write_bytes(data)
    request.chmod(0o600)
    def race(*args):
        with engine.begin() as tx:
            tx.execute(update(handoffs).where(handoffs.c.event_id==ident).values(attempt=2))
        return True
    monkeypatch.setattr(relay,'confirmed',race)
    result=scan(engine,relay,0,25,True)
    assert result['superseded']==1 and result['accepted']==0
    assert admin.get(api).json()['events'][0]['handoff']['status']=='retry_required'


def test_receipt_timer_requires_explicit_approval_and_complete_coverage():
    from subprocess import CompletedProcess
    from tools.local_schedule import launch
    commands=[]
    def runner(command,**kwargs):
        commands.append(command)
        return CompletedProcess(command,0)
    env=dict(DATABASE_URL='synthetic',PX_APPROVED_SCHEDULE='receipts')
    assert launch(env,'receipts',runner)==2 and not commands
    env.update(PX_ANALYTICS_LOCAL_ROUTES='[]')
    assert launch(env,'analytics',runner)==2
    assert launch(env,'receipts',runner)==0
    assert '--require-complete' in commands[0] and '--execute' in commands[0]
