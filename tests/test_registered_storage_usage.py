"""Prepared acceptance cases; deliberately UNRUN until final integration.

Uses the existing isolated SQLite/native-PostgreSQL billing fixture. Requires
root wiring of SQL057/060 tables and the scoped media route before execution.
No remote service, provider, real message, or payment is used.
"""
import os
import base64
import copy
import hashlib
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import insert, select, update

from app.application import registered_media, tenant_audit_exports as exports, tenant_usage as usage
from app.application.ports import persistence
from app.domain import tenant_usage as rules
from app.domain.errors import DomainError
from app.domain.site_config import normalize_config
from app.infrastructure.persistence.registered_storage_tables import media, media_receipts
from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships
from app.infrastructure.persistence.tables import assignments, sites
from app.infrastructure.persistence.tenant_audit_export_tables import jobs
from app.infrastructure.registered_public_media import RegisteredPublicMedia
from app.infrastructure.tenant_audit_artifacts import PrivateAuditArtifacts
from tests.test_tenant_billing import setup, system


def configure(system,tmp_path,*,scope='registered-v2',storage=100000,export_bytes=100000,byte_metric=True):
    app,admin,owner,_=system
    tid,path,body=setup(system)
    limits={'chat_messages':10,'export_jobs':10,'storage_bytes':storage}
    if byte_metric:limits['export_bytes']=export_bytes
    policy={'enabled':True,'limits':limits}
    if scope:policy['storage_scope']=scope
    definition={'name':'Registered storage','limits':{'sites':8,'devices':2,'users':8},'features':{},
                'price':{'amount_minor':0,'currency':'KWD','interval':'month'},'usage_policy':policy}
    assert admin.put('/api/admin/commercial/plans/pilot',json={'revision':1,'definition':definition}).is_success
    assert admin.post('/api/admin/commercial/plans/pilot/publish',json={'revision':2}).is_success
    body={**body,'version':2}
    assert owner.post(path+'/enroll',json=body).is_success
    with app.state.engine.begin() as tx:
        uid=persistence.tenants.lock_owner(tx,tid)['user_id']
        actor=persistence.identity.user(tx,uid)
    root=tmp_path/'public-media';root.mkdir()
    state={'app':app,'tenant_id':tid,'actor':actor,'base':path.removesuffix('/billing'),
           'body':body,'artifacts':RegisteredPublicMedia(root),'root':root}
    state['site_id']=add_site(state)
    return state


def add_site(state):
    ident=uuid4().hex
    with state['app'].state.engine.begin() as tx:
        tx.execute(insert(sites).values(id=ident,kind='event',event_id=ident,slug=ident,
            draft=normalize_config({'title':'Registered media acceptance'}),draft_rev=1,published_version=0))
        tx.execute(insert(resource_ownerships).values(kind='event',resource_id=ident,tenant_id=state['tenant_id']))
        tx.execute(insert(assignments).values(id=uuid4().hex,user_id=state['actor']['id'],site_id=ident,
            role='editor',status='active',valid_from=None,valid_until=None,created_at='2026-12-01T00:00:00+00:00'))
    return ident


def payload(state,data,key=None,site_id=None):
    return {'site_id':site_id or state['site_id'],'tenant_id':state['tenant_id'],
            'request_key':key or uuid4().hex,'base64':base64.b64encode(data).decode()}


def upload(state,body,artifacts=None):
    with state['app'].state.engine.begin() as tx:
        return registered_media.upload(tx,state['actor'],body,artifacts or state['artifacts'])


def snapshot(system,state):
    response=system[2].get(state['base']+'/usage')
    assert response.is_success,response.text
    return response.json()


def request_export(state):
    with state['app'].state.engine.begin() as tx:
        return exports.request(tx,state['actor'],state['tenant_id'],{'request_key':uuid4().hex})


def hold(state,enabled):
    with state['app'].state.engine.begin() as tx:
        persistence.tenants.lock_owner(tx,state['tenant_id'])
        old=persistence.tenant_closure.get(tx,state['tenant_id'])
        persistence.tenant_closure.save(tx,state['tenant_id'],
            {'revision':old['revision']+1 if old else 1,'legal_hold':int(enabled)},old is not None)


