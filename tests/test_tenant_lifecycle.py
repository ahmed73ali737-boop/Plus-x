from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import os
from pathlib import Path
from sqlalchemy import create_engine, text
from test_tenant_ownership import app, setup_space, propose, login, PREFIX


def change(client, path, state='suspended', revision=1):
    return client.post(path+'/lifecycle',json={'state':state,'revision':revision})


def test_lifecycle_authority_validation_replay_and_audit(app):
    owner,oid,member,mid,other,xid,path,_=setup_space(app)
    assert owner.get(path).json()['tenant']['state']=='active'
    assert change(member,path).status_code==403
    for payload in ({}, {'state':'deleted','revision':1}, {'state':'active','revision':True},
                    {'state':'active','revision':0}, {'state':'active','revision':'1'}):
        response=owner.post(path+'/lifecycle',json=payload)
        assert response.status_code==422, response.text
        assert 'TENANT_STATE_INVALID' in response.text
    first=change(owner,path)
    assert first.is_success,first.text
    assert first.json()['tenant']['state_revision']==2
    assert change(owner,path).json()==first.json()
    assert change(owner,path,revision=2).json()==first.json()
    assert change(owner,path,'active',1).status_code==409
    assert 'TENANT_STATE_REVISION_CONFLICT' in change(owner,path,'active',1).text
    assert change(owner,path,'active',2).json()['tenant']['state_revision']==3
    assert change(owner,path,revision=1).status_code==409
    with app.state.engine.connect() as tx:
        rows=tx.execute(text("SELECT action,details FROM px_audit WHERE action IN ('tenant_suspended','tenant_resumed')")).all()
    import json
    events=sorted([(action,json.loads(details) if isinstance(details,str) else details) for action,details in rows],key=lambda event:event[1]['revision'])
    assert [event[0] for event in events]==['tenant_suspended','tenant_resumed']
    assert [event[1] for event in events]==[{'tenant_id':path.split('/')[-1],'revision':2},{'tenant_id':path.split('/')[-1],'revision':3}]


def test_suspension_blocks_writes_preserves_reads_cleanup_and_other_tenants(app):
    owner,oid,member,mid,other,xid,path,_=setup_space(app)
    invite=owner.post(path+'/invitations').json()
    offer=propose(owner,path,mid).json()['transfer']
    endpoint=path+'/ownership-transfers/'+offer['id']
    payload={'kind':'request','subject':'Help','body':'Private','request_key':uuid4().hex}
    ticket=member.post(path+'/support',json=payload).json()['id']
    support=path+'/support/'+ticket
    foreign=PREFIX+'/'+owner.post(PREFIX,json={'name':'Other','request_key':uuid4().hex}).json()['id']
    assert change(owner,path).is_success
    responses=[owner.post(path+'/invitations'),
        other.post(PREFIX+'/invitations/inspect',json={'token':invite['token']}),
        other.post(PREFIX+'/invitations/accept',json={'token':invite['token']}),
        propose(owner,path,xid),member.post(endpoint+'/accept'),
        member.post(path+'/support',json=payload),
        member.post(support+'/messages',json={'body':'Hello','request_key':uuid4().hex}),
        owner.patch(support,json={'revision':1,'state':'closed'}),
        member.post(support+'/rating',json={'revision':1,'score':5})]
    for response in responses:
        assert response.status_code==403,response.text
        assert 'TENANT_SUSPENDED' in response.text
    for client in (owner,member):
        for route in (path,path+'/support',support):
            assert client.get(route).is_success
    assert owner.get(path+'/audit').is_success
    scoped=owner.get(PREFIX).json()['tenants']
    assert {t['id']:t['state'] for t in scoped}[foreign.split('/')[-1]]=='active'
    assert owner.post(foreign+'/invitations').is_success
    assert login(app,0)[0].get(path).is_success
    assert owner.get(path).json()['invitations'][0]['expires_at']==invite['expires_at']
    assert owner.get(path).json()['ownership_transfer']['expires_at']==offer['expires_at']
    assert owner.delete(endpoint).is_success
    assert owner.delete(path+'/invitations/'+invite['id']).is_success
    assert owner.delete(path+'/members/'+oid).status_code==409
    assert other.delete(path+'/members/'+xid).is_success
    assert owner.delete(path+'/members/'+mid).is_success
    assert change(owner,path,'active',2).is_success


def test_transfer_keeps_state_revision_and_old_owner_cannot_suspend(app):
    owner,oid,member,mid,other,xid,path,_=setup_space(app)
    assert change(owner,path).is_success
    assert change(owner,path,'active',2).is_success
    key=uuid4().hex
    offer=propose(owner,path,mid,key).json()['transfer']
    endpoint=path+'/ownership-transfers/'+offer['id']+'/accept'
    assert member.post(endpoint).is_success
    assert change(owner,path,revision=3).status_code==403
    assert member.get(path).json()['tenant']['state_revision']==3
    assert change(member,path,revision=3).is_success
    assert member.post(endpoint).is_success
    assert propose(owner,path,mid,key).json()['transfer']['status']=='accepted'
    assert member.delete(path+'/members/'+oid).is_success
    assert change(owner,path,'active',4).status_code==404


def test_nonmember_admin_cannot_read_or_toggle(app):
    admin,aid=login(app,0)
    owner,oid=login(app,1)
    path=PREFIX+'/'+owner.post(PREFIX,json={'name':'Private','request_key':uuid4().hex}).json()['id']
    invite=owner.post(path+'/invitations').json()
    assert change(owner,path).is_success
    assert change(admin,path).status_code==404
    assert admin.get(path).status_code==404
    assert admin.post(PREFIX+'/invitations/inspect',json={'token':invite['token']}).status_code==403
    assert admin.post(PREFIX+'/invitations/accept',json={'token':invite['token']}).status_code==403
    assert admin.get(PREFIX).json()['tenants']==[]
    assert len(owner.get(path).json()['members'])==1


