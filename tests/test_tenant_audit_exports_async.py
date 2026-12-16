"""HTTP state machine and real file artifacts, with optional native PostgreSQL."""
from uuid import uuid4
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import insert, update
from test_tenant_audit import app, actors, space
from test_tenant_audit_export import populate
from app.application import tenant_audit_exports as exports
from app.application.ports import persistence
from app.api.tenant_audit_export_routes import install_tenant_audit_export_routes
from app.infrastructure.persistence.tenant_audit_export_repository import SqlTenantAuditExports
from app.infrastructure.persistence.tenant_audit_export_tables import jobs, quota
from app.infrastructure.tenant_audit_artifacts import PrivateAuditArtifacts
from app.infrastructure.persistence.tables import audit, users, sessions
from app.infrastructure.persistence.tenant_tables import tenant_ownerships

pytestmark = pytest.mark.skipif(os.name != 'posix',reason='POSIX permission bits')


@pytest.fixture(autouse=True)
def export_routes(app,tmp_path):
    persistence.install(tenant_audit_exports=SqlTenantAuditExports())
    jobs.create(app.state.engine,checkfirst=True); quota.create(app.state.engine,checkfirst=True)
    from app.application.auth_service import identify_request
    identify = identify_request
    root = tmp_path/'private-artifacts'
    install_tenant_audit_export_routes(app,app.state.engine,identify,lambda:PrivateAuditArtifacts(root))
    # Late fixture installation must precede the application GET catch-all.
    app.router.routes.insert(0,app.router.routes.pop())
    with_artifacts = PrivateAuditArtifacts(root)
    yield with_artifacts
    with_artifacts.close()


def create(owner,path,**fields):
    response=owner.post(path+'/audit/exports',json={'request_key':uuid4().hex,**fields})
    assert response.status_code==202,response.text
    return response.json()


def run(app,artifacts):
    job=exports.claim(app.state.engine)
    assert job
    assert exports.build(app.state.engine,artifacts,job,heartbeat=app.state.engine.dialect.name=='postgresql')
    return job


def test_complete_job_idempotency_and_private_download(app,actors,export_routes):
    (admin,_),(owner,uid),(member,_)=actors
    path=space(owner);populate(app,path,uid,507)
    key=uuid4().hex
    job=create(owner,path,request_key=key,action='tenant_support_created')
    assert create(owner,path,request_key=key,action='tenant_support_created')['id']==job['id']
    assert owner.post(path+'/audit/exports',json={'request_key':key,'ttl_seconds':3600}).status_code==409
    url=path+'/audit/exports/'+job['id']
    assert owner.get(url+'/download').status_code==409
    assert member.get(url).status_code==404
    assert admin.get(url).status_code==404
    run(app,export_routes)
    status=owner.get(url).json(); response=owner.get(url+'/download',headers={'X-PX-Receipt':'v1'})
    ident=response.headers['X-PX-Receipt']
    proof=hashlib.sha256(ident.encode()+response.content).hexdigest()
    owner.post(path+'/usage/downloads/'+ident+'/confirm',json={'digest':proof}).raise_for_status()
    assert status['state']=='complete'
    assert response.status_code==200,response.text
    assert response.json()['count']==507==status['count']
    assert len(response.content)==status['size_bytes']
    transfer=owner.get(path+'/usage').json()['downloads_today'][0]
    assert transfer['confirmed']==1 and transfer['confirmed_bytes']==len(response.content)
    assert (transfer['completed'], transfer['sent_bytes'], transfer['interrupted'])==(1,len(response.content),0)
    assert hashlib.sha256(response.content).hexdigest()==status['sha256']
    assert 'SECRET_' not in response.text
    assert 'no-store' in response.headers['cache-control']
    assert owner.post(url+'/cancel').status_code==409
    assert owner.get(path+'/audit/exports').json()['jobs'][0]['id']==job['id']
    assert exports.cleanup(app.state.engine,export_routes)==0
    assert owner.get(url+'/download').status_code==200


def test_cancel_retry_crash_recovery_and_stale_worker_fencing(app,actors,export_routes):
    _,(owner,uid),_=actors
    path=space(owner);job=create(owner,path);url=path+'/audit/exports/'+job['id']
    first=exports.claim(app.state.engine)
    assert exports.claim(app.state.engine) is None
    assert owner.post(url+'/cancel').json()['state']=='cancelled'
    assert not exports.build(app.state.engine,export_routes,first,heartbeat=False)
    assert owner.get(url+'/download').status_code==409
    assert owner.post(url+'/retry').json()['state']=='queued'
    crashed=exports.claim(app.state.engine)
    # Process death leaves private partial file and durable lease, never download.
    name,stream=export_routes.create(crashed);stream.write(b'incomplete');stream.close()
    with app.state.engine.begin() as tx:
        tx.execute(update(jobs).where(jobs.c.id==job['id']).values(lease_until='2000'))
    resumed=exports.claim(app.state.engine)
    assert resumed['attempt']==3 and resumed['lease_token']!=crashed['lease_token']
    assert not exports.build(app.state.engine,export_routes,crashed,heartbeat=False)
    assert exports.build(app.state.engine,export_routes,resumed,heartbeat=False)
    assert owner.get(url+'/download').status_code==200
    assert owner.get(url).json()['attempt']==3
    assert name in os.listdir(export_routes.fd)  # no premature evidence deletion


