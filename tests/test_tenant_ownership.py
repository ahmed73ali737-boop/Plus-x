from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import os
import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from fastapi.testclient import TestClient
from app.server import create_app

PREFIX = '/api/account/tenants'


def login(app, index):
    client = TestClient(app)
    auth = client.post('/api/auth/login', json=app.state.seed_credentials[index])
    assert auth.is_success
    client.headers['X-CSRF'] = auth.json()['csrf']
    return client, auth.json()['user']['id']


@pytest.fixture
def app(tmp_path):
    native = os.environ.get('PX_TENANT_TEST_DATABASE_URL')
    url = 'sqlite:///'+str(tmp_path/'tenant.sqlite')
    admin_engine = None
    if native:
        admin_engine = create_engine(native)
        schema = 'px_tenant_qa_'+uuid4().hex
        with admin_engine.begin() as tx:
            tx.exec_driver_sql('CREATE SCHEMA '+schema)
        parsed = make_url(native)
        url = parsed.set(query={**parsed.query,'options':'-csearch_path='+schema}).render_as_string(hide_password=False)
    try:
        yield create_app(url,origin='http://testserver',seed_demo=True)
    finally:
        if admin_engine is not None:
            with admin_engine.begin() as tx:
                tx.exec_driver_sql('DROP SCHEMA '+schema+' CASCADE')
            admin_engine.dispose()



def setup_space(app):
    owner, oid = login(app, 0)
    nominee, nid = login(app, 1)
    other, xid = login(app, 2)
    creation = {'name':'Ownership space','request_key':uuid4().hex}
    tenant = owner.post(PREFIX,json=creation).json()
    path = PREFIX+'/'+tenant['id']
    for client in (nominee, other):
        token = owner.post(path+'/invitations').json()['token']
        assert client.post(PREFIX+'/invitations/accept',json={'token':token}).is_success
    return owner, oid, nominee, nid, other, xid, path, creation


def propose(owner,path,nid,key=None):
    return owner.post(path+'/ownership-transfers',json={'target_user_id':nid,'request_key':key or uuid4().hex})


def test_transfer_changes_authority_and_preserves_creation_receipt(app):
    owner,oid,nominee,nid,other,xid,path,creation=setup_space(app)
    key=uuid4().hex
    response=propose(owner,path,nid,key)
    assert response.status_code==200, response.text
    offer=response.json()['transfer']
    assert offer['status']=='pending'
    assert propose(owner,path,nid,key).json()['transfer']==offer
    assert owner.get(path).json()['ownership_transfer']==offer
    assert nominee.get(path).json()['ownership_transfer']==offer
    assert other.get(path).json()['ownership_transfer'] is None
    endpoint=path+'/ownership-transfers/'+offer['id']
    assert other.post(endpoint+'/accept').status_code==403
    assert nominee.post(endpoint+'/accept',headers={'X-CSRF':'wrong'}).status_code==403
    assert nominee.post(endpoint+'/accept').json()=={'ok':True}
    assert nominee.post(endpoint+'/accept').json()=={'ok':True}
    assert nominee.get(path).json()['tenant']['role']=='owner'
    assert owner.get(path).json()['tenant']['role']=='member'
    assert owner.post(path+'/invitations').status_code==403
    assert nominee.delete(path+'/members/'+nid).status_code==409
    assert owner.post(PREFIX,json=creation).json()=={'id':path.rsplit('/',1)[1],'name':creation['name'],'role':'member','state':'active','state_revision':1}
    assert nominee.delete(path+'/members/'+oid).is_success
    assert owner.post(PREFIX,json=creation).json()['role'] is None
    assert owner.get(path).status_code==404
    assert nominee.get(path).json()['tenant']['role']=='owner'


def test_offer_conflicts_cancellation_expiry_and_stale_membership(app):
    from sqlalchemy import update
    from app.infrastructure.persistence.tenant_tables import tenant_ownership_transfers as offers
    owner,oid,nominee,nid,other,xid,path,_=setup_space(app)
    assert propose(nominee,path,xid).status_code==403
    assert propose(owner,path,oid).status_code==409
    assert propose(owner,path,'missing').status_code==404
    key=uuid4().hex
    offer=propose(owner,path,nid,key).json()['transfer']
    endpoint=path+'/ownership-transfers/'+offer['id']
    assert propose(owner,path,xid).status_code==409
    assert propose(owner,path,xid,key).status_code==409
    assert nominee.delete(endpoint).status_code==403
    assert owner.delete(endpoint).is_success
    assert owner.delete(endpoint).is_success
    assert nominee.post(endpoint+'/accept').status_code==409
    offer=propose(owner,path,nid).json()['transfer']
    endpoint=path+'/ownership-transfers/'+offer['id']
    assert owner.delete(path+'/members/'+nid).is_success
    token=owner.post(path+'/invitations').json()['token']
    assert nominee.post(PREFIX+'/invitations/accept',json={'token':token}).is_success
    assert nominee.post(endpoint+'/accept').status_code==409
    assert owner.delete(endpoint).is_success
    offer=propose(owner,path,nid).json()['transfer']
    with app.state.engine.begin() as tx:
        tx.execute(update(offers).where(offers.c.id==offer['id']).values(expires_at='2000-01-01T00:00:00+00:00'))
    assert nominee.post(path+'/ownership-transfers/'+offer['id']+'/accept').status_code==409
    assert owner.get(path).json()['ownership_transfer'] is None
    assert propose(owner,path,xid).is_success


