"""One owner's bounded alert history, SQLite or a disposable PostgreSQL schema."""
import csv
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

from app.application import analytics_history_service as history
from app.application import analytics_schedule_service as schedules
from app.application import analytics_schedule_worker as worker
from test_tenant_billing import system


def test_scheduled_inbox_retention_concurrent_ack_and_reopen_after_reconnect(system, monkeypatch):
    app, admin, _, _ = system
    clock = datetime(2026, 12, 15, 10, tzinfo=timezone.utc)
    for module in (worker, schedules, history):
        monkeypatch.setattr(module, 'now', lambda: clock.isoformat())
    api = '/api/admin/sites/platform/metrics'
    options = admin.get(api).json()['local_alert_options']
    counter = next(o for o in options if o['section'] == 'counts' and o['metric'] == 'visit')
    api += '/history'
    for index in range(20):
        created = admin.post(api + '/rules', json=dict(title='Rule '+str(index), metric_id=counter['id'],
            threshold=0, operator='gte', cooldown_minutes=15, request_key='new-'+str(index)))
        assert created.is_success, created.text
        rule = created.json()['rule']
        enabled = admin.put(api+'/rules/'+rule['id']+'/schedule', json=dict(mode='enable', revision=0,
            rule_revision=rule['revision'], interval_minutes=15, consent=True, consent_version=1,
            request_key='enable-'+str(index)))
        assert enabled.is_success, enabled.text
    engine = app.state.engine
    for turn in range(6):
        clock += timedelta(minutes=15)
        batch = worker.run_batch(engine, dry_run=False)
        assert batch['triggered'] == batch['evaluated'] == 20, batch
        if turn == 0:
            oldest = admin.get(api).json()['events'][0]['id']
    events = admin.get(api).json()['events']
    assert len(events) == len({row['id'] for row in events}) == 100
    command = {'revision': 0, 'state': 'acknowledged'}
    assert admin.put(api+'/events/'+oldest+'/review', json=command).status_code == 404
    path = api+'/events/'+events[0]['id']+'/review'
    barrier = Barrier(2, timeout=20)
    def submit(_):
        barrier.wait()
        result = admin.put(path, json=command)
        assert result.is_success, result.text
        return result.json()['changed']
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, range(2))) == [False, True]
    engine.dispose()
    assert admin.get(api).json()['events'][0]['review']['state'] == 'acknowledged'
    assert admin.put(path, json={'revision': 0, 'state': 'open'}).status_code == 409
    assert admin.put(path, json={'revision': 1, 'state': 'open'}).json()['review']['revision'] == 2

    # Retried handoff uses the original event key. Never send a second time
    # after durable acceptance, even when the application reconnects.
    def exported(params):
        response = admin.get(api+'/events.csv', params=params)
        assert response.is_success and 'no-store' in response.headers['cache-control']
        assert response.headers['content-type'].startswith('text/csv')
        assert 'Rule ' not in response.text and 'never opened' not in response.text
        return list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))))
    assert len(exported({'delivery':'none'})) == 100
    goal=dict(target_seconds=60, minimum_bps=9999)
    baseline, = exported(goal)
    assert baseline['result']=='insufficient_data' and baseline['none']=='100'
    assert baseline['observed_bps']=='' and 'event_id' not in baseline
    for params in ['minimum_bps=1', 'minimum_bps=0&target_seconds=1',
                   'target_seconds=1&minimum_bps=10001','target_seconds=1&minimum_bps=1.2',
                   'minimum_bps=10&target_seconds=2&minimum_bps=12',
                   'minimum_bps=1&target_seconds=1&delivery=accepted',
                   'minimum_bps=1&target_seconds=1&timing=within',
                   'review=open&review=open', 'owner=unsafe', 'attempts=0', 'delivery=invalid',
                   'target_seconds=0', 'target_seconds=2592001', 'target_seconds=1&target_seconds=2',
                   'timing=late', 'timing=unknown&target_seconds=1', 'target_seconds=1.0']:
        assert admin.get(api+'/events.csv?'+params).status_code == 422
    send = path.removesuffix('/review')+'/handoff'
    consent = dict(consent=True, purpose='rule_trigger_v1')
    assert admin.post(send,json=consent).json()['status']=='unconfigured'
    assert admin.get(api).json()['handoff_configured'] is False
    from app.infrastructure.analytics_relay import AnalyticsRelay
    relay = AnalyticsRelay({('other-site','other-owner'): 'never opened'})
    original = app.state.analytics_delivery_adapter
    try:
        app.state.analytics_delivery_adapter = relay
        assert admin.post(send,json=consent).json()['status']=='unconfigured'
        scoped = admin.get(api).json()
        assert not scoped['handoff_configured'] and 'handoff' not in scoped['events'][0]
        assert 'never opened' not in str(scoped)
        keys = []
        class LocalSink:
            def deliver(self, payload, idempotency_key):
                keys.append(idempotency_key)
                if len(keys)==1:
                    raise TimeoutError()
                return True
        app.state.analytics_delivery_adapter = LocalSink()
        assert admin.post(send,json=consent).json()['status']=='retry_required'
        first = admin.get(api).json()
        assert first['handoff_configured']
        receipt = first['events'][0]['handoff']
        assert receipt['retry_due'] and receipt['retry_at'] == receipt['updated_at']
        waiting, = exported(dict(review='open', delivery='due', attempts='first'))
        assert waiting['event_id']==events[0]['id'] and waiting['retry_due']=='true'
        assert waiting['attempts']=='1' and waiting['handoff_status']=='retry_required'
        request = json.dumps(dict(kind='rule_trigger_v1', key=keys[0])).encode()+b'\n'
        assert waiting['expected_local_request_sha256']==hashlib.sha256(request).hexdigest()
        assert 'timing' not in waiting
        clock += timedelta(seconds=60)
        pending, = exported(dict(target_seconds=60, timing='waiting'))
        snapshot, = exported(goal)
        assert snapshot['waiting']=='1' and snapshot['result']=='insufficient_data'
        assert pending['event_to_connector_ms']=='60000'
        clock += timedelta(microseconds=1)
        overdue, = exported(dict(target_seconds=60, timing='overdue'))
        snapshot, = exported(goal)
        assert snapshot['overdue']=='1' and snapshot['result']=='missed'
        assert overdue['event_to_connector_ms']=='60001'
        assert len(exported(dict(target_seconds=60,timing='none')))==99
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:admin.post(send,json=consent).json()['status'], range(2)))
        assert 'accepted' in results and set(results) <= {'sending','accepted'}
        engine.dispose()
        assert admin.post(send,json=consent).json()==dict(status='accepted',replayed=True)
        assert admin.post(send,json=dict(consent,consent=False)).status_code==422
        assert keys==['metrics:'+events[0]['id']]*2
        accepted = admin.get(api).json()['events'][0]['handoff']
        final, = exported(dict(delivery='accepted', attempts='repeated'))
        assert final['attempts']=='2' and final['retry_due']=='false' and not final['retry_at']
        assert final['expected_local_request_sha256']==waiting['expected_local_request_sha256']
        assert not exported(dict(delivery='due')) and len(keys)==2
        clock += timedelta(hours=1)
        measured, = exported(dict(target_seconds=60,timing='late',attempts='repeated'))
        assert measured['event_to_connector_ms']=='60001' and measured['target_seconds']=='60'
        assert len(exported(dict(target_seconds=61,timing='within')))==1
        assert not exported(dict(target_seconds=60,timing='within'))
        late, = exported(goal)
        assert late['late']=='1' and late['overdue']=='0' and late['result']=='missed'
        met, = exported(dict(target_seconds=61, minimum_bps=10000))
        assert met['within']=='1' and met['result']=='met' and met['observed_bps']=='10000'
        assert len(keys)==2
        assert accepted['attempt']==2 and not accepted['retry_due'] and accepted['retry_at'] is None
    finally:
        app.state.analytics_delivery_adapter = original