def test_concurrent_stale_toggle_and_pause_write(app):
    owner,oid,member,mid,other,xid,path,_=setup_space(app)
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies=list(pool.map(lambda _:change(owner,path),range(2)))
    assert all(r.is_success for r in replies)
    assert owner.get(path).json()['tenant']['state_revision']==2
    assert change(owner,path,'active',2).is_success
    with ThreadPoolExecutor(max_workers=2) as pool:
        pause=pool.submit(change,owner,path,'suspended',3)
        write=pool.submit(owner.post,path+'/invitations')
        assert pause.result().is_success
        assert write.result().status_code in (200,403)
    assert owner.post(path+'/invitations').status_code==403
    assert change(owner,path,'active',2).status_code==409


def test_raw_030_upgrade_twice_preserves_suspension(tmp_path):
    from tools.migrate_postgres import execute_script
    from app.infrastructure.persistence.tenant_tables import ensure_sqlite_ownership_schema
    native=os.getenv('PX_TENANT_TEST_DATABASE_URL')
    engine=create_engine(native or 'sqlite:///'+str(tmp_path/'upgrade.sqlite'))
    schema='px_lifecycle_upgrade_'+uuid4().hex
    root=Path(__file__).resolve().parents[1]
    try:
        with engine.begin() as tx:
            if native:
                tx.exec_driver_sql('CREATE SCHEMA '+schema)
                tx.exec_driver_sql('SET LOCAL search_path TO '+schema)
            tx.exec_driver_sql('CREATE TABLE px_users (id VARCHAR(64) PRIMARY KEY)')
            tx.exec_driver_sql("INSERT INTO px_users VALUES ('owner')")
            for file in ('025_tenant_spaces.sql','030_tenant_ownership.sql'):
                execute_script(tx,(root/'ops'/file).read_text())
            tx.exec_driver_sql("INSERT INTO px_tenants VALUES ('space','owner','receipt','Original','old')")
            tx.exec_driver_sql("INSERT INTO px_tenant_ownerships VALUES ('space','owner',5)")
            if native:
                execute_script(tx,(root/'ops/031_tenant_lifecycle.sql').read_text())
        if not native:
            ensure_sqlite_ownership_schema(engine)
        with engine.begin() as tx:
            if native: tx.exec_driver_sql('SET LOCAL search_path TO '+schema)
            assert tuple(tx.execute(text('SELECT state,state_revision FROM px_tenant_ownerships')).one())==('active',1)
            tx.exec_driver_sql("UPDATE px_tenant_ownerships SET state='suspended',state_revision=2")
            if native: execute_script(tx,(root/'ops/031_tenant_lifecycle.sql').read_text())
        if not native: ensure_sqlite_ownership_schema(engine)
        with engine.begin() as tx:
            if native: tx.exec_driver_sql('SET LOCAL search_path TO '+schema)
            assert tuple(tx.execute(text('SELECT user_id,revision,state,state_revision FROM px_tenant_ownerships')).one())==('owner',5,'suspended',2)
    finally:
        if native:
            with engine.begin() as tx: tx.exec_driver_sql('DROP SCHEMA IF EXISTS '+schema+' CASCADE')
        engine.dispose()


def test_lifecycle_migration_is_registered():
    from app.core.migrations import MIGRATION_PATHS
    assert '031_tenant_lifecycle.sql' in {path.name for path in MIGRATION_PATHS}


def test_waiting_write_rechecks_committed_suspension(app):
    """The write starts before suspension commits, waits, then sees its state."""
    from threading import Event, get_ident
    from sqlalchemy import event
    from app.application.tenants import lifecycle
    owner,oid,member,mid,other,xid,path,_=setup_space(app)
    engine=app.state.engine
    waiting=Event()
    main_thread=get_ident()
    def observe(conn,cursor,statement,parameters,context,executemany):
        if get_ident()!=main_thread and (
            (engine.dialect.name=='sqlite' and statement=='BEGIN IMMEDIATE') or
            ('px_tenant_ownerships' in statement and 'FOR UPDATE' in statement)):
            waiting.set()
    event.listen(engine,'before_cursor_execute',observe)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            with engine.begin() as tx:
                lifecycle(tx,{'id':oid},path.split('/')[-1],{'state':'suspended','revision':1})
                pending=pool.submit(owner.post,path+'/invitations')
                assert waiting.wait(10),'write did not reach database serialization point'
                assert not pending.done()
            result=pending.result(timeout=10)
            assert result.status_code==403,result.text
            assert 'TENANT_SUSPENDED' in result.text
    finally:
        event.remove(engine,'before_cursor_execute',observe)


def test_resume_reenables_unexpired_invitation_and_transfer(app):
    owner,oid,member,mid,other,xid,path,_=setup_space(app)
    invite=owner.post(path+'/invitations').json()
    offer=propose(owner,path,mid).json()['transfer']
    assert change(owner,path).is_success
    assert change(owner,path,'active',2).is_success
    inspected=other.post(PREFIX+'/invitations/inspect',json={'token':invite['token']})
    assert inspected.is_success
    assert inspected.json()['expires_at']==invite['expires_at']
    assert other.post(PREFIX+'/invitations/accept',json={'token':invite['token']}).is_success
    assert member.post(path+'/ownership-transfers/'+offer['id']+'/accept').is_success
    assert member.get(path).json()['tenant']['state_revision']==3