@pytest.mark.parametrize('change',['ownership','account','session'])
def test_fresh_download_authority(app,actors,export_routes,change):
    _,(owner,uid),(member,mid)=actors
    path=space(owner);job=create(owner,path);run(app,export_routes)
    with app.state.engine.begin() as tx:
        if change=='ownership': tx.execute(update(tenant_ownerships).where(tenant_ownerships.c.tenant_id==path.split('/')[-1]).values(user_id=mid))
        elif change=='account': tx.execute(update(users).where(users.c.id==uid).values(active=0))
        else: tx.execute(sessions.delete().where(sessions.c.user_id==uid))
    assert owner.get(path+'/audit/exports/'+job['id']+'/download').status_code in (401,403,404)


def test_expiry_cleanup_and_safety_limit(app,actors,export_routes,monkeypatch):
    from app.domain import tenant_audit_exports as rules
    _,(owner,uid),_=actors
    path=space(owner);job=create(owner,path);url=path+'/audit/exports/'+job['id']
    monkeypatch.setattr(rules,'MAX_BYTES',10)
    claimed=exports.claim(app.state.engine)
    assert not exports.build(app.state.engine,export_routes,claimed,heartbeat=False)
    assert owner.get(url).json()['error']=='AUDIT_EXPORT_SAFETY_LIMIT'
    assert owner.get(url+'/download').status_code==409
    with app.state.engine.begin() as tx:
        tx.execute(update(jobs).where(jobs.c.id==job['id']).values(expires_at='2000'))
    assert owner.get(url+'/download').status_code==410
    assert exports.cleanup(app.state.engine,export_routes)==1
    assert os.listdir(export_routes.fd)==[]
    assert owner.get(url).json()['state']=='expired'
    assert exports.cleanup(app.state.engine,export_routes)==0
    with app.state.engine.connect() as tx:
        receipts=tx.execute(audit.select().where(audit.c.action=='tenant_export_cleanup_completed')).mappings().all()
        assert [row['details']['job_id'] for row in receipts]==[job['id']]


def test_storage_rejects_symlinks_and_paths(export_routes,tmp_path):
    root=tmp_path/'linked';root.symlink_to(tmp_path/'private-artifacts',target_is_directory=True)
    with pytest.raises(OSError): PrivateAuditArtifacts(root)
    with pytest.raises(ValueError): export_routes.open('../../etc/passwd',0)
    name='a'*32+'.'+'b'*32+'.json'
    os.symlink('/etc/passwd',name,dir_fd=export_routes.fd)
    with pytest.raises(OSError): export_routes.open(name,0)


def test_native_snapshot_and_authority_changes_during_build(app,actors,export_routes,monkeypatch):
    if app.state.engine.dialect.name!='postgresql': pytest.skip('requires disposable PostgreSQL test database')
    _,(owner,uid),(member,mid)=actors
    path=space(owner);tid=path.split('/')[-1];populate(app,path,uid,507)
    job=create(owner,path,action='tenant_support_created')
    original=persistence.tenant_audit_exports.events
    changed=[]
    def intercept(*args,**kwargs):
        result=original(*args,**kwargs)
        if not changed:
            changed.append(True)
            with app.state.engine.begin() as tx:
                tx.execute(insert(audit).values(id=uuid4().hex,user_id=uid,action='tenant_support_created',at='2000',details={'tenant_id':tid}))
        return result
    monkeypatch.setattr(persistence.tenant_audit_exports,'events',intercept)
    run(app,export_routes)
    assert owner.get(path+'/audit/exports/'+job['id']+'/download').json()['count']==507
    for mode in ('ownership','account'):
        job=create(owner,path)
        claimed=exports.claim(app.state.engine)
        changed.clear()
        def revoke(*args,**kwargs):
            result=original(*args,**kwargs)
            if not changed:
                changed.append(True)
                with app.state.engine.begin() as tx:
                    if mode=='ownership': tx.execute(update(tenant_ownerships).where(tenant_ownerships.c.tenant_id==tid).values(user_id=mid))
                    else: tx.execute(update(users).where(users.c.id==uid).values(active=0))
            return result
        monkeypatch.setattr(persistence.tenant_audit_exports,'events',revoke)
        assert not exports.build(app.state.engine,export_routes,claimed)
        with app.state.engine.begin() as tx:
            tx.execute(update(tenant_ownerships).where(tenant_ownerships.c.tenant_id==tid).values(user_id=uid))
            tx.execute(update(users).where(users.c.id==uid).values(active=1))
        assert owner.get(path+'/audit/exports/'+job['id']+'/download').status_code==409