def test_competing_proposals_and_accept_removal_races(app):
    owner,oid,nominee,nid,other,xid,path,_=setup_space(app)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda uid:propose(owner,path,uid),[nid,xid]))
    assert sorted(r.status_code for r in responses)==[200,409]
    offer=next(r.json()['transfer'] for r in responses if r.is_success)
    target=nominee if offer['to_user_id']==nid else other
    endpoint=path+'/ownership-transfers/'+offer['id']+'/accept'
    with ThreadPoolExecutor(max_workers=2) as pool:
        a=pool.submit(target.post,endpoint)
        b=pool.submit(owner.delete,path+'/members/'+offer['to_user_id'])
        accepted,removed=a.result(),b.result()
    assert (accepted.status_code,removed.status_code) in [(200,403),(404,200)]
    roster=(target if accepted.is_success else owner).get(path).json()['members']
    assert sum(m['role']=='owner' for m in roster)==1


def test_replay_does_not_retransfer_and_current_owner_controls_support(app):
    owner,oid,nominee,nid,other,xid,path,_=setup_space(app)
    ticket=other.post(path+'/support',json={'kind':'request','subject':'Help','body':'Private',
                                          'request_key':uuid4().hex}).json()['id']
    key=uuid4().hex
    first=propose(owner,path,nid,key).json()['transfer']
    first_endpoint=path+'/ownership-transfers/'+first['id']
    assert nominee.post(first_endpoint+'/accept').is_success
    assert propose(owner,path,nid,key).json()['transfer']['status']=='accepted'
    assert owner.patch(path+'/support/'+ticket,json={'revision':1,'state':'closed'}).status_code==404
    assert nominee.patch(path+'/support/'+ticket,json={'revision':1,'state':'closed'}).is_success
    second=propose(nominee,path,xid).json()['transfer']
    assert other.post(path+'/ownership-transfers/'+second['id']+'/accept').is_success
    assert nominee.post(first_endpoint+'/accept').is_success
    assert other.get(path).json()['tenant']['role']=='owner'
    assert owner.delete(first_endpoint).status_code==403
    assert other.delete(first_endpoint).status_code==409
    assert other.delete(path+'/members/'+nid).is_success
    assert nominee.post(first_endpoint+'/accept').status_code==404
    token=other.post(path+'/invitations').json()['token']
    assert nominee.post(PREFIX+'/invitations/accept',json={'token':token}).is_success
    assert nominee.post(first_endpoint+'/accept').status_code==409
    assert other.get(path).json()['tenant']['role']=='owner'


def test_cross_tenant_validation_and_inactive_nominee(app):
    from sqlalchemy import update
    from app.db import users
    owner,oid,nominee,nid,other,xid,path,_=setup_space(app)
    foreign=PREFIX+'/'+other.post(PREFIX,json={'name':'Foreign','request_key':uuid4().hex}).json()['id']
    assert propose(owner,foreign,nid).status_code==404
    for payload in ({'target_user_id':nid}, {'target_user_id':nid,'request_key':'short'},
                    {'target_user_id':None,'request_key':uuid4().hex}):
        assert owner.post(path+'/ownership-transfers',json=payload).status_code==422
    with app.state.engine.begin() as tx:
        tx.execute(update(users).where(users.c.id==nid).values(active=0))
    assert propose(owner,path,nid).status_code==404
    with app.state.engine.begin() as tx:
        tx.execute(update(users).where(users.c.id==nid).values(active=1))
    offer=propose(owner,path,nid).json()['transfer']
    endpoint='/ownership-transfers/'+offer['id']
    assert other.delete(foreign+endpoint).status_code==404
    assert other.post(foreign+endpoint+'/accept').status_code==404
    assert owner.delete(path+'/ownership-transfers/missing').status_code==404
    with app.state.engine.begin() as tx:
        tx.execute(update(users).where(users.c.id==nid).values(active=0))
    assert nominee.post(path+endpoint+'/accept').status_code==401
    assert owner.get(path).json()['tenant']['role']=='owner'


def test_accept_and_cancel_have_one_serialized_outcome(app):
    owner,oid,nominee,nid,other,xid,path,_=setup_space(app)
    offer=propose(owner,path,nid).json()['transfer']
    endpoint=path+'/ownership-transfers/'+offer['id']
    with ThreadPoolExecutor(max_workers=2) as pool:
        a=pool.submit(nominee.post,endpoint+'/accept')
        b=pool.submit(owner.delete,endpoint)
        codes=(a.result().status_code,b.result().status_code)
    assert codes in [(200,403),(409,200)]
    assert owner.get(path).json()['tenant']['role']==('member' if codes[0]==200 else 'owner')


