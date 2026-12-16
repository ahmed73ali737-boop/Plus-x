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