def test_double_claim_request_quota_and_explicit_ttl(app,actors,export_routes):
    _,(owner,uid),_=actors
    path=space(owner)
    assert owner.post(path+'/audit/exports',json={'request_key':'ttl','ttl_seconds':1}).status_code==422
    job=create(owner,path,ttl_seconds=3600)
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:exports.claim(app.state.engine),range(2)))
    assert sum(item is not None for item in results)==1
    for _ in range(3): create(owner,path)
    assert owner.post(path+'/audit/exports',json={'request_key':'fifth'}).status_code==429
    assert owner.post(path+'/audit/exports/'+job['id']+'/cancel').is_success
    # Cancellation does not reclaim disk reservation before explicit expiry cleanup.
    assert owner.post(path+'/audit/exports',json={'request_key':'still-fifth'}).status_code==429


def test_worker_claim_rechecks_account_and_owner(app,actors,export_routes):
    _,(owner,uid),(member,mid)=actors
    path=space(owner);job=create(owner,path)
    with app.state.engine.begin() as tx:
        tx.execute(update(tenant_ownerships).where(tenant_ownerships.c.tenant_id==path.split('/')[-1]).values(user_id=mid))
    assert exports.claim(app.state.engine) is None
    with app.state.engine.connect() as tx:
        assert persistence.tenant_audit_exports.get(tx,job['id'])['error']=='AUDIT_EXPORT_AUTHORITY_CHANGED'


def test_artifact_larger_than_synchronous_16mib(app,actors,export_routes,monkeypatch):
    # Real disk writes >16 MiB with fixed page size; synthetic safe projected rows
    # keep this capacity check independent of database insertion throughput.
    _,(owner,uid),_=actors
    path=space(owner);job=create(owner,path)
    pages=[]
    def page(tx,user,tenant_id,limit,**cursor):
        index=int(cursor.get('before_id','0'))
        pages.append(limit)
        events=[{'id':str(i),'actor_id':uid,'action':'tenant_created','at':'2026',
                 'details':{'tenant_id':'a'*64},'capacity_test_padding':'x'*700} for i in range(index,index+limit)]
        return {'events':events,'next_cursor':{'before_at':'2026','before_id':str(index+limit)} if index+limit<20000 else None}
    monkeypatch.setattr(exports,'activity',page)
    run(app,export_routes)
    status=owner.get(path+'/audit/exports/'+job['id']).json()
    assert status['size_bytes'] > 16*1024*1024 and status['count']==20000
    assert max(pages)==250
    # HTTP streaming completion and digest covers the same private published bytes.
    response=owner.get(path+'/audit/exports/'+job['id']+'/download')
    assert len(response.content)==status['size_bytes']
    transfer=owner.get(path+'/usage').json()['downloads_today'][0]
    assert (transfer['completed'], transfer['sent_bytes'], transfer['interrupted'])==(1,len(response.content),0)
    assert hashlib.sha256(response.content).hexdigest()==status['sha256']


def test_authority_rechecked_after_snapshot_before_publish(app,actors,export_routes,monkeypatch):
    from contextlib import contextmanager
    _,(owner,uid),_=actors
    path=space(owner);job=create(owner,path)
    claimed=exports.claim(app.state.engine)
    original=persistence.transactions.snapshot
    @contextmanager
    def revoked_snapshot(database):
        with original(database) as tx:
            yield tx
        with database.begin() as tx:
            tx.execute(update(users).where(users.c.id==uid).values(active=0))
    monkeypatch.setattr(persistence.transactions,'snapshot',revoked_snapshot)
    assert not exports.build(app.state.engine,export_routes,claimed,heartbeat=False)
    with app.state.engine.connect() as tx:
        record=persistence.tenant_audit_exports.get(tx,job['id'])
        assert record['state']=='failed' and record['artifact'] is None
    assert not any(name.endswith('.json') for name in os.listdir(export_routes.fd))


def test_low_disk_fails_without_partial_delivery(app,actors,export_routes,monkeypatch):
    from types import SimpleNamespace
    _,(owner,uid),_=actors
    path=space(owner);job=create(owner,path)
    claimed=exports.claim(app.state.engine)
    monkeypatch.setattr(os,'fstatvfs',lambda _:SimpleNamespace(f_bavail=1,f_frsize=4096))
    assert not exports.build(app.state.engine,export_routes,claimed,heartbeat=False)
    url=path+'/audit/exports/'+job['id']
    assert owner.get(url).json()['error']=='AUDIT_EXPORT_STORAGE_LOW'
    assert owner.get(url+'/download').status_code==409
    assert not any(name.endswith('.json') for name in os.listdir(export_routes.fd))
