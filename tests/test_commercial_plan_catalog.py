from concurrent.futures import ThreadPoolExecutor
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from app.server import create_app


@pytest.fixture
def system(tmp_path):
    # Keep every test's credentials and published snapshots independent.
    url = os.environ.get('PX_CATALOG_TEST_URL', 'sqlite:///' + str(tmp_path / 'plans.sqlite'))
    admin = None
    if not url.startswith('sqlite:'):
        assert os.environ.get('PX_ALLOW_CATALOG_TEST_DATABASE') == 'YES'
        admin = create_engine(url)
        schema = 'px_catalog_qa_' + uuid4().hex
        with admin.begin() as tx:
            tx.exec_driver_sql('CREATE SCHEMA ' + schema)
        parsed = make_url(url)
        url = parsed.set(query={**parsed.query, 'options':'-csearch_path=' + schema}).render_as_string(hide_password=False)
    try:
        app = create_app(url, origin='http://testserver', seed_demo=True)
        with TestClient(app) as client:
            yield app, client
    finally:
        if admin is not None:
            with admin.begin() as tx:
                tx.exec_driver_sql('DROP SCHEMA ' + schema + ' CASCADE')
            admin.dispose()


def login(client, app, role='platform'):
    account = next(a for a in app.state.seed_credentials if a['role'] == role)
    result = client.post('/api/auth/login', json={'email': account['email'], 'password': account['password']})
    client.headers.update({'X-CSRF': result.json()['csrf'], 'Origin': 'http://testserver'})


ROOT = '/api/admin/commercial/plans'
DEFINITION = {'name':'Synthetic', 'limits':{'sites':1,'devices':2,'users':None},
              'features':{'certificates':True}, 'price':{'currency':'KWD','amount_minor':4150,'interval':'month'}}


def test_revision_and_snapshot_lifecycle(system):
    app, client = system
    login(client, app)
    url = ROOT + '/pilot'
    body = {'revision':0, 'definition':DEFINITION}
    saved = client.put(url, json=body)
    assert saved.status_code == 200, saved.text
    assert client.put(url, json=body).json() == saved.json()
    changed = {**DEFINITION, 'name':'Changed'}
    assert client.put(url, json={'revision':0,'definition':changed}).status_code == 409
    payload = {'revision':1}
    with ThreadPoolExecutor(max_workers=4) as pool:
        publications = list(pool.map(lambda _:client.post(url+'/publish',json=payload),range(4)))
    assert all(r.status_code == 200 for r in publications)
    first = publications[0].json()
    assert all(r.json() == first for r in publications)
    assert first['version'] == 1 and first['definition']['price']['minor_unit_exponent'] == 3
    assert client.put(url,json={'revision':1,'definition':changed}).json()['revision'] == 2
    assert client.post(url+'/publish',json=payload).json() == first
    assert client.get(url+'/versions/1').json() == first
    assert client.post(url+'/publish',json={'revision':2}).json()['version'] == 2
    assert len(client.get(url+'/versions').json()['versions']) == 2
    with pytest.raises(DBAPIError), app.state.engine.begin() as tx:
        tx.execute(text("UPDATE px_commercial_plan_versions SET version=7 WHERE plan_code='pilot' AND version=1"))


def test_catalog_permissions_and_validation(system):
    app, client = system
    assert client.get(ROOT).status_code == 401
    login(client, app, 'organizer')
    assert client.get(ROOT).status_code == 403
    assert client.get(ROOT+'/private/versions/1').status_code == 403
    assert client.put(ROOT+'/bad',json={'revision':0,'definition':DEFINITION}).status_code == 403
    login(client, app)
    original = client.headers.pop('X-CSRF')
    assert client.put(ROOT+'/bad',json={'revision':0,'definition':DEFINITION}).status_code == 403
    client.headers['X-CSRF'] = original
    for price in [{'currency':'BOG'}, {'amount_minor':True}, {'amount_minor':4.9}, {'amount_minor':-1},
                  {'amount_minor':2**53}, {'currency':'XXX'}, {'interval':'night'}]:
        body = {**DEFINITION,'price':{**DEFINITION['price'],**price}}
        assert client.put(ROOT+'/bad',json={'revision':0,'definition':body}).status_code == 422
    for delta in [{'limits':{'sites':True,'devices':1,'users':4}}, {'features':{'unknown':True}},
                  {'features':{'certificates':1}}, {'limits':{}}, {'name':'x'*161}]:
        assert client.put(ROOT+'/bad',json={'revision':0,'definition':{**DEFINITION,**delta}}).status_code == 422


PUBLIC = '/api/public/commercial/plans'


def test_public_catalog_published_only_and_latest(system):
    app, client = system
    assert client.get(PUBLIC).json() == {'plans': [], 'next_after': None}
    login(client, app)
    client.put(ROOT+'/pilot', json={'revision':0, 'definition':DEFINITION})
    assert client.get(PUBLIC).json()['plans'] == []
    client.post(ROOT+'/pilot/publish', json={'revision':1})
    client.put(ROOT+'/pilot', json={'revision':1, 'definition':{**DEFINITION, 'name':'Secret draft'}})
    client.cookies.clear()
    client.headers.clear()
    item = client.get(PUBLIC).json()['plans'][0]
    assert set(item) == {'plan_code','version','definition','published_at'}
    assert item['definition']['name'] == 'Synthetic'
    assert item['definition']['price']['minor_unit_exponent'] == 3
    assert 'Secret' not in str(item) and 'source_revision' not in str(item)
    login(client, app)
    client.post(ROOT+'/pilot/publish', json={'revision':2})
    items = client.get(PUBLIC).json()['plans']
    assert len(items) == 1 and items[0]['version'] == 2
    assert items[0]['definition']['name'] == 'Secret draft'


def test_public_catalog_bounded_stable_pagination(system):
    app, client = system
    login(client, app)
    for code in ['z-last','a-first','m-middle']:
        client.put(ROOT+'/'+code, json={'revision':0,'definition':DEFINITION})
        client.post(ROOT+'/'+code+'/publish', json={'revision':1})
    first = client.get(PUBLIC+'?limit=2').json()
    assert [p['plan_code'] for p in first['plans']] == ['a-first','m-middle']
    assert first['next_after'] == 'm-middle'
    final = client.get(PUBLIC+'?limit=2&after=m-middle').json()
    assert [p['plan_code'] for p in final['plans']] == ['z-last']
    assert final['next_after'] is None
    for query in ['limit=0','limit=101','limit=-1','limit=wrong','after='+('x'*49)]:
        assert client.get(PUBLIC+'?'+query).status_code == 422