def test_legacy_policy_round_trip_and_unknown_byte_history(system,tmp_path):
    old={'enabled':True,'limits':{'chat_messages':2,'export_jobs':1,'storage_bytes':0}}
    assert rules.policy(copy.deepcopy(old))==old
    assert 'storage_scope' not in rules.policy(old) and not rules.metered(old,'export_bytes')
    state=configure(system,tmp_path,scope=None,storage=0,byte_metric=False)
    data=b'\x89PNG\r\n\x1a\n'+b'legacy-registration'
    # A physically present legacy asset is not attributed until explicit upload.
    name=hashlib.sha256(data).hexdigest()+'.png'
    state['artifacts'].write(name,data)
    assert snapshot(system,state)['storage_inventory']['public_media']==0
    upload(state,payload(state,data))
    value=snapshot(system,state)
    assert value['metrics']['storage_bytes']['storage_scope']=='chat_files-v1'
    assert value['metrics']['storage_bytes']['used']==0
    assert value['storage_inventory']['public_media']==len(data)
    assert value['metrics']['export_bytes']['used'] is None
    assert value['metrics']['export_bytes']['reserved'] is None
    assert value['metrics']['export_bytes']['committed'] is None
    assert value['metrics']['export_bytes']['history_coverage']=='not_metered_unknown_history'


def test_media_exact_replay_dedup_site_binding_and_conflicts(system,tmp_path):
    data=b'\x89PNG\r\n\x1a\n'+b'a'*24
    state=configure(system,tmp_path,storage=len(data))
    body=payload(state,data);first=upload(state,body)
    assert upload(state,body)==first
    second_site=add_site(state)
    reused=upload(state,payload(state,data,site_id=second_site))
    assert reused['url']==first['url'] and reused['storage']['logical_added_bytes']==0
    assert snapshot(system,state)['metrics']['storage_bytes']['used']==len(data)
    other_tid=system[2].post('/api/account/tenants',json={'name':'Other logical owner','request_key':uuid4().hex}).json()['id']
    other={**state,'tenant_id':other_tid,'base':'/api/account/tenants/'+other_tid}
    other['site_id']=add_site(other)
    separately_registered=upload(other,payload(other,data))
    assert separately_registered['url']==first['url']
    assert separately_registered['storage']['logical_added_bytes']==len(data)
    assert snapshot(system,other)['storage_inventory']['public_media']==len(data)
    with pytest.raises(DomainError,match='MEDIA_IDEMPOTENCY_CONFLICT'):
        upload(state,{**body,'base64':base64.b64encode(data+b'x').decode()})
    with pytest.raises(DomainError,match='MEDIA_SCOPE_CHANGED'):
        upload(state,{**body,'tenant_id':'wrong-explicit-tenant'})
    with pytest.raises(DomainError,match='MEDIA_SCOPE_AND_KEY_REQUIRED'):
        upload(state,{'base64':body['base64']})
    scope=system[2].get('/api/admin/sites/'+state['site_id']+'/media-scope')
    assert scope.is_success and scope.json()['tenant_id']==state['tenant_id']
    assert system[3].get('/api/admin/sites/'+state['site_id']+'/media-scope').status_code==403


def test_concurrent_media_capacity_and_failed_file_write_are_atomic(system,tmp_path):
    state=configure(system,tmp_path,storage=32)
    def attempt(letter):
        try:return upload(state,payload(state,b'\x89PNG\r\n\x1a\n'+letter*24))
        except DomainError as error:return error.code
    with ThreadPoolExecutor(2) as pool:result=list(pool.map(attempt,[b'a',b'b']))
    assert sum(isinstance(row,dict) for row in result)==1
    assert 'TENANT_USAGE_STORAGE_BYTES_EXCEEDED' in result
    with state['app'].state.engine.begin() as tx:
        assert len(list(tx.execute(select(media).where(media.c.tenant_id==state['tenant_id']))))==1
        assert len(list(tx.execute(select(media_receipts).where(media_receipts.c.tenant_id==state['tenant_id']))))==1


def test_file_storage_failure_rolls_back_registration_and_can_retry(system,tmp_path):
    state=configure(system,tmp_path)
    class Broken:
        def write(self,*_args):raise OSError('synthetic write failure')
    body=payload(state,b'\x89PNG\r\n\x1a\n'+b'retry')
    with pytest.raises(OSError):upload(state,body,Broken())
    assert snapshot(system,state)['storage_inventory']['public_media']==0
    result=upload(state,body)
    assert result['storage']['logical_added_bytes']==result['bytes']