def test_handoff_eligibility_boundary_and_expiration():
    created = datetime(2026, 12, 14, tzinfo=timezone.utc)
    row = dict(created_at=created.isoformat(), handoff_at=created.isoformat(),
               handoff_state='sending', attempt=1)
    eligible = created + timedelta(minutes=5)
    before = history._receipt(row, (eligible-timedelta(microseconds=1)).isoformat())['handoff']
    assert not before['retry_due'] and before['retry_at'] == eligible.isoformat()
    assert history._receipt(row, eligible.isoformat())['handoff']['retry_due']
    late = created + timedelta(days=30, minutes=-1)
    row['handoff_at'] = late.isoformat()
    held = history._receipt(row, late.isoformat())['handoff']
    assert not held['retry_due'] and held['retry_at'] is None
    assert history._receipt({}, late.isoformat()) == {}


def test_connector_clock_offsets_and_inconsistency():
    from app.domain.analytics_evidence import elapsed_ms, timing_band
    start='2026-12-01T00:00:00Z'
    receipt=dict(status='accepted', updated_at='2026-12-01T03:00:01+03:00')
    assert elapsed_ms(start, receipt, '2026-12-01T00:00:02Z')==1000
    assert elapsed_ms(start, receipt, start) is None
    assert elapsed_ms('2026-12-01T00:00:02Z', receipt, '2026-12-01T00:00:03Z') is None
    assert timing_band(receipt,None,1)=='inconsistent'
    assert timing_band(receipt,1000,1)=='within'
    assert timing_band(receipt,1001,1)=='late'
    assert timing_band({},None,1)=='none'


def test_connector_window_uses_exact_fraction_and_fails_closed_on_inconsistent_time():
    from app.domain.analytics_evidence import window_summary
    def event(ms):
        return dict(handoff={'status':'accepted'},event_to_connector_ms=ms)
    rows=[event(0),event(1000),event(1001)]
    assert window_summary(rows,'now',1,6666)['result']=='met'
    summary=window_summary(rows,'now',1,6667)
    assert summary['result']=='missed' and summary['observed_bps']==6666
    assert window_summary(rows+[event(None)],'now',1,1)['result']=='inconsistent'
    assert window_summary([],'now',1,1)['result']=='insufficient_data'
