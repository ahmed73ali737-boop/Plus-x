from uuid import uuid4
import os
import pytest
from test_tenant_ownership import app as base_app
from tests.test_tenant_support import actors, space, join
from tests.test_tenant_chat import room

pytestmark = pytest.mark.skipif(os.name != 'posix', reason='POSIX permission bits')


@pytest.fixture
def app(base_app,tmp_path):
    from app.api.tenant_chat_file_routes import install_tenant_chat_file_routes
    from app.application.auth_service import identify_request
    from app.application.ports import persistence
    from app.infrastructure.persistence.tenant_chat_file_repository import SqlTenantChatFiles
    from app.infrastructure.persistence.tenant_chat_file_tables import files
    from app.infrastructure.tenant_chat_artifacts import PrivateChatArtifacts, validate_payload
    import app.infrastructure.tenant_chat_artifacts as storage
    files.create(base_app.state.engine,checkfirst=True)
    persistence.install(tenant_chat_files=SqlTenantChatFiles())
    install_tenant_chat_file_routes(base_app,base_app.state.engine,identify_request,lambda:PrivateChatArtifacts(tmp_path/'chat-files'),lambda data,mime:storage.validate_payload(data,mime))
    # Static fallback must remain last, just as in the production composition root.
    routes=base_app.router.routes
    added=routes[-4:]
    del routes[-4:]
    routes[0:0]=added
    return base_app


def test_files_are_private_and_search_is_literal(actors, app):
    (_, _),(owner,oid),(member,mid),(peer,pid)=actors
    base=space(owner)
    join(owner,member,base)
    join(owner,peer,base)
    path=room(owner,base,[mid])
    sent=member.post(path+'/messages',json={'body':'literal 50%_ text','request_key':uuid4().hex}).json()
    upload=path+'/messages/'+sent['id']+'/files'
    params={'filename':'ملاحظات.txt','media_type':'text/plain','request_key':uuid4().hex}
    result=member.post(upload,params=params,content=b'private text')
    assert result.status_code==200,result.text
    assert member.post(upload,params=params,content=b'private text').json()==result.json()
    assert member.post(upload,params=params,content=b'changed').status_code==409
    url=path+'/files/'+result.json()['id']
    response=member.get(url)
    assert response.content==b'private text'
    assert 'no-store' in response.headers['cache-control']
    assert response.headers['x-content-type-options']=='nosniff'
    assert response.headers['content-disposition'].startswith('attachment;')
    assert owner.get(url).status_code==404
    assert peer.get(url).status_code==404
    assert member.get(path+'/search',params={'q':'%_'}).json()['messages'][0]['id']==sent['id']
    assert member.get(path+'/search',params={'q':'missing'}).json()['messages']==[]
    assert owner.get(path+'/search',params={'q':'text'}).status_code==404
    owner.delete(base+'/members/'+mid).raise_for_status()
    join(owner,member,base)
    assert member.get(url).status_code==404
    owner.put(path+'/participants/'+mid).raise_for_status()
    assert member.get(url).status_code==200
    owner.post(base+'/lifecycle',json={'state':'suspended','revision':1}).raise_for_status()
    assert member.get(url).status_code==403
    assert member.get(path+'/search',params={'q':'text'}).status_code==403


def test_payload_limits_author_binding_and_search_paging(actors,app):
    (_, _),(owner,oid),(member,mid),_=actors
    base=space(owner);join(owner,member,base)
    path=room(owner,base,[oid,mid]);other=room(owner,base,[oid])
    sent=owner.post(path+'/messages',json={'body':'find 100%_ \\ value','request_key':uuid4().hex}).json()
    owner.post(path+'/messages',json={'body':'find another','request_key':uuid4().hex}).raise_for_status()
    upload=path+'/messages/'+sent['id']+'/files'
    params={'filename':'safe.txt','media_type':'text/plain','request_key':uuid4().hex}
    assert member.post(upload,params=params,content=b'secret').status_code==404
    assert owner.post(other+'/messages/'+sent['id']+'/files',params=params,content=b'secret').status_code==404
    for filename,mime,payload in [('bad.html','text/html',b'<script>'),('../safe.txt','text/plain',b'x'),('bad.png','image/png',b'not a png'),('bad.txt','text/plain',b'\x00'),('bad.txt','text/plain',b'\xff'),('empty.txt','text/plain',b'')]:
        assert owner.post(upload,params={**params,'filename':filename,'media_type':mime},content=payload).status_code==422
    assert owner.post(upload,params=params,content=iter([b'x'*1048576,b'x'*1048577])).status_code==422
    assert owner.post(upload,params=params,content=b'x',headers={'X-CSRF':'wrong'}).status_code==403
    for i in range(5):
        result=owner.post(upload,params={**params,'request_key':uuid4().hex},content=b'ok')
        assert result.status_code==200,result.text
    assert owner.post(upload,params={**params,'request_key':uuid4().hex},content=b'ok').status_code==409
    first=owner.get(path+'/search',params={'q':'find','limit':1}).json()
    assert first['has_more'] and first['next_cursor']==1
    second=owner.get(path+'/search',params={'q':'find','limit':1,'after':first['next_cursor']}).json()
    assert not second['has_more'] and second['messages'][0]['sequence']==2
    assert len(owner.get(path+'/search',params={'q':'%_ \\'}).json()['messages'])==1
    assert owner.get(path+'/search',params={'q':'x'*201}).status_code==422
    assert owner.get(path+'/search',params={'q':'find','after':99}).status_code==422
    page=owner.get(path+'/files',params={'limit':2}).json()
    assert len(page['files'])==2 and page['has_more']
    assert len(owner.get(path+'/files',params={'limit':10,'after':page['next_cursor']}).json()['files'])==3