def test_export_rejects_exact_size_before_publish_and_releases_job(system,tmp_path,monkeypatch,quota_store):
    state=configure(system,tmp_path,export_bytes=1)
    request_export(state);job=exports.claim(state['app'].state.engine)
    artifacts=quota_store(tmp_path/'private-exports')
    published=[]
    monkeypatch.setattr(artifacts,'publish',lambda name:published.append(name))
    try:assert not exports.build(state['app'].state.engine,artifacts,job,heartbeat=False)
    finally:artifacts.close()
    assert published==[]
    value=snapshot(system,state)
    assert value['metrics']['export_jobs']['used']==0 and value['metrics']['export_bytes']['used']==0
    assert value['storage_inventory']['export_reservations']==0
    with state['app'].state.engine.begin() as tx:
        saved=persistence.tenant_audit_exports.get(tx,job['id'])
        assert saved['state']=='failed' and saved['error']=='TENANT_USAGE_EXPORT_BYTES_EXCEEDED'
        assert saved['artifact'] is None


def test_publication_failure_release_retry_and_successful_byte_receipt(system,tmp_path,monkeypatch,quota_store):
    state=configure(system,tmp_path)
    requested=request_export(state);job=exports.claim(state['app'].state.engine)
    artifacts=quota_store(tmp_path/'private-exports');publish=artifacts.publish
    def fail(_name):raise OSError('synthetic publish failure')
    monkeypatch.setattr(artifacts,'publish',fail)
    try:
        assert not exports.build(state['app'].state.engine,artifacts,job,heartbeat=False)
        value=snapshot(system,state)
        assert value['storage_inventory']['audit_exports']==value['storage_inventory']['export_reservations']==0
        assert value['metrics']['export_bytes']['used']==0
        assert any(row['metric']=='export_bytes' and row['state']=='released' for row in value['history'])
        with state['app'].state.engine.begin() as tx:
            exports.change(tx,state['actor'],state['tenant_id'],requested['id'],'retry')
        monkeypatch.setattr(artifacts,'publish',publish)
        second=exports.claim(state['app'].state.engine)
        assert exports.build(state['app'].state.engine,artifacts,second,heartbeat=False)
        with state['app'].state.engine.begin() as tx:
            result=exports.status(tx,state['actor'],state['tenant_id'],requested['id'])
        value=snapshot(system,state)
        assert value['metrics']['export_bytes']['used']==result['size_bytes']
        assert value['storage_inventory']['audit_exports']==result['size_bytes']
        assert value['storage_inventory']['export_reservations']==0
        assert result['byte_reservation']['state']=='published'
        assert len(result['byte_reservation']['receipt']['admission_history'])>=2
    finally:artifacts.close()


def test_expired_hold_preserves_artifact_then_releases_only_retained_bytes(system,tmp_path,quota_store):
    state=configure(system,tmp_path)
    request_export(state);job=exports.claim(state['app'].state.engine)
    artifacts=quota_store(tmp_path/'private-exports')
    try:
        assert exports.build(state['app'].state.engine,artifacts,job,heartbeat=False)
        used=snapshot(system,state)['metrics']['export_bytes']['used']
        hold(state,True)
        with state['app'].state.engine.begin() as tx:
            tx.execute(update(jobs).where(jobs.c.id==job['id']).values(expires_at='2000'))
        assert exports.cleanup(state['app'].state.engine,artifacts)==0
        with state['app'].state.engine.begin() as tx:
            result=exports.status(tx,state['actor'],state['tenant_id'],job['id'])
            assert result['state']=='expired' and result['retained_under_hold']
            with pytest.raises(DomainError,match='AUDIT_EXPORT_EXPIRED'):
                exports.download(tx,state['actor'],state['tenant_id'],job['id'],artifacts)
        held=snapshot(system,state)
        assert held['storage_inventory']['legal_hold'] is True
        assert held['storage_inventory']['audit_exports']==held['storage_inventory']['expired_export_bytes']==used
        assert held['metrics']['storage_bytes']['committed']==used
        assert held['metrics']['storage_bytes']['reserved']==0
        assert held['metrics']['export_bytes']['committed']==used
        assert held['metrics']['export_bytes']['reserved']==0
        hold(state,False)
        assert exports.cleanup(state['app'].state.engine,artifacts)==1
        value=snapshot(system,state)
        assert value['storage_inventory']['legal_hold'] is False
        assert value['storage_inventory']['audit_exports']==value['storage_inventory']['expired_export_bytes']==0
        assert value['metrics']['storage_bytes']['committed']==0
        assert value['metrics']['export_bytes']['used']==used
    finally:artifacts.close()


