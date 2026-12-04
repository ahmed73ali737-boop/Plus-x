from uuid import uuid4
from test_tenant_support import app, actors, space, join


def create(client,path,key=None):
    body={'kind':'request','subject':'Private subject','body':'Private message','request_key':key or uuid4().hex}
    r=client.post(path+'/support',json=body);assert r.is_success,r.text
    return r.json()['id'],body


def test_notifications_follow_business_transactions_and_scope(actors):
    (foreign,_),(owner,oid),(member,mid),_=actors
    base=space(owner);join(owner,member,base)
    ticket,body=create(member,base)
    endpoint=base+'/notifications'
    listed=owner.get(endpoint)
    assert listed.status_code==200,listed.text
    view=listed.json();assert len(view['notifications'])==1
    row=view['notifications'][0];assert row['kind']=='support_created' and row['target_id']==ticket
    assert 'Private' not in listed.text
    assert member.post(base+'/support',json=body).is_success
    assert owner.get(endpoint).json()['unread_count']==1
    assert foreign.get(endpoint).status_code in (403,404)
    assert member.patch(endpoint+'/'+row['id'],json={'read':True}).status_code==404
    assert owner.patch(endpoint+'/'+row['id'],json={'read':True}).is_success
    assert owner.get(endpoint).json()['unread_count']==0
    reply={'body':'Do not expose this body','request_key':uuid4().hex}
    assert owner.post(base+'/support/'+ticket+'/messages',json=reply).is_success
    assert owner.post(base+'/support/'+ticket+'/messages',json=reply).is_success
    assert member.get(endpoint).json()['unread_count']==1


def test_preferences_cutoff_and_authority_revocation(actors):
    _,(owner,_),(member,mid),(agent,aid)=actors
    base=space(owner)
    for who in (member,agent):join(owner,who,base)
    endpoint=base+'/notifications'
    pref=endpoint+'/preferences/support'
    assert owner.put(pref,json={'enabled':False,'revision':0},headers={'X-CSRF':'bad'}).status_code==403
    assert owner.put(pref,json={'enabled':False,'revision':0}).is_success
    ticket,_=create(member,base)
    assert owner.get(endpoint).json()['notifications']==[]
    assert owner.put(pref,json={'enabled':True,'revision':0}).status_code==409
    assert owner.put(pref,json={'enabled':True,'revision':1}).is_success
    assert owner.put(pref,json={'enabled':True,'revision':1}).is_success
    t=base+'/support/'+ticket
    assert owner.patch(t,json={'revision':1,'assignee_id':aid}).is_success
    old=agent.get(endpoint).json()['notifications'][0]['id']
    cutoff=member.get(endpoint).json()['snapshot_sequence']
    assert owner.post(t+'/messages',json={'body':'later','request_key':uuid4().hex}).is_success
    marked=member.post(endpoint+'/read',json={'through_sequence':cutoff,'category':'all'})
    assert marked.is_success and marked.json()['updated']==1
    assert member.get(endpoint).json()['unread_count']==1
    assert member.post(endpoint+'/read',json={'through_sequence':2147483647,'category':'all'}).status_code==422
    assert owner.patch(t,json={'revision':2,'assignee_id':None}).is_success
    assert agent.get(endpoint).json()['notifications']==[]
    assert owner.patch(t,json={'revision':3,'assignee_id':aid}).is_success
    assert agent.patch(endpoint+'/'+old,json={'read':True}).status_code==404
    assert owner.delete(base+'/members/'+aid).is_success
    join(owner,agent,base)
    assert agent.get(endpoint).json()['notifications']==[]
    assert owner.patch(t,json={'revision':4,'assignee_id':aid}).is_success
    assert len(agent.get(endpoint).json()['notifications'])==1


def test_notification_failure_rolls_back_business_and_retry(actors,monkeypatch):
    import pytest
    from app.application.ports import persistence
    _,(owner,_),(member,_),_=actors
    base=space(owner);join(owner,member,base)
    original=persistence.tenant_notifications.emit
    def broken(*args,**kwargs):
        original(*args,**kwargs)
        raise RuntimeError('inbox rollback')
    with monkeypatch.context() as patch:
        patch.setattr(persistence.tenant_notifications,'emit',broken)
        with pytest.raises(RuntimeError,match='inbox rollback'):create(member,base,'rollback-key-0000000000')
    assert owner.get(base+'/support').json()['tickets']==[]
    assert owner.get(base+'/notifications').json()['notifications']==[]
    create(member,base,'rollback-key-0000000000')
    assert owner.get(base+'/notifications').json()['unread_count']==1


def test_concurrent_event_replay_and_read_bound(actors):
    from concurrent.futures import ThreadPoolExecutor
    _,(owner,_),(member,_),_=actors
    base=space(owner);join(owner,member,base)
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:create(member,base,'same-event-0000000000'),range(2)))
    assert results[0][0]==results[1][0]
    for _ in range(101):create(member,base)
    endpoint=base+'/notifications'
    first=owner.get(endpoint+'?limit=100').json()
    assert len(first['notifications'])==100 and first['has_more']
    second=owner.get(endpoint+'?before='+str(first['next_cursor'])).json()
    assert len(second['notifications'])==2
    assert not set(r['id'] for r in first['notifications'])&set(r['id'] for r in second['notifications'])
    assert owner.post(endpoint+'/read',json={'through_sequence':first['snapshot_sequence'],'category':'all'}).json()['updated']==100
    assert owner.get(endpoint).json()['unread_count']==2


def test_owner_roundtrip_never_revives_old_support_notifications(actors):
    _,(owner,_),(member,mid),(agent,aid)=actors
    base=space(owner)
    for who in (member,agent):join(owner,who,base)
    create(member,base)
    endpoint=base+'/notifications'
    old=owner.get(endpoint).json()['notifications'][0]['id']
    oid=owner.get('/api/auth/me').json()['user']['id']
    for source,target,uid in ((owner,agent,aid),(agent,owner,oid)):
        offer=source.post(base+'/ownership-transfers',json={'target_user_id':uid,'request_key':uuid4().hex})
        assert offer.is_success,offer.text
        assert target.post(base+'/ownership-transfers/'+offer.json()['transfer']['id']+'/accept').is_success
    create(member,base)
    current=owner.get(endpoint).json()['notifications']
    assert len(current)==1 and current[0]['id']!=old
    assert owner.patch(endpoint+'/'+old,json={'read':True}).status_code==404
