"""One owner's bounded alert history, SQLite or a disposable PostgreSQL schema."""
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
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:admin.post(send,json=consent).json()['status'], range(2)))
        assert 'accepted' in results and set(results) <= {'sending','accepted'}
        engine.dispose()
        assert admin.post(send,json=consent).json()==dict(status='accepted',replayed=True)
        assert admin.post(send,json=dict(consent,consent=False)).status_code==422
        assert keys==['metrics:'+events[0]['id']]*2
        accepted = admin.get(api).json()['events'][0]['handoff']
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
