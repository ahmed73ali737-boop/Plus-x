from uuid import uuid4
from test_tenant_ownership import app, setup_space


def test_closure_blocks_resume_and_writes_preserves_recovery(app):
    owner,oid,member,mid,other,xid,path,_=setup_space(app)
    payload={'revision':0,'retention_days':30}
    assert member.post(path+'/closure',json=payload).status_code==403
    first=owner.post(path+'/closure',json=payload)
    assert first.is_success,first.text
    closure=first.json()['closure']
    assert closure['closed_at'] and closure['retain_until'] and closure['revision']==1
    assert owner.post(path+'/closure',json=payload).json()==first.json()
    state=owner.get(path).json()['tenant']
    assert state['state']=='suspended'
    assert owner.post(path+'/lifecycle',json={'state':'active','revision':state['state_revision']}).status_code==409
    assert owner.post(path+'/invitations').status_code==403
    assert owner.get(path+'/audit').is_success
    assert owner.post(path+'/closure/reopen',json={'revision':1}).is_success
    assert owner.get(path).json()['closure']['closed_at'] is None
    state=owner.get(path).json()['tenant']
    assert state['state']=='suspended'
    assert owner.post(path+'/lifecycle',json={'state':'active','revision':state['state_revision']}).is_success
    assert owner.post(path+'/invitations').is_success


def test_retention_explicit_validated_and_hold_revision(app):
    owner,oid,member,mid,other,xid,path,_=setup_space(app)
    for days in (None,True,0,-1,36501,'30'):
        assert owner.post(path+'/closure',json={'revision':0,'retention_days':days}).status_code==422
    result=owner.post(path+'/closure',json={'revision':0,'retention_days':1}).json()['closure']
    assert owner.put(path+'/closure/hold',json={'revision':1,'enabled':True}).is_success
    assert owner.put(path+'/closure/hold',json={'revision':1,'enabled':False}).status_code==409
    summary=owner.get(path+'/closure').json()['closure']
    assert summary['legal_hold'] is True and summary['revision']==2
    assert not summary['destruction_authorized']
    assert member.put(path+'/closure/hold',json={'revision':2,'enabled':False}).status_code==403