def test_expired_held_unpublished_job_releases_reservations_without_invented_file(system,tmp_path,quota_store):
    state=configure(system,tmp_path)
    request_export(state);job=exports.claim(state['app'].state.engine)
    with state['app'].state.engine.begin() as tx:
        exports.lock_actor_tenant(tx,state['actor']['id'],state['tenant_id'])
        persistence.tenant_audit_exports.get(tx,job['id'],lock=True)
        usage.reserve_export_bytes(tx,state['tenant_id'],job['id'],64)
    hold(state,True)
    with state['app'].state.engine.begin() as tx:
        tx.execute(update(jobs).where(jobs.c.id==job['id']).values(expires_at='2000'))
    artifacts=quota_store(tmp_path/'private-exports')
    try:assert exports.cleanup(state['app'].state.engine,artifacts)==0
    finally:artifacts.close()
    value=snapshot(system,state)
    assert value['storage_inventory']['export_reservations']==value['storage_inventory']['audit_exports']==0
    assert value['metrics']['export_bytes']['used']==value['metrics']['export_jobs']['used']==0


def test_cancel_releases_exact_staged_bytes_and_retry_can_reserve_new_size(system,tmp_path):
    state=configure(system,tmp_path,storage=100,export_bytes=100)
    request_export(state);job=exports.claim(state['app'].state.engine)
    with state['app'].state.engine.begin() as tx:
        exports.lock_actor_tenant(tx,state['actor']['id'],state['tenant_id'])
        persistence.tenant_audit_exports.get(tx,job['id'],lock=True)
        usage.reserve_export_bytes(tx,state['tenant_id'],job['id'],60)
        usage.reserve_export_bytes(tx,state['tenant_id'],job['id'],60)
    staged=system[2].get(state['base']+'/usage?limit=1').json()
    assert staged['next_after'] and len(staged['history'])==1
    for key,amount in [('storage_bytes',60),('export_bytes',60),('export_jobs',1)]:
        metric=staged['metrics'][key]
        assert metric['used']==metric['reserved']==amount and metric['committed']==0
        assert metric['remaining']==metric['limit']-amount
    with state['app'].state.engine.begin() as tx:
        exports.change(tx,state['actor'],state['tenant_id'],job['id'],'cancel')
    value=snapshot(system,state)
    assert value['metrics']['export_bytes']['used']==value['storage_inventory']['export_reservations']==0
    for key in ('storage_bytes','export_bytes','export_jobs'):
        metric=value['metrics'][key]
        assert metric['reserved']==metric['committed']==0 and metric['remaining']==metric['limit']
    with state['app'].state.engine.begin() as tx:
        exports.change(tx,state['actor'],state['tenant_id'],job['id'],'retry')
    retried=exports.claim(state['app'].state.engine)
    with state['app'].state.engine.begin() as tx:
        exports.lock_actor_tenant(tx,state['actor']['id'],state['tenant_id'])
        persistence.tenant_audit_exports.get(tx,retried['id'],lock=True)
        receipt=usage.reserve_export_bytes(tx,state['tenant_id'],retried['id'],80)
    assert receipt['bytes']==80 and len(receipt['admission_history'])==2
    assert snapshot(system,state)['metrics']['export_bytes']['used']==80


def test_snapshot_inventory_uses_stored_tenant_and_counts_expired_rows(system,tmp_path):
    from app.infrastructure.persistence.analytics_history_tables import snapshots
    state=configure(system,tmp_path,storage=100)
    data='{"label":"قبول"}';size=len(data.encode('utf-8'))
    def row(tid,sequence):
        return {'id':uuid4().hex+uuid4().hex,'owner_id':state['actor']['id'],'site_id':state['site_id'],
            'tenant_id':tid,'scope_hash':'a'*64,'title':'Synthetic','filters':{},'schema_version':1,
            'payload':data,'size_bytes':size,'sequence':sequence,'created_at':'2000','expires_at':'2001',
            'request_key':uuid4().hex,'request_hash':'b'*64}
    with state['app'].state.engine.begin() as tx:
        persistence.tenants.lock_owner(tx,state['tenant_id'])
        tx.execute(insert(snapshots).values(**row(state['tenant_id'],1)))
        tx.execute(insert(snapshots).values(**row(None,2)))
        usage.check_retained_capacity(tx,state['tenant_id'])
    value=snapshot(system,state)
    assert value['storage_inventory']['analytics_snapshots']==size
    assert value['storage_inventory']['expired_snapshot_bytes']==size
    assert value['metrics']['storage_bytes']['used']==size
    assert value['storage_inventory']['excluded_bytes'] is None


class QuotaTestStore:
    """Test-only files for byte accounting where private POSIX storage is unavailable."""
    def __init__(self, root):
        self.root = root
        root.mkdir()

    def create(self, job):
        name = job['id'] + '.' + job['lease_token'] + '.part'
        return name, (self.root / name).open('xb')

    def publish(self, name):
        final = name[:-5] + '.json'
        (self.root / name).rename(self.root / final)
        return final

    def cleanup(self, job):
        for path in self.root.glob(job['id'] + '.*'):
            path.unlink()

    def check_capacity(self):
        pass

    def close(self):
        pass


