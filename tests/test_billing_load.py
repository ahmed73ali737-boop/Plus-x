"""Full page boundary and owner revocation between scheduler passes."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from threading import Barrier, Event
from time import perf_counter

from app.application import tenant_billing as billing
from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals
from app.infrastructure.persistence.tenant_renewal_tables import renewals
from test_tenant_billing import system
from test_recurring_renewal import schedule
from test_billing_checkpoint import state
from tools import billing_checkpoint as cp
from tools.tenant_renewal_worker import run


def seed(engine, row, count):
    rows = []
    for i in range(count):
        ident = '!load-%05d' % i
        value = {**row, 'id': ident, 'worker_consent': False,
                 'request': {**row['request'], 'request_key': ident}}
        rows.append(dict(id=ident, tenant_id=row['tenant_id'], status='scheduled',
                         request_key=ident, value=value))
    with engine.begin() as tx:
        tx.execute(renewals.insert(), rows)


def test_maximum_window_and_one_more(system, monkeypatch):
    app, _, owner, _ = system
    engine = app.state.engine
    cp.schema.create_all(engine)
    path, _, row = schedule(system)
    seed(engine, row, 1000)
    monkeypatch.setattr(billing, 'now', lambda: '2027-01-01T00:00:00+00:00')
    start = perf_counter()
    result = run(engine, durable=True, execute=True, pages=10, limit=100)
    elapsed = perf_counter() - start
    assert result['checked'] == 1000 and result['pages'] == 10
    assert not result['applied'] and not result['errors'] and not result['scan_complete']
    assert state(engine)['after'] == '!load-00999'
    engine.dispose()
    resumed = run(engine, durable=True, execute=True, limit=100)
    assert resumed['checked'] == resumed['applied'] == 1 and resumed['scan_complete']
    assert state(engine)['receipts'] == state(engine)['cycles'] == 1
    assert len(owner.get(path.replace('/renewals', '/billing')).json()['invoices']) == 2
    print(f'{engine.dialect.name} 1000 non-consenting rows in {elapsed:.3f}s, 1 consented row after restart')


def test_withdrawal_between_pages_is_honoured(system, monkeypatch):
    app, _, owner, _ = system
    engine = app.state.engine
    cp.schema.create_all(engine)
    path, _, row = schedule(system)
    seed(engine, row, 1)
    assert not run(engine, durable=True, execute=True, limit=1)['scan_complete']
    assert owner.post(path + '/' + row['id'] + '/cancel', json={}).is_success
    monkeypatch.setattr(billing, 'now', lambda: '2027-01-01T00:00:00+00:00')
    final = run(engine, durable=True, execute=True, limit=1)
    assert final['scan_complete'] and not final['applied'] and not state(engine)['receipts']
    assert len(owner.get(path.replace('/renewals', '/billing')).json()['invoices']) == 1


def test_eight_workers_one_winner(system, monkeypatch):
    engine = system[0].state.engine
    cp.schema.create_all(engine)
    barrier = Barrier(8, timeout=15)
    release = Event()
    original = SqlTenantRenewals.candidates
    def hold(self, *args):
        assert release.wait(15)
        return original(self, *args)
    monkeypatch.setattr(SqlTenantRenewals, 'candidates', hold)
    def compete():
        barrier.wait()
        try:
            return run(engine, durable=True)['scan_complete']
        except cp.Busy:
            return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(compete) for _ in range(8)]
        try:
            for _ in range(7):
                waiting = [f for f in futures if not f.done()]
                if len(waiting) <= 1:
                    break
                assert wait(waiting, timeout=10, return_when=FIRST_COMPLETED).done
        finally:
            release.set()
    assert sum(f.result() for f in futures) == 1
    assert state(engine, 'renewals/preview')['cycles'] == 1
