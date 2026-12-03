"""R15 measurement: bounded child projection queries, without changing lock safety."""
import pytest
from sqlalchemy import event, select, update
from app.db import sites
from app.server import create_app
from app.infrastructure.seed import seed_demo_data
from harness_support import app_client


@pytest.mark.parametrize('mapped',[False,True])
def test_70_children_use_bounded_queries_and_published_content(tmp_path,monkeypatch,mapped):
    # Measure the HTTP projection alone; elected background jobs use their own
    # connections and have separate lifecycle/lease/load acceptance tests.
    from app.application.self_certificate_runtime import CertificateWorkers
    monkeypatch.setattr(CertificateWorkers,'start',lambda self:None)
    app=create_app('sqlite:///'+str(tmp_path/'seventy.sqlite'),origin='http://testserver',seed_demo=False)
    with app_client(app) as client:
        credentials=seed_demo_data(app.state.engine,count=70)
        if mapped:
            from tools.tenant_ownership_audit import inventory,BUCKETS
            from tools.tenant_ownership_plan import validate
            from tools.tenant_ownership_apply import apply
            auth=client.post('/api/auth/login',json=credentials[0]);assert auth.is_success
            client.headers['X-CSRF']=auth.json()['csrf']
            tenant=client.post('/api/account/tenants',json={'name':'Public owner','request_key':'public-query-budget-00000000000000'}).json()['id']
            with app.state.engine.begin() as tx:
                rows=[{'kind':kind,'id':ident,'tenant_id':tenant} for group in inventory(tx)['components']
                      for kind,bucket in BUCKETS.items() for ident in group[bucket]]
                rows.sort(key=lambda r:(r['kind'],r['id'],r['tenant_id']))
                apply(tx,rows,validate(tx,rows)['snapshot_plan_sha256'])
        with app.state.engine.begin() as c:
            site=dict(c.execute(select(sites).where(sites.c.id=='agency-01')).mappings().one())
            draft={**site['draft'],'title':'SECRET UNPUBLISHED TITLE'}
            c.execute(update(sites).where(sites.c.id==site['id']).values(draft=draft))
        statements=[]
        def observed(conn,cursor,statement,parameters,context,executemany):
            if statement.lstrip().upper().startswith('SELECT'):statements.append(statement)
        event.listen(app.state.engine,'before_cursor_execute',observed)
        try:response=client.get('/api/public/site/demo')
        finally:event.remove(app.state.engine,'before_cursor_execute',observed)
        assert response.status_code==200
        assert len(response.json()['agencies'])==70
        assert 'SECRET UNPUBLISHED TITLE' not in response.text
        print('70-child public projection SELECT count:',len(statements))
        assert len(statements)<=12, f'Unbounded child SELECTs: {len(statements)}'
