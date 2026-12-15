"""Regression for owner-trial/renewal locks versus manual settlement notification FKs."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import select

from app.application.ports import persistence
from app.infrastructure.persistence.tenant_notification_tables import notifications
from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals
from app.infrastructure.persistence.tenant_tables import tenant_ownerships
from test_tenant_billing import system, sandbox_case


def settlement(base, command):
    path = base.replace('/account/', '/admin/') + '/invoices/' + command['invoice_id'] + '/reconcile'
    return path, dict(request_key='manual-01', reference='receipt-01', currency='KWD', amount_minor=1050)


@pytest.mark.parametrize('holder', ['billing', 'renewal'])
def test_actor_fence_allows_notification_for_reconciled_invoice(system, holder):
    app, admin, _, _ = system
    engine = app.state.engine
    if engine.dialect.name != 'postgresql':
        pytest.skip('PostgreSQL notification key-share lock required')
    base, _, command = sandbox_case(system)
    tid = base.split('/')[-2]
    path, body = settlement(base, command)
    # Stop immediately after locking the actor, before the tenant wait.
    # A settlement holding the tenant must finish its notification at this point.
    with ThreadPoolExecutor(max_workers=1) as pool:
        with engine.begin() as tx:
            uid = tx.execute(select(tenant_ownerships.c.user_id).where(
                tenant_ownerships.c.tenant_id == tid)).scalar_one()
            if holder == 'billing':
                persistence.billing_party.lock_users(tx, [uid])
            else:
                assert SqlTenantRenewals().lock_actor(tx, uid)['active']
            response = pool.submit(admin.post, path, json=body).result(timeout=10)
            assert response.is_success, response.text
    with engine.connect() as tx:
        assert tx.execute(select(notifications.c.user_id).where(
            notifications.c.tenant_id == tid, notifications.c.kind == 'billing_reconciled')
        ).scalars().all() == [uid]


def test_concurrent_settlement_and_split_refund_trials_remain_separate(system):
    app, admin, owner, _ = system
    base, url, command = sandbox_case(system)
    path, body = settlement(base, command)
    prior = owner.post(url, json=dict(command, scenario='split_refund')).json()['item']
    barrier = Barrier(6, timeout=20)

    def submit(i):
        barrier.wait()
        if i % 3 == 0:
            return admin.post(path, json=body)
        return owner.post(url, json=dict(command, scenario='split_refund', request_key='trial-'+str(i)))

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(submit, range(6)))
    assert results[0].is_success and results[0].json() == results[3].json()
    trials = [response for i,response in enumerate(results) if i % 3]
    assert all(r.is_success or (r.status_code == 409 and r.json()['detail'] == 'PAYMENT_TRIAL_CONFLICT')
               for r in trials)
    app.state.engine.dispose()
    report = owner.get(url).json()
    assert report['invoice_states'] == {command['invoice_id']:'settled'}
    assert report['items'][-1] == prior
    assert len(report['items']) == 1 + sum(r.is_success for r in trials)
    final = owner.get(base).json()
    assert len(final['invoices']) == 1 and final['invoices'][0]['status'] == 'settled'
    assert final['subscription']['status'] == 'active'