def test_raw_029_upgrade_backfills_and_never_resets_current_owner(tmp_path):
    from pathlib import Path
    from sqlalchemy import text
    from tools.migrate_postgres import execute_script
    from app.infrastructure.persistence.tenant_tables import ensure_sqlite_ownership_schema
    root=Path(__file__).resolve().parents[1]
    native=os.getenv('PX_TENANT_TEST_DATABASE_URL')
    engine=create_engine(native or 'sqlite:///'+str(tmp_path/'old-ownership.sqlite'))
    schema='px_owner_upgrade_'+uuid4().hex
    try:
        with engine.begin() as tx:
            if native:
                tx.exec_driver_sql('CREATE SCHEMA '+schema)
                tx.exec_driver_sql('SET LOCAL search_path TO '+schema)
            tx.exec_driver_sql('CREATE TABLE px_users (id VARCHAR(64) PRIMARY KEY)')
            tx.exec_driver_sql("INSERT INTO px_users VALUES ('creator'),('successor')")
            for file in ('025_tenant_spaces.sql','027_tenant_support.sql','028_tenant_support_triage.sql','029_tenant_support_ratings.sql'):
                sql=(root/'ops'/file).read_text()
                # SQLite's legacy startup path adds the same 028 columns.
                if not native:
                    sql=sql.replace('ADD COLUMN IF NOT EXISTS','ADD COLUMN')
                execute_script(tx,sql)
            tx.exec_driver_sql("INSERT INTO px_tenants VALUES ('space','creator','receipt','Original','old')")
            tx.exec_driver_sql("INSERT INTO px_tenant_memberships VALUES ('space','creator','old'),('space','successor','later')")
            tx.exec_driver_sql("""INSERT INTO px_tenant_support_tickets
                (id,tenant_id,requester_id,kind,subject,state,revision,request_key,request_hash,created_at,updated_at)
                VALUES ('t','space','creator','request','Legacy','open',1,'key','hash','old','old')""")
            execute_script(tx,(root/'ops/030_tenant_ownership.sql').read_text())
            assert tuple(tx.execute(text('SELECT tenant_id,user_id,revision FROM px_tenant_ownerships')).one())==('space','creator',1)
            tx.exec_driver_sql("UPDATE px_tenant_ownerships SET user_id='successor',revision=2 WHERE tenant_id='space'")
            execute_script(tx,(root/'ops/030_tenant_ownership.sql').read_text())
        if not native:
            ensure_sqlite_ownership_schema(engine)
        with engine.begin() as tx:
            if native:
                tx.exec_driver_sql('SET LOCAL search_path TO '+schema)
            assert tuple(tx.execute(text('SELECT tenant_id,user_id,revision FROM px_tenant_ownerships')).one())==('space','successor',2)
            assert tuple(tx.execute(text('SELECT owner_user_id,request_key,name FROM px_tenants')).one())==('creator','receipt','Original')
            assert tx.execute(text('SELECT count(*) FROM px_tenant_memberships')).scalar_one()==2
            assert tx.execute(text('SELECT subject FROM px_tenant_support_tickets')).scalar_one()=='Legacy'
    finally:
        if native:
            with engine.begin() as tx:
                tx.exec_driver_sql('DROP SCHEMA IF EXISTS '+schema+' CASCADE')
        engine.dispose()


def test_sqlite_create_all_compat_backfills_existing_legacy_tenant(tmp_path):
    from pathlib import Path
    from sqlalchemy import text
    from app.infrastructure.persistence.tenant_tables import tenant_ownerships, tenant_ownership_transfers, ensure_sqlite_ownership_schema
    from tools.migrate_postgres import execute_script
    engine=create_engine('sqlite:///'+str(tmp_path/'compat.sqlite'))
    try:
        with engine.begin() as tx:
            tx.exec_driver_sql('CREATE TABLE px_users (id VARCHAR(64) PRIMARY KEY)')
            tx.exec_driver_sql("INSERT INTO px_users VALUES ('creator'),('successor')")
            execute_script(tx,(Path(__file__).resolve().parents[1]/'ops/025_tenant_spaces.sql').read_text())
            tx.exec_driver_sql("INSERT INTO px_tenants VALUES ('space','creator','receipt','Original','old')")
        tenant_ownerships.create(engine)
        tenant_ownership_transfers.create(engine)
        ensure_sqlite_ownership_schema(engine)
        with engine.begin() as tx:
            assert tuple(tx.execute(text('SELECT tenant_id,user_id,revision FROM px_tenant_ownerships')).one())==('space','creator',1)
            tx.exec_driver_sql("UPDATE px_tenant_ownerships SET user_id='successor',revision=2")
        ensure_sqlite_ownership_schema(engine)
        with engine.connect() as tx:
            assert tuple(tx.execute(text('SELECT tenant_id,user_id,revision FROM px_tenant_ownerships')).one())==('space','successor',2)
    finally:
        engine.dispose()
