from uuid import uuid4
from test_tenant_ownership import app, setup_space
from fastapi.testclient import TestClient


def test_faq_draft_publication_and_private_audience(app):
    owner,_,member,_,_,_,path,_=setup_space(app)
    base=path+'/faqs'; tid=path.rsplit('/',1)[1]
    assert owner.get(base+'/manage').status_code==200
    assert member.get(base+'/manage').status_code==403
    items=[{'id':'private','question':'Private question','answer':'Private answer','category':'Support','audience':'members'},
           {'id':'public','question':'Public question','answer':'<script>literal only</script>','category':'General','audience':'public'}]
    body={'revision':0,'request_key':uuid4().hex,'items':items}
    assert owner.put(base+'/draft',json=body).status_code==200
    assert member.get(base).json()['items']==[]
    anonymous=TestClient(app)
    public='/api/public/faqs?tenant_id='+tid
    assert anonymous.get(public).json()['items']==[]
    assert owner.post(base+'/publish',json={'revision':1,'request_key':uuid4().hex}).status_code==200
    assert len(member.get(base).json()['items'])==2
    assert [x['id'] for x in anonymous.get(public).json()['items']]==['public']
    assert member.get(base+'?q=private').json()['items'][0]['id']=='private'
    assert anonymous.get(public+'&q=private').json()['items']==[]
    assert owner.put(base+'/draft',json={**body,'request_key':uuid4().hex}).status_code==409
    # A fresh draft never changes the published snapshot.
    assert owner.put(base+'/draft',json={**body,'revision':2,'request_key':uuid4().hex,'items':[]}).status_code==200
    assert len(member.get(base).json()['items'])==2
    assert owner.post(path+'/lifecycle',json={'state':'suspended','revision':1,'request_key':uuid4().hex}).status_code==200
    assert anonymous.get(public).json()['items']==[]
    assert owner.put(base+'/draft',json={**body,'revision':3,'request_key':uuid4().hex}).status_code==403


def test_platform_faq_and_replay_are_explicit(app):
    owner,_,member,_,_,_,path,_=setup_space(app)
    base='/api/admin/faqs'
    item={'id':'a','question':'Platform help','answer':'Answer','category':'','audience':'public'}
    body={'revision':0,'request_key':uuid4().hex,'items':[item]}
    assert member.get(base).status_code==403
    assert member.put(base+'/draft',json=body).status_code==403
    assert owner.put(base+'/draft',json=body).status_code==200
    assert owner.put(base+'/draft',json=body).json()['replayed']
    assert owner.put(base+'/draft',json={**body,'items':[]}).status_code==409
    publish={'revision':1,'request_key':uuid4().hex}
    assert owner.post(base+'/publish',json=publish).status_code==200
    assert owner.post(base+'/publish',json=publish).json()['applied_revision']==2
    assert TestClient(app).get('/api/public/faqs').json()['items']==[item]
    assert owner.get(path+'/faqs').json()['items']==[]
    newer={**body,'revision':2,'request_key':uuid4().hex,'items':[]}
    assert owner.put(base+'/draft',json=newer).status_code==200
    replay=owner.put(base+'/draft',json=body).json()
    assert replay['revision']==3 and replay['applied_revision']==1 and replay['draft']==[]


def test_faq_bounds_and_concurrent_drafts(app):
    from concurrent.futures import ThreadPoolExecutor
    owner,_,member,_,_,_,path,_=setup_space(app)
    base=path+'/faqs'
    item={'id':'a','question':'Q','answer':'A','category':'','audience':'members'}
    body={'revision':0,'request_key':uuid4().hex,'items':[item]}
    for invalid in ([item,item],[{**item,'answer':''}],[{**item,'audience':'all'}],[{**item,'question':'x'*301}],[{**item,'id':'../x'}]):
        assert owner.put(base+'/draft',json={**body,'items':invalid}).status_code==422
    assert owner.get(base+'?q='+'x'*121).status_code==422
    assert member.put(base+'/draft',json=body).status_code==403
    with ThreadPoolExecutor(2) as pool:
        statuses=list(pool.map(lambda key:owner.put(base+'/draft',json={**body,'request_key':key}).status_code,[uuid4().hex,uuid4().hex]))
    assert sorted(statuses)==[200,409]
    assert owner.get(base+'/manage').json()['revision']==1