def test_storage_refuses_symlinks_tampering_and_bounds(tmp_path):
    import hashlib
    from app.infrastructure.tenant_chat_artifacts import PrivateChatArtifacts, validate_payload
    from app.domain.errors import Unavailable
    target=tmp_path/'target';target.mkdir(mode=0o700)
    link=tmp_path/'link';link.symlink_to(target,target_is_directory=True)
    with pytest.raises(OSError): PrivateChatArtifacts(link)
    store=PrivateChatArtifacts(target)
    try:
        name=store.write(b'private')
        row={'storage_key':name,'size':7,'sha256':hashlib.sha256(b'private').hexdigest()}
        assert store.read(row)==b'private'
        (target/name).write_bytes(b'changed')
        with pytest.raises(Unavailable): store.read(row)
        (target/name).unlink();(target/name).symlink_to(tmp_path/'missing')
        with pytest.raises(Unavailable): store.read(row)
        with pytest.raises(Unavailable): store.read({**row,'storage_key':'../outside'})
    finally: store.close()


def test_upload_rechecks_after_payload_and_retry_does_not_write_twice(actors,app,tmp_path,monkeypatch):
    import app.infrastructure.tenant_chat_artifacts as routes
    (_, _),(owner,oid),(member,mid),_=actors
    base=space(owner);join(owner,member,base);path=room(owner,base,[mid])
    mid_record=member.post(path+'/messages',json={'body':'attachment','request_key':uuid4().hex}).json()['id']
    upload=path+'/messages/'+mid_record+'/files'
    params={'filename':'safe.txt','media_type':'text/plain','request_key':uuid4().hex}
    first=member.post(upload,params=params,content=b'private')
    assert first.is_success
    assert member.post(upload,params=params,content=b'private').json()==first.json()
    assert len(list((tmp_path/'chat-files').iterdir()))==1
    validate=routes.validate_payload
    def revoke(data,mime):
        validate(data,mime)
        owner.delete(path+'/participants/'+mid).raise_for_status()
    monkeypatch.setattr(routes,'validate_payload',revoke)
    assert member.post(upload,params={**params,'request_key':uuid4().hex},content=b'private').status_code==404
    assert len(list((tmp_path/'chat-files').iterdir()))==1


def test_private_orphans_are_bounded_and_never_removed(actors,app,tmp_path,monkeypatch):
    from app.application.ports import persistence
    from app.domain.errors import Unavailable
    import app.infrastructure.tenant_chat_artifacts as storage
    (_, _),(owner,oid),_,_=actors
    path=room(owner,space(owner),[oid])
    message=owner.post(path+'/messages',json={'body':'file','request_key':uuid4().hex}).json()['id']
    url=path+'/messages/'+message+'/files'
    params={'filename':'safe.txt','media_type':'text/plain','request_key':uuid4().hex}
    original=persistence.tenant_chat_files.add
    def failed(tx,row): raise Unavailable('DB_WRITE_FAILED')
    monkeypatch.setattr(persistence.tenant_chat_files,'add',failed)
    assert owner.post(url,params=params,content=b'private').status_code==503
    orphan=list((tmp_path/'chat-files').iterdir())
    assert len(orphan)==1 and orphan[0].read_bytes()==b'private'
    monkeypatch.setattr(persistence.tenant_chat_files,'add',original)
    assert owner.post(url,params=params,content=b'private').is_success
    assert orphan[0].read_bytes()==b'private'
    store=storage.PrivateChatArtifacts(tmp_path/'chat-files')
    try:
        monkeypatch.setattr(storage.os,'listdir',lambda fd:['orphan']*10000)
        with pytest.raises(Unavailable,match='CHAT_STORAGE_QUOTA'): store.write(b'x')
    finally: store.close()