@pytest.fixture(params=['native', 'portable'] if os.name == 'posix' else ['portable'])
def quota_store(request, tmp_path):
    if request.param == 'native':
        return PrivateAuditArtifacts
    if os.name != 'posix':
        with pytest.raises(DomainError, match='AUDIT_EXPORT_POSIX_REQUIRED'):
            PrivateAuditArtifacts(tmp_path / 'private-exports')
    return QuotaTestStore


def test_public_media_link_publish_replay_and_collision(tmp_path):
    store = RegisteredPublicMedia(tmp_path)
    data = b'published'
    name = hashlib.sha256(data).hexdigest() + '.png'
    store._write_windows(name, data)
    store._write_windows(name, data)
    target = tmp_path / name
    target.write_bytes(b'collision')
    with pytest.raises(ValueError, match='MEDIA_CONTENT_MISMATCH'):
        store._write_windows(name, data)
    assert target.read_bytes() == b'collision'
    assert list(tmp_path.iterdir()) == [target]


def test_owner_caps_are_independent_of_plan_and_do_not_charge_dedup(system,tmp_path):
    state=configure(system,tmp_path,scope=None)
    owner=system[2]
    endpoint=state['base']+'/service-settings/policies/storage'
    values=dict(chat_files=0,public_media=32,audit_exports=0,analytics_snapshots=0)
    post=dict(revision=0,request_key='storage',values=values)
    assert owner.put(endpoint,json=dict(post,values=dict(values,chat_files=-1))).status_code==422
    owner.put(endpoint,json=post).raise_for_status()
    data=b'\x89PNG\r\n\x1a\n'+b'w'*24
    upload(state,payload(state,data))
    assert upload(state,payload(state,data))['storage']['tenant_deduplicated']
    with pytest.raises(DomainError,match='STORAGE_CATEGORY_LIMIT'):
        upload(state,payload(state,data+b'x'))
    assert snapshot(system,state)['category_limits']['categories']['public_media']['remaining']==0
    with pytest.raises(DomainError,match='STORAGE_CATEGORY_LIMIT'):
        with state['app'].state.engine.begin() as tx:
            usage.record(tx,state['tenant_id'],'storage_bytes','blocked',1)
    with pytest.raises(DomainError,match='STORAGE_CATEGORY_LIMIT'):
        with state['app'].state.engine.begin() as tx:
            usage.reserve_export_bytes(tx,state['tenant_id'],'blocked',1)
    owner.put(endpoint,json=dict(revision=1,request_key='off',values=None)).raise_for_status()
    assert snapshot(system,state)['category_limits'] is None


def test_retention_frozen_at_request_expiry_hold_cleanup(system,tmp_path,quota_store,monkeypatch):
    state=configure(system,tmp_path)
    owner=system[2]
    endpoint=state['base']+'/service-settings/policies/retention_classes'
    values=dict(chat_days=5,media_days=60,support_days=10,export_days=3)
    owner.put(endpoint,json=dict(revision=0,request_key='keep',values=values)).raise_for_status()
    preview=owner.get(state['base']+'/closure/retention-preview').json()
    assert preview['retention_classes']['values']==values
    assert owner.post(state['base']+'/closure',json=dict(revision=0,retention_days=59)).status_code==409
    engine=state['app'].state.engine
    request_export(state)
    owner.put(endpoint,json=dict(revision=1,request_key='clear',values=None)).raise_for_status()
    job=exports.claim(engine)
    artifacts=quota_store(tmp_path/'private')
    try:
        assert exports.build(engine,artifacts,job,heartbeat=False)
        monkeypatch.setattr(exports,'now',lambda:job['expires_at'])
        assert exports.cleanup(engine,artifacts)==0
        with engine.begin() as tx:
            result=exports.status(tx,state['actor'],state['tenant_id'],job['id'])
            assert result['policy_revision']==1 and result['preserve_until']>job['expires_at']
            assert result['state']=='expired' and result['retained_artifact']
            with pytest.raises(DomainError,match='AUDIT_EXPORT_EXPIRED'):
                exports.download(tx,state['actor'],state['tenant_id'],job['id'],artifacts)
        hold(state,True)
        monkeypatch.setattr(exports,'now',lambda:result['preserve_until'])
        assert exports.cleanup(engine,artifacts)==0
        hold(state,False)
        assert exports.cleanup(engine,artifacts)==1
        assert exports.cleanup(engine,artifacts)==0
    finally:
        artifacts.close()
