import json
import os
import hashlib
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.application.analytics_history_service import handoff
from app.infrastructure.analytics_relay import AnalyticsRelay, _routes

ENV = 'PX_ANALYTICS_LOCAL_ROUTES'
EVENT = dict(event_id='event-1', kind='rule_trigger_v1', owner_id='owner-1', site_id='site-1')


def test_no_default_route_and_invalid_config(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    assert AnalyticsRelay.configured() is None
    for value in ['{}', '[{}]', '[{"owner_id":"o","site_id":"s","directory":"relative"}]']:
        monkeypatch.setenv(ENV,value)
        with pytest.raises(RuntimeError,match='INVALID_ANALYTICS_LOCAL_ROUTES'):
            AnalyticsRelay.configured()


def test_local_ack_must_match_single_scoped_event(monkeypatch,tmp_path):
    inbox = tmp_path/'private'
    route = dict(site_id=EVENT['site_id'],owner_id=EVENT['owner_id'],directory=str(inbox))
    monkeypatch.setenv(ENV,json.dumps([route,route]))
    with pytest.raises(RuntimeError):
        AnalyticsRelay.configured()
    monkeypatch.setenv(ENV,json.dumps([route]))
    if os.name != 'posix':
        with pytest.raises(RuntimeError, match='INVALID_ANALYTICS_LOCAL_ROUTES'):
            AnalyticsRelay.configured()
        assert not inbox.exists()
        monkeypatch.delenv(ENV)
        assert handoff(EVENT, AnalyticsRelay.configured()) == {'status':'unconfigured'}
        return
    relay = AnalyticsRelay.configured()
    assert handoff(EVENT,relay)['status']=='retry_required'
    inbox.mkdir(mode=0o700)
    for change in (dict(owner_id='other'),dict(site_id='other')):
        assert handoff(dict(EVENT,**change),relay)['status']=='retry_required'
    assert not list(inbox.iterdir())
    with ThreadPoolExecutor(4) as pool:
        results=list(pool.map(lambda _: handoff(EVENT,relay)['status'],range(4)))
    assert set(results)=={'retry_required'}
    request,=inbox.iterdir()
    assert json.loads(request.read_bytes())==dict(kind='rule_trigger_v1',key='metrics:event-1')
    assert request.stem==hashlib.sha256(request.read_bytes()).hexdigest()
    receipt=request.with_suffix('.ack')
    receipt.write_bytes(b'ACCEPTED wrong\n')
    receipt.chmod(0o600)
    assert handoff(EVENT,relay)['status']=='retry_required'
    receipt.write_bytes(b'ACCEPTED '+request.stem.encode()+b'\n')
    assert handoff(EVENT,AnalyticsRelay.configured())['status']=='accepted'
    request.write_bytes(b'changed')
    assert handoff(EVENT,relay)['status']=='retry_required'
    assert request.read_bytes()==b'changed'
    request.unlink()
    assert handoff(EVENT,relay)['status']=='retry_required'
    assert not request.exists()


def test_routes_are_unambiguous_on_every_platform(tmp_path):
    a = dict(owner_id='o1', site_id='s', directory=str(tmp_path/'one'))
    b = dict(owner_id='o2', site_id='s', directory=str(tmp_path/'two'))
    assert _routes(json.dumps([a,b])) == {('s','o1'): tmp_path/'one', ('s','o2'): tmp_path/'two'}
    for directory in [a['directory'], str(tmp_path/'one'/'nested'), str(tmp_path)]:
        for rows in [[a,dict(b,directory=directory)], [dict(b,directory=directory),a]]:
            with pytest.raises(ValueError):
                _routes(json.dumps(rows))
    for raw in [json.dumps([a]).replace('"owner_id":', '"owner_id":"wrong","owner_id":'),
                json.dumps([dict(a,owner_id=' ')]), json.dumps([dict(a,directory='relative')])]:
        with pytest.raises(ValueError):
            _routes(raw)
    assert not list(tmp_path.iterdir())


def test_manual_inbox_pagination_acceptance_and_conflicts(tmp_path,monkeypatch):
    from tools.analytics_inbox import inbox
    route=dict(site_id='site-1',owner_id='owner-1',directory=str(tmp_path))
    monkeypatch.setenv(ENV,json.dumps([route]))
    if os.name != 'posix':
        # A private POSIX inbox cannot be opened or acknowledged on Windows.
        for options in ({}, {'after':'0'*64}, {'accept':'1'*64}):
            with pytest.raises(RuntimeError, match='INVALID_ANALYTICS_LOCAL_ROUTES'):
                inbox('site-1','owner-1',**options)
        assert not list(tmp_path.iterdir())
        return
    relay=AnalyticsRelay.configured()
    args=('site-1','owner-1')
    with pytest.raises(ValueError):
        inbox('site-1','other')
    for n in range(3):
        assert handoff(dict(EVENT,event_id=str(n)),relay)['status']=='retry_required'
    first=inbox(*args,limit=2)
    second=inbox(*args,after=first['next_after'],limit=2)
    rows=first['items']+second['items']
    assert len(set(r['digest'] for r in rows))==3 and all(r['state']=='pending' for r in rows)
    assert not list(tmp_path.glob('*.ack')) and not second['next_after']
    digest=rows[0]['digest']
    request=tmp_path/(digest+'.request')
    ident=json.loads(request.read_bytes())['key'].split(':')[1]
    with ThreadPoolExecutor(2) as pool:
        assert all(item['state']=='accepted' for item in pool.map(lambda _:inbox(*args,accept=digest),range(2)))
    assert handoff(dict(EVENT,event_id=ident),relay)['status']=='accepted'
    assert inbox(*args,accept=digest)['already_present']
    assert len(list(tmp_path.glob('*.ack')))==1
    request.write_bytes(b'changed')
    with pytest.raises(ValueError):
        inbox(*args,accept=digest)
    assert inbox(*args)['items'][0]['state']=='review_required'
    other=rows[1]['digest']
    invalid=tmp_path/(other+'.ack')
    invalid.write_bytes(b'conflict')
    with pytest.raises(ValueError):
        inbox(*args,accept=other)
    assert invalid.read_bytes()==b'conflict'

def test_inbox_cli_rejects_unsupported_platform_before_reading_routes(tmp_path, monkeypatch, capsys):
    import sys
    from types import SimpleNamespace
    from tools import analytics_inbox
    monkeypatch.setattr(analytics_inbox,'os',SimpleNamespace(name='nt'))
    monkeypatch.setattr(sys,'argv',['analytics_inbox','--site','site-1','--owner','owner-1',
                                    '--accept','1'*64])
    monkeypatch.setattr(analytics_inbox,'inbox',lambda **kwargs:pytest.fail('unexpected request'))
    with pytest.raises(SystemExit) as result:
        analytics_inbox.main()
    output=capsys.readouterr()
    assert result.value.code==2 and not output.out
    assert 'requires a POSIX host' in output.err and 'owner-1' not in output.err
