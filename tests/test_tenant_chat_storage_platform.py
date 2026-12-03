"""Unsupported platforms fail closed; room search remains independent of storage."""
from types import SimpleNamespace
from uuid import uuid4
from test_tenant_ownership import app
from tests.test_tenant_support import actors, space
from tests.test_tenant_chat import room


def test_unsupported_private_storage_refuses_upload_but_preserves_search(actors,app,monkeypatch):
    import app.infrastructure.tenant_chat_artifacts as storage
    (_, _),(owner,uid),_,_=actors
    path=room(owner,space(owner),[uid])
    sent=owner.post(path+'/messages',json={'body':'search still works','request_key':uuid4().hex}).json()
    monkeypatch.setattr(storage,'os',SimpleNamespace(name='nt'))
    response=owner.post(path+'/messages/'+sent['id']+'/files',params={
        'filename':'private.txt','media_type':'text/plain','request_key':uuid4().hex},content=b'private')
    assert response.status_code==503 and response.json()['detail']=='CHAT_FILES_POSIX_REQUIRED'
    assert owner.get(path+'/search',params={'q':'still works'}).json()['messages'][0]['id']==sent['id']
    assert owner.get(path+'/files').json()['files']==[]