def test_valid_images_and_cross_tenant_file_paths(actors,app):
    import io
    from PIL import Image
    (other,_),(owner,oid),(member,mid),_=actors
    base=space(owner);foreign=space(other);join(owner,member,base)
    path=room(owner,base,[oid,mid])
    foreign_path=foreign+'/chat/rooms/'+path.rsplit('/',1)[1]
    mid_record=owner.post(path+'/messages',json={'body':'image','request_key':uuid4().hex}).json()['id']
    for fmt,mime,ext in [('PNG','image/png','png'),('JPEG','image/jpeg','jpg')]:
        output=io.BytesIO();Image.new('RGB',(2,2),'blue').save(output,format=fmt)
        response=owner.post(path+'/messages/'+mid_record+'/files',params={'filename':'image.'+ext,'media_type':mime,'request_key':uuid4().hex},content=output.getvalue())
        assert response.is_success,response.text
        ident=response.json()['id']
        assert member.get(path+'/files/'+ident).content==output.getvalue()
        assert other.get(foreign_path+'/files/'+ident).status_code==404
        assert owner.get(foreign_path+'/files/'+ident).status_code==404


def test_archived_event_keeps_private_file_without_allowing_new_upload(actors,app):
    from sqlalchemy import insert
    from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships
    (_, _),(owner,oid),(member,mid),_=actors
    base=space(owner)
    join(owner,member,base)
    with app.state.engine.begin() as tx:
        tx.execute(insert(resource_ownerships).values(tenant_id=base.split('/')[-1],kind='event',resource_id='event-demo'))
    rooms=base+'/chat/rooms'
    rid=owner.post(rooms,json=dict(name='Archive',participant_ids=[oid,mid],event_id='event-demo',request_key=uuid4().hex)).json()['id']
    path=rooms+'/'+rid
    sent=member.post(path+'/messages',json=dict(body='before',request_key=uuid4().hex)).json()
    upload=path+'/messages/'+sent['id']+'/files'
    params={'filename':'before.txt','media_type':'text/plain','request_key':uuid4().hex}
    original=member.post(upload,params=params,content=b'private text')
    original.raise_for_status()
    owner.put(path+'/archive',json=dict(revision=0,archived=True)).raise_for_status()
    assert member.post(upload,params=params,content=b'private text').json()==original.json()
    assert member.get(path+'/files/'+original.json()['id']).content==b'private text'
    assert member.post(upload,params={**params,'request_key':uuid4().hex},content=b'another').status_code==409
    assert len(member.get(path+'/files').json()['files'])==1


def test_daily_download_limit_race_and_private_browser_confirmation(actors,app,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from hashlib import sha256
    from datetime import timedelta
    from app.application import tenant_billing
    from app.domain.tenant_billing import instant
    (_, _),(owner,_),(member,mid),(peer,_)=actors
    base=space(owner)
    join(owner,member,base)
    join(owner,peer,base)
    path=room(owner,base,[mid])
    sent=member.post(path+'/messages',json=dict(body='download',request_key=uuid4().hex)).json()
    content=b'private text'
    upload=path+'/messages/'+sent['id']+'/files'
    params=dict(filename='file.txt',media_type='text/plain',request_key=uuid4().hex)
    file_id=member.post(upload,params=params,content=content).json()['id']
    url=path+'/files/'+file_id
    policy=base+'/service-settings/policies/download'
    cmd=dict(request_key='limit',revision=0,values={'daily_bytes':len(content)})
    assert member.put(policy,json=cmd).status_code==403
    owner.put(policy,json=cmd).raise_for_status()
    with ThreadPoolExecutor(2) as pool:
        responses=list(pool.map(lambda _:member.get(url,headers={'X-PX-Receipt':'v1'}),range(2)))
    assert sorted(r.status_code for r in responses)==[200,409]
    ok=next(r for r in responses if r.status_code==200)
    assert ok.content==content
    ident=ok.headers['X-PX-Receipt']
    confirm=base+'/usage/downloads/'+ident+'/confirm'
    digest=dict(digest=sha256(ident.encode()+content).hexdigest())
    assert peer.post(confirm,json=digest).status_code==409
    assert member.post(confirm,json=digest,headers={'X-CSRF':'wrong'}).status_code==403
    assert member.post(confirm,json=dict(digest=sha256(content).hexdigest())).status_code==409
    with ThreadPoolExecutor(2) as pool:
        result=list(pool.map(lambda _:member.post(confirm,json=digest).json(),range(2)))
    assert sorted(x['replayed'] for x in result)==[False,True]
    status=owner.get(base+'/usage').json()
    assert status['download_limit']['remaining']==0
    summary=status['downloads_today'][0]
    assert summary['confirmed_bytes']==len(content) and summary['confirmed']==summary['requests']==1
    current=instant(tenant_billing.now())
    monkeypatch.setattr(tenant_billing,'now',lambda:(current+timedelta(days=1)).isoformat())
    assert member.post(confirm,json=digest).status_code==409
    again=member.get(url)
    assert again.content==content and 'X-PX-Receipt' not in again.headers
    assert owner.get(base+'/usage').json()['downloads_today'][0]['confirmed']==0
    owner.put(policy,json=dict(request_key='reset',revision=1,values=None)).raise_for_status()
    assert member.get(url).content==content
