"""Event context narrows private conversations without automatic invitations."""
from uuid import uuid4

from sqlalchemy import insert, select, update

from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships as owned
from app.infrastructure.persistence.tables import audit, sites
from app.infrastructure.persistence.tenant_chat_tables import outbox
from tests.test_tenant_support import actors, app, join, space


def test_event_room_ownership_replay_and_access(actors, app):
    (other,_),(owner,oid),(member,mid),(peer,_)=actors
    base, foreign = space(owner), space(other)
    join(owner,member,base)
    join(owner,peer,base)
    tid=base.rsplit('/',1)[1]
    with app.state.engine.begin() as tx:
        event_id=tx.execute(select(sites.c.id).where(sites.c.kind=='event')).scalars().first()
        assert event_id
        tx.execute(insert(owned).values(tenant_id=tid,kind='event',resource_id=event_id))
    events=base+'/chat/events'
    rooms=base+'/chat/rooms'
    assert owner.get(events).json()['events'][0]['id']==event_id
    assert owner.get(events,params={'after':event_id}).json()['events']==[]
    assert member.get(events).status_code==403
    assert other.get(foreign+'/chat/events').json()['events']==[]
    body=dict(event_id=event_id,name='Briefing',participant_ids=[oid,mid],request_key=uuid4().hex)
    assert owner.post(rooms,json={**body,'event_id':None}).status_code==422
    assert owner.post(rooms,json={**body,'event_id':'unknown'}).status_code==404
    assert owner.get(rooms).json()['rooms']==[]
    created=owner.post(rooms,json=body)
    created.raise_for_status()
    assert owner.post(rooms,json=body).json()==created.json()
    assert owner.post(rooms,json={k:v for k,v in body.items() if k!='event_id'}).status_code==409
    path=rooms+'/'+created.json()['id']
    with app.state.engine.connect() as tx:
        entries=tx.execute(select(audit.c.details).where(audit.c.action=='tenant_chat_event_room_created')).scalars().all()
        assert entries==[{'tenant_id':tid,'event_id':event_id,'room_id':created.json()['id']}]
    assert owner.get(path+'/reports').is_success
    assert peer.get(path).status_code==404
    assert member.get(rooms).json()['rooms'][0]['event_id']==event_id
    assert member.get(path).json()['room']['event_id']==event_id
    owner.put(base+'/channels/email',json={'enabled':True,'provider_ref':'mail_primary'}).raise_for_status()
    msg=dict(body='internal',request_key=uuid4().hex)
    member.post(path+'/messages',json=msg).raise_for_status()
    assert owner.get(path).json()['messages'][0]['body']=='internal'
    owner.delete(path+'/participants/'+mid).raise_for_status()
    assert member.get(path).status_code==404
    with app.state.engine.begin() as tx:
        assert not tx.execute(select(outbox)).first()
        tx.execute(update(owned).where(owned.c.resource_id==event_id,owned.c.kind=='event')
                   .values(tenant_id=foreign.rsplit('/',1)[1]))
    assert owner.get(rooms).json()['rooms']==[]
    assert owner.post(rooms,json=body).status_code==404
    assert owner.get(path).status_code==404
    assert owner.get(path+'/search?q=internal').status_code==404
    assert owner.get(path+'/files').status_code==404
    assert owner.get(path+'/reports').status_code==404
    assert owner.post(path+'/messages',json=msg).status_code==404
    assert owner.put(path+'/participants/'+mid,json={}).status_code==404
    assert other.get(foreign+'/chat/rooms').json()['rooms']==[]
    with app.state.engine.begin() as tx:
        tx.execute(update(owned).where(owned.c.resource_id==event_id, owned.c.kind=='event')
                   .values(tenant_id=tid))
    returned = owner.get(path).json()['room']
    assert returned['archived'] and returned['archive_revision'] == 1
    assert owner.post(path+'/messages',json=dict(body='blocked',request_key=uuid4().hex)).status_code==409
    assert owner.put(path+'/archive',json={'archived':False,'revision':1}).is_success
    assert member.get(path).status_code == 404


def test_archive_replay_revision_roles_and_preserved_history(actors, app):
    from concurrent.futures import ThreadPoolExecutor
    (other,_),(owner,oid),(member,mid),(peer,pid)=actors
    base, foreign = space(owner), space(other)
    join(owner,member,base)
    join(owner,peer,base)
    tid=base.rsplit('/',1)[1]
    with app.state.engine.begin() as tx:
        tx.execute(insert(owned).values(tenant_id=tid,kind='event',resource_id='event-demo'))
    rooms=base+'/chat/rooms'
    def create(**kw):
        result=owner.post(rooms,json=dict(name='Event',request_key=uuid4().hex,**kw))
        result.raise_for_status()
        return rooms+'/'+result.json()['id']
    body={'archived':True,'revision':0}
    ordinary=create(participant_ids=[oid])
    assert owner.put(ordinary+'/archive',json=body).status_code==404
    private=create(participant_ids=[mid],event_id='event-demo')
    assert owner.put(private+'/archive',json=body).status_code==404
    path=create(participant_ids=[oid,mid],event_id='event-demo')
    url=path+'/archive'
    assert owner.get(path).json()['room']['archive_revision']==0
    assert member.put(url,json=body).status_code==403
    assert other.put(url.replace(base,foreign),json=body).status_code==404
    for change in [dict(revision=True),dict(archived=1),dict(other=1),dict(revision=-1)]:
        assert owner.put(url,json={**body,**change}).status_code==422
    message=dict(body='persisted',request_key=uuid4().hex)
    sent=member.post(path+'/messages',json=message).json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda _:owner.put(url,json=body),range(2)))
    for result in responses:
        result.raise_for_status()
        assert 'no-store' in result.headers['cache-control']
    assert responses[0].json()==responses[1].json()
    archived=responses[0].json()['room']
    assert archived['archived'] and archived['archive_revision']==1 and archived['archive_changed_at']
    assert archived in member.get(rooms).json()['rooms']
    assert member.get(rooms+'?archived=true&limit=1').json()==dict(rooms=[archived],has_more=False)
    assert member.get(rooms+'?archived=false').json()['rooms'][0]['id']==private.split('/')[-1]
    assert owner.get(rooms+'?archived=false').json()['rooms'][0]['id']==ordinary.split('/')[-1]
    assert peer.get(rooms+'?archived=true').json()['rooms']==[]
    assert member.get(path).json()['messages'][0]['body']=='persisted'
    assert member.post(path+'/messages',json=message).json()==sent
    assert member.post(path+'/messages',json={**message,'request_key':uuid4().hex}).status_code==409
    assert owner.put(path+'/participants/'+pid,json={}).status_code==409
    assert member.get(path+'/search?q=persisted').json()['messages'][0]['body']=='persisted'
    assert owner.delete(path+'/participants/'+mid).is_success
    assert member.get(path).status_code==404
    assert owner.put(url,json={'revision':0,'archived':False}).status_code==409
    reopened=owner.put(url,json={'revision':1,'archived':False}).json()['room']
    assert not reopened['archived'] and reopened['archive_revision']==2
    assert owner.put(url,json=body).status_code==409
    assert owner.post(path+'/messages',json=dict(body='next',request_key=uuid4().hex)).json()['sequence']==2
    assert member.get(path).status_code==404
    with app.state.engine.begin() as tx:
        actions=tx.execute(select(audit.c.action).where(audit.c.action.in_(
            ['tenant_chat_event_archived','tenant_chat_event_reopened']))).scalars().all()
        assert sorted(actions)==['tenant_chat_event_archived','tenant_chat_event_reopened']
        tx.execute(update(owned).where(owned.c.tenant_id==tid).values(tenant_id=foreign.rsplit('/',1)[1]))
    assert owner.put(url,json={'revision':2,'archived':True}).status_code==404


def test_reopen_delegate_is_participant_only_revision_bound_and_private(actors, app):
    from concurrent.futures import ThreadPoolExecutor
    (next_owner,nid),(owner,oid),(member,mid),(peer,pid)=actors
    base=space(owner)
    for person in (member,peer,next_owner):
        join(owner,person,base)
    tid=base.rsplit('/',1)[1]
    with app.state.engine.begin() as tx:
        tx.execute(insert(owned).values(tenant_id=tid,kind='event',resource_id='event-demo'))
    rooms=base+'/chat/rooms'
    def create():
        result=owner.post(rooms,json=dict(name='Private',event_id='event-demo',participant_ids=[oid,mid],
                                         request_key=uuid4().hex))
        result.raise_for_status()
        return rooms+'/'+result.json()['id']
    def transfer(before,after,target):
        offers=base+'/ownership-transfers'
        offer=before.post(offers,json=dict(target_user_id=target,request_key=uuid4().hex))
        offer.raise_for_status()
        after.post(offers+'/'+offer.json()['transfer']['id']+'/accept').raise_for_status()

    path,revoked,expired,closed,active=[create() for _ in range(5)]
    body=dict(archived=True,revision=0,reopen_delegate_id=mid)
    reopen=dict(archived=False,revision=1)
    for target,status in [(oid,404),(pid,404),(None,422),('',422)]:
        assert owner.put(path+'/archive',json={**body,'reopen_delegate_id':target}).status_code==status
    for room in [path,revoked,expired]:
        owner.put(room+'/archive',json=body).raise_for_status()
    owner.put(closed+'/archive',json=dict(archived=True,revision=0)).raise_for_status()
    owner.put(path+'/archive',json=body).raise_for_status()
    assert owner.put(path+'/archive',json=dict(archived=True,revision=0)).status_code==409
    assert not member.get(path).json()['delegated_reopen']
    assert member.put(path+'/archive',json=reopen).status_code==403
    owner.delete(revoked+'/participants/'+mid).raise_for_status()
    current=owner.get(closed).json()
    assert current['reopen_delegate_id'] is None
    assert 'reopen_delegate_id' not in member.get(closed).json()
    assigned=owner.put(closed+'/archive',json={**body,'revision':1}).json()['room']
    assert assigned['archive_revision']==2 and assigned['archived']
    assert assigned['archive_changed_at']==current['room']['archive_changed_at']
    assert owner.get(closed).json()['reopen_delegate_id']==mid
    revoke=dict(archived=True,revision=2,reopen_delegate_id=None)
    assert owner.put(closed+'/archive',json={**revoke,'revision':1}).status_code==409
    assert owner.put(closed+'/archive',json=revoke).json()['room']['archive_revision']==3
    assert owner.put(closed+'/archive',json=revoke).json()['room']['archive_revision']==3
    assert owner.get(closed).json()['reopen_delegate_id'] is None
    assert member.post(closed+'/messages',json=dict(body='No',request_key=uuid4().hex)).status_code==409
    transfer(owner,next_owner,nid)
    assert member.get(path).json()['delegated_reopen']
    assert not member.get(closed).json()['delegated_reopen']
    assert member.put(closed+'/archive',json=reopen).status_code==403
    assert member.put(revoked+'/archive',json=reopen).status_code==404
    assert owner.put(path+'/archive',json=reopen).status_code==403
    assert next_owner.put(path+'/archive',json=reopen).status_code==404
    assert member.put(path+'/archive',json={**reopen,'reopen_delegate_id':mid}).status_code==422
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:member.put(path+'/archive',json=reopen),range(2)))
    for result in results:
        result.raise_for_status()
        assert result.json()['room']['archive_revision']==2
    assert not member.get(path).json()['delegated_reopen']
    assert member.put(path+'/archive',json=dict(archived=True,revision=2)).status_code==403
    member.post(path+'/messages',json=dict(body='Internal only',request_key=uuid4().hex)).raise_for_status()
    assert next_owner.get(rooms).json()['rooms']==[]
    assert next_owner.put(active+'/participants/'+nid,json={}).status_code==404
    assert next_owner.put(path+'/participants/'+nid,json={}).status_code==404
    assert next_owner.get(path).status_code==404
    with app.state.engine.begin() as tx:
        entry=tx.execute(select(audit.c.details).where(audit.c.action=='tenant_chat_event_reopened')).scalar_one()
        changes=tx.execute(select(audit.c.details).where(audit.c.action=='tenant_chat_event_delegate_changed')).scalars().all()
        assert sorted(x['delegate_set'] for x in changes)==[False,True]
        assert entry['delegated'] is True and entry['revision']==2
    transfer(next_owner,peer,pid)
    assert not member.get(expired).json()['delegated_reopen']
    assert member.put(expired+'/archive',json=reopen).status_code==403


def test_event_departure_invalidates_delegate_even_if_event_returns(actors, app):
    (other,_),(owner,oid),(member,mid),(successor,sid)=actors
    base,foreign=space(owner),space(other)
    join(owner,member,base)
    join(owner,successor,base)
    tid=base.rsplit('/',1)[1]
    with app.state.engine.begin() as tx:
        tx.execute(insert(owned).values(tenant_id=tid,kind='event',resource_id='event-demo'))
    rooms=base+'/chat/rooms'
    result=owner.post(rooms,json=dict(name='Private',event_id='event-demo',participant_ids=[oid,mid],
                                     request_key=uuid4().hex))
    path=rooms+'/'+result.json()['id']
    assignment=dict(archived=True,revision=0,reopen_delegate_id=mid)
    owner.put(path+'/archive',json=assignment).raise_for_status()
    for destination in (foreign.rsplit('/',1)[1],tid):
        with app.state.engine.begin() as tx:
            tx.execute(update(owned).where(owned.c.kind=='event',owned.c.resource_id=='event-demo')
                       .values(tenant_id=destination))
    detail=owner.get(path).json()
    assert detail['room']['archive_revision']==2 and detail['room']['archived']
    assert detail['reopen_delegate_id'] is None
    assert owner.put(path+'/archive',json={**assignment,'revision':1}).status_code==409
    offers=base+'/ownership-transfers'
    offer=owner.post(offers,json=dict(target_user_id=sid,request_key=uuid4().hex)).json()['transfer']
    successor.post(offers+'/'+offer['id']+'/accept').raise_for_status()
    assert not member.get(path).json()['delegated_reopen']
    assert member.put(path+'/archive',json=dict(archived=False,revision=2)).status_code==403
    assert successor.get(path).status_code==404


def test_continue_orphan_without_history_or_inherited_access(actors, app):
    from concurrent.futures import ThreadPoolExecutor
    (other,_),(owner,oid),(member,mid),(peer,_)=actors
    base, foreign = space(owner), space(other)
    join(owner, member, base)
    tid = base.rsplit('/',1)[1]
    with app.state.engine.begin() as tx:
        tx.execute(insert(owned).values(tenant_id=tid,kind='event',resource_id='event-demo'))
    rooms, orphans = base+'/chat/rooms', base+'/chat/orphans'
    rid = owner.post(rooms,json=dict(name='Original private room', event_id='event-demo',
        participant_ids=[oid,mid],request_key=uuid4().hex)).json()['id']
    path = rooms+'/'+rid
    owner.post(path+'/messages',json=dict(body='Confidential',request_key=uuid4().hex)).raise_for_status()
    owner.put(path+'/archive',json=dict(archived=True,revision=0)).raise_for_status()
    owner.delete(path+'/participants/'+oid).raise_for_status()
    cmd = dict(revision=1,confirm_new_room=True)
    url = path+'/successor'
    assert owner.get(orphans).json()['rooms']==[]
    assert owner.post(url,json=cmd).status_code==404
    owner.delete(path+'/participants/'+mid).raise_for_status()
    assert member.get(orphans).status_code==403
    assert member.post(url,json=cmd).status_code==403
    assert other.post(url.replace(base,foreign),json=cmd).status_code==404
    assert owner.get(orphans).json()==dict(rooms=[dict(room_id=rid,event_id='event-demo',archive_revision=1)],has_more=False)
    assert owner.get(orphans,params={'after':rid}).json()['rooms']==[]
    assert owner.post(url,json=dict(cmd,revision=2)).status_code==409
    for patch in [dict(confirm_new_room=False),dict(revision=True),dict(participant_ids=[mid])]:
        assert owner.post(url,json=dict(cmd,**patch)).status_code==422
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda _: owner.post(url,json=cmd),range(2)))
    for reply in replies:
        reply.raise_for_status()
    assert replies[0].json()==replies[1].json()
    target = rooms+'/'+replies[0].json()['id']
    assert owner.get(orphans).json()['rooms']==[]
    assert owner.get(path).status_code==owner.get(path+'/files').status_code==404
    assert member.get(target).status_code==404
    new = owner.get(target).json()
    assert new['room']['event_id']=='event-demo' and not new['messages']
    assert [x['user_id'] for x in new['participants']]==[oid]
    assert 'Original private room' not in str(new)
    assert len(owner.get(rooms).json()['rooms'])==1
    owner.delete(target+'/participants/'+oid).raise_for_status()
    assert owner.post(url,json=cmd).status_code==404
    with app.state.engine.connect() as tx:
        assert len(tx.execute(select(audit.c.details).where(audit.c.action=='tenant_chat_event_continued')).all())==1


def test_participant_requests_private_successor_withdrawal_turnover_and_replay(actors,app):
    from concurrent.futures import ThreadPoolExecutor
    (next_owner,nid),(owner,oid),(member,mid),(peer,pid)=actors
    base=space(owner)
    for person in (member,peer,next_owner):
        join(owner,person,base)
    tid=base.rsplit('/',1)[1]
    with app.state.engine.begin() as tx:
        tx.execute(insert(owned).values(tenant_id=tid,kind='event',resource_id='event-demo'))
    rooms,queue=base+'/chat/rooms',base+'/chat/continuations'
    def create(delegated=False):
        r=owner.post(rooms,json=dict(name='Private',event_id='event-demo',participant_ids=[oid,mid],
                                      request_key=uuid4().hex))
        path=rooms+'/'+r.json()['id']
        owner.post(path+'/messages',json=dict(body='original only',request_key=uuid4().hex)).raise_for_status()
        archive=dict(archived=True,revision=0)
        if delegated:
            archive.update(reopen_delegate_id=mid)
        owner.put(path+'/archive',json=archive).raise_for_status()
        return path
    def transfer(before,after,target):
        offers=base+'/ownership-transfers'
        offer=before.post(offers,json=dict(target_user_id=target,request_key=uuid4().hex))
        after.post(offers+'/'+offer.json()['transfer']['id']+'/accept').raise_for_status()
    path,delegated,expired,removed,additional=create(),create(True),create(),create(),create()
    assert member.get(path).json()['continuation'] is None
    transfer(owner,next_owner,nid)
    assert member.get(delegated).json()['continuation'] is None
    state=member.get(path).json()['continuation']
    assert not state['requested']
    cmd=dict(state,requested=True)
    endpoint=path+'/continuation'
    assert peer.put(endpoint,json=cmd).status_code==404
    assert member.put(delegated+'/continuation',json=cmd).status_code==404
    assert member.get(queue).status_code==403
    assert next_owner.get(queue).json()['items']==[]
    requested=member.put(endpoint,json=cmd).json()
    assert requested['requested'] and member.put(endpoint,json=cmd).json()==requested
    mine=queue+'/mine'
    assert member.get(mine+'?limit=0').status_code==422
    assert member.get(mine+'?event_id=other').json()['items']==[]
    for outsider in (next_owner,peer,owner):
        assert outsider.get(mine+'?requester='+mid).json()==dict(items=[],next_after=None)
    assert next_owner.get(queue+'?requester='+pid).json()['items']==[]
    assert next_owner.get(queue+'?event_id=other').json()['items']==[]
    filtered=next_owner.get(queue+'?requester='+mid+'&event_id=event-demo').json()
    assert filtered==next_owner.get(queue).json()
    item=filtered['items'][0]
    assert set(item)=={'id','user_id','changed_at','event_id'} and item['user_id']==mid
    def approval(item):
        return queue+'/'+item['id']+'/accept'
    accept=dict(confirm_new_room=True)
    assert next_owner.post(approval(item),json={}).status_code==422
    extra=member.put(additional+'/continuation',json=cmd).json()
    first=member.get(mine+'?limit=1&event_id=event-demo')
    assert 'no-store' in first.headers['cache-control'] and 'original only' not in first.text
    cursor=first.json()['next_after']
    assert cursor
    second=member.get(mine+'?limit=1&after='+cursor).json()
    assert second['next_after'] is None
    entries=first.json()['items']+second['items']
    assert {rooms+'/'+row['room_id'] for row in entries}=={additional,path}
    assert all(set(row)=={'event_id','room_id','name','withdrawal','changed_at'} for row in entries)
    withdrawal={rooms+'/'+row['room_id']:row['withdrawal'] for row in entries}
    assert withdrawal[path]==dict(requested,requested=False)
    assert withdrawal[additional]==dict(extra,requested=False)
    member.put(additional+'/continuation',json=withdrawal[additional]).raise_for_status()
    cancel=member.put(endpoint,json=withdrawal[path]).json()
    assert member.get(mine).json()['items']==[]
    assert not cancel['requested'] and next_owner.get(queue).json()['items']==[]
    assert member.put(endpoint,json=cmd).status_code==409
    assert next_owner.post(approval(item),json=accept).status_code==404
    member.put(endpoint,json=dict(cancel,requested=True)).raise_for_status()
    assert member.put(endpoint,json=withdrawal[path]).status_code==409
    fresh=next_owner.get(queue).json()['items'][0]
    assert fresh['id']!=item['id']
    decline = queue+'/'+fresh['id']+'/decline'
    confirm = dict(confirm_decline=True)
    assert member.post(decline,json=confirm).status_code==403
    assert next_owner.post(decline,json={'confirm_decline':1}).status_code==422
    assert next_owner.post(decline,json=dict(confirm,room_id='extra')).status_code==422
    with ThreadPoolExecutor(2) as pool:
        decisions=list(pool.map(lambda _:next_owner.post(decline,json=confirm),range(2)))
    assert all(reply.is_success and reply.json()=={'declined': True} for reply in decisions)
    with app.state.engine.connect() as tx:
        assert len(tx.execute(select(audit.c.details).where(audit.c.action=='tenant_continuation_declined')).all())==1
    assert next_owner.get(queue).json()['items']==[]
    assert next_owner.get(path).status_code==404
    assert next_owner.post(approval(fresh),json=accept).status_code==409
    assert member.get(mine).json()['items']==[]
    declined=member.get(path).json()['continuation']
    assert declined['revision']==cancel['revision']+2 and not declined['requested']
    assert member.put(endpoint,json=dict(cancel,requested=True)).status_code==409
    member.put(endpoint,json=dict(declined,requested=True)).raise_for_status()
    assert next_owner.post(decline,json=confirm).status_code==404
    fresh=next_owner.get(queue).json()['items'][0]
    assert member.post(approval(fresh),json=accept).status_code==403
    with ThreadPoolExecutor(2) as pool:
        replies=list(pool.map(lambda _:next_owner.post(approval(fresh),json=accept),range(2)))
    for r in replies:
        r.raise_for_status()
    assert replies[0].json()==replies[1].json()
    target=rooms+'/'+replies[0].json()['id']
    assert not next_owner.get(target).json()['messages']
    assert member.get(target).is_success and owner.get(target).status_code==404
    assert next_owner.get(path).status_code==404 and member.get(path).json()['continued']
    assert member.get(mine).json()['items']==[]
    assert member.get(path).json()['continuation_room_id']==replies[0].json()['id']
    assert 'continuation_room_id' not in owner.get(path).json()
    assert next_owner.post(queue+'/'+fresh['id']+'/decline',json=confirm).status_code==409
    next_owner.delete(target+'/participants/'+mid).raise_for_status()
    assert 'continuation_room_id' not in member.get(path).json()
    assert member.get(target).status_code==404
    assert member.get(path).json()['messages'][0]['body']=='original only'
    assert next_owner.get(queue).json()['items']==[]
    member.put(removed+'/continuation',json=cmd).raise_for_status()
    gone=next_owner.get(queue).json()['items'][0]
    next_owner.delete(removed+'/participants/'+mid).raise_for_status()
    assert next_owner.get(queue).json()['items']==[]
    assert member.get(mine).json()['items']==[]
    assert next_owner.post(approval(gone),json=accept).status_code==404
    member.put(expired+'/continuation',json=cmd).raise_for_status()
    stale=next_owner.get(queue).json()['items'][0]
    transfer(next_owner,peer,pid)
    assert member.get(mine).json()['items']==[]
    assert peer.get(queue).json()['items']==[]
    assert peer.post(approval(stale),json=accept).status_code==409
    assert peer.post(queue+'/'+stale['id']+'/decline',json=confirm).status_code==409
    assert not member.get(expired).json()['continuation']['requested']


def recovery_room(actors, app):
    (outside,uid),(original,oid),(member,mid),(peer,pid)=actors
    base=space(original)
    for person in (outside,member,peer):
        join(original,person,base)
    tid=base.rsplit('/',1)[1]
    with app.state.engine.begin() as tx:
        tx.execute(insert(owned).values(tenant_id=tid,kind='event',resource_id='event-demo'))
    path=base+'/chat/rooms'
    rid=original.post(path,json=dict(name='Private title',event_id='event-demo',
        participant_ids=[oid,mid],request_key=uuid4().hex)).json()['id']
    path+='/'+rid
    original.post(path+'/messages',json=dict(body='Original content',request_key=uuid4().hex)).raise_for_status()
    original.put(path+'/archive',json=dict(archived=True,revision=0)).raise_for_status()
    offers=base+'/ownership-transfers'
    token=original.post(offers,json=dict(target_user_id=uid,request_key=uuid4().hex)).json()['transfer']['id']
    outside.post(offers+'/'+token+'/accept').raise_for_status()
    return path, base+'/chat/recoveries'


def consent(client, path, agree=True):
    state=client.get(path).json()['recovery']
    return dict(scope=state['scope'],revision=state['revision'],agree=agree)


def test_recovery_unanimous_private_replay_and_pause(actors, app):
    from concurrent.futures import ThreadPoolExecutor
    (owner,uid),(author,aid),(member,mid),(peer,pid)=actors
    room,queue=recovery_room(actors,app)
    vote=room+'/recovery'
    assert member.get(queue).status_code==403 and owner.get(room).status_code==404
    body=consent(member,room)
    assert member.put(vote,json=body,headers={'X-CSRF':'bad'}).status_code==403
    assert member.put(vote,json=dict(body,agree=1)).status_code==422
    assert peer.put(vote,json=body).status_code==owner.put(vote,json=body).status_code==404
    row=member.put(vote,json=body).json()
    assert row['count']==1 and row['total']==2
    assert member.put(vote,json=body).json()==row
    assert not owner.get(queue).json()['items']
    author.put(vote,json=consent(author,room)).raise_for_status()
    item,=owner.get(queue).json()['items']
    assert set(item)=={'event_id','id','changed_at'}
    assert all(s not in str(item) for s in (mid,aid,'Private title',room.split('/')[-1]))
    target=queue+'/'+item['id']+'/decision'
    approve=dict(decision='approved',confirm=True)
    assert owner.post(target,json=dict(approve,confirm=1)).status_code==422
    assert member.post(target,json=approve).status_code==403
    member.put(vote,json=consent(member,room,False)).raise_for_status()
    assert owner.post(target,json=approve).status_code==404
    member.put(vote,json=consent(member,room)).raise_for_status()
    target=queue+'/'+owner.get(queue).json()['items'][0]['id']+'/decision'
    with ThreadPoolExecutor(2) as pool:
        decisions=list(pool.map(lambda _:owner.post(target,json=approve),range(2)))
    assert all(d.json()==dict(decision='approved') for d in decisions)
    assert owner.get(room).status_code==404 and owner.get(queue).json()['items']==[]
    assert owner.put(room+'/participants/'+uid,json={}).status_code==404
    view=member.get(room).json()
    assert not view['room']['archived'] and view['room']['archive_revision']==2
    assert 'Original content' in str(view)
    member.post(room+'/messages',json=dict(body='Restored',request_key=uuid4().hex)).raise_for_status()
    pause=dict(revision=view['pause_recovery'],confirm=True)
    assert owner.post(vote+'/pause',json=pause).status_code==404
    for _ in range(2):
        assert member.post(vote+'/pause',json=pause).json()==dict(archived=True)
    after=member.get(room).json()
    assert after['room']['archived'] and after['recovery']['count']==0
    assert member.post(room+'/messages',json=dict(body='No',request_key=uuid4().hex)).status_code==409
    with app.state.engine.connect() as tx:
        assert len(tx.execute(select(audit.c.id).where(audit.c.action=='tenant_chat_recovery_approved')).all())==1


def test_recovery_decline_membership_change_and_successor_exclusion(actors,app):
    (owner,_),(author,aid),(member,mid),_=actors
    room,queue=recovery_room(actors,app)
    vote=room+'/recovery'
    for client in (author,member):
        client.put(vote,json=consent(client,room)).raise_for_status()
    target=queue+'/'+owner.get(queue).json()['items'][0]['id']+'/decision'
    reject=dict(confirm=True,decision='declined')
    assert owner.post(target,json=reject).is_success and owner.post(target,json=reject).is_success
    assert owner.post(target,json=dict(reject,decision='approved')).status_code==409
    assert member.get(room).json()['recovery']['declined']
    for client in (author,member):
        client.put(vote,json=consent(client,room)).raise_for_status()
    stale=consent(member,room,False)
    target=queue+'/'+owner.get(queue).json()['items'][0]['id']+'/decision'
    owner.delete(room+'/participants/'+aid).raise_for_status()
    assert not owner.get(queue).json()['items']
    assert owner.post(target,json=dict(reject,decision='approved')).status_code==404
    assert member.put(vote,json=stale).status_code==409
    assert member.get(room).json()['recovery']['count']==0
    member.put(vote,json=consent(member,room)).raise_for_status()
    target=queue+'/'+owner.get(queue).json()['items'][0]['id']+'/decision'
    req=member.get(room).json()['continuation']
    member.put(room+'/continuation',json=dict(req,requested=True)).raise_for_status()
    continuation=queue.replace('recoveries','continuations')
    proposal=owner.get(continuation).json()['items'][0]
    owner.post(continuation+'/'+proposal['id']+'/accept',json=dict(confirm_new_room=True)).raise_for_status()
    assert owner.post(target,json=dict(reject,decision='approved')).status_code==404
    assert member.get(room).json()['room']['archived']
    assert not owner.get(queue).json()['items']


def test_objection_private_replay_multiple_participants_and_new_consent(actors,app):
    from concurrent.futures import ThreadPoolExecutor
    (owner,_),(author,aid),(member,mid),(peer,_)=actors
    room,queue=recovery_room(actors,app)
    vote=room+'/recovery'
    path=vote+'/objection'
    def change(client,flag):
        state=client.get(room).json()['recovery']
        return dict(revision=state['revision'],scope=state['scope'],objected=flag)
    for client in (author,member):
        client.put(vote,json=consent(client,room)).raise_for_status()
    item,=owner.get(queue).json()['items']
    assert member.get(room).json()['recovery']['waiting_owner']
    body=change(member,True)
    assert owner.put(path,json=body).status_code==peer.put(path,json=body).status_code==404
    assert member.put(path,json=body,headers={'X-CSRF':'bad'}).status_code==403
    for invalid in (dict(body,objected=1),dict(body,user_id=aid),dict(body,revision=True)):
        assert member.put(path,json=invalid).status_code==422
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:member.put(path,json=body),range(2)))
    assert all(r.is_success for r in results) and results[0].json()==results[1].json()
    state=results[0].json()
    assert state['objected'] and state['blocked'] and not state['waiting_owner']
    assert not state['agreed'] and state['count']==1
    app.state.engine.dispose()
    other=author.get(room).json()['recovery']
    assert not other['objected'] and other['blocked'] and mid not in str(other)
    assert not owner.get(queue).json()['items']
    assert owner.post(queue+'/'+item['id']+'/decision',json=dict(decision='approved',confirm=True)).status_code==404
    assert member.put(vote,json=consent(member,room)).status_code==409
    author.put(path,json=change(author,True)).raise_for_status()
    assert member.put(path,json=body).status_code==409
    withdrawal=change(member,False)
    for _ in range(2):
        current=member.put(path,json=withdrawal).json()
        assert current['blocked'] and not current['objected'] and current['count']==0
    author.put(path,json=change(author,False)).raise_for_status()
    state=member.get(room).json()['recovery']
    assert not state['blocked'] and not state['agreed'] and not state['waiting_owner']
    for client in (member,author):
        client.put(vote,json=consent(client,room)).raise_for_status()
    assert owner.get(queue).json()['items'][0]['id']!=item['id']
    assert owner.get(room).status_code==404
    with app.state.engine.connect() as tx:
        assert len(tx.execute(select(audit.c.id).where(audit.c.action=='chat_private_recovery_objection')).all())==2


def test_disabled_participant_blocks_owner_wait_and_allows_private_withdrawal(actors,app):
    from app.infrastructure.persistence.tables import users
    (owner,_),(author,aid),(member,_),_=actors
    room,queue=recovery_room(actors,app)
    vote=room+'/recovery'
    for client in (author,member):
        client.put(vote,json=consent(client,room)).raise_for_status()
    with app.state.engine.begin() as tx:
        tx.execute(update(users).where(users.c.id==aid).values(active=False))
    state=member.get(room).json()['recovery']
    assert state['count']==state['total']==2
    assert not state['available'] and not state['waiting_owner']
    assert owner.get(queue).json()['items']==[]
    member.put(vote,json=consent(member,room,False)).raise_for_status()
    assert member.put(vote,json=consent(member,room)).status_code==409


def test_recovery_upgrade_preserves_existing_vote(tmp_path):
    import os
    from pathlib import Path
    from sqlalchemy import create_engine
    from tools.migrate_postgres import execute_script
    from app.infrastructure.persistence.tenant_chat_tables import ensure_sqlite_recovery_objections
    native=os.getenv('PX_SUPPORT_TEST_DATABASE_URL')
    engine=create_engine(native or 'sqlite:///'+str(tmp_path/'old.sqlite'))
    schema='px_recovery_qa_'+uuid4().hex
    try:
        with engine.begin() as tx:
            if native:
                tx.exec_driver_sql('CREATE SCHEMA '+schema)
                tx.exec_driver_sql('SET LOCAL search_path TO '+schema)
            tx.exec_driver_sql('CREATE TABLE px_chat_recovery (revision INTEGER, approvals JSON)')
            tx.exec_driver_sql("""INSERT INTO px_chat_recovery VALUES (2, '["a"]')""")
            if native:
                for _ in range(2):
                    for name in ('087_chat_recovery_objections.sql','090_chat_approval_deadlines.sql'):
                        execute_script(tx,(Path(__file__).resolve().parents[1]/'ops'/name).read_text())
        if not native:
            for _ in range(2):
                ensure_sqlite_recovery_objections(engine)
        with engine.begin() as tx:
            if native:
                tx.exec_driver_sql('SET LOCAL search_path TO '+schema)
            assert tx.exec_driver_sql('SELECT revision,CAST(approvals AS TEXT),objections,approval_deadlines FROM px_chat_recovery').one()==(2,'["a"]',None,None)
    finally:
        if native:
            with engine.begin() as tx:
                tx.exec_driver_sql('DROP SCHEMA IF EXISTS '+schema+' CASCADE')
        engine.dispose()


def test_timed_consent_expires_at_decision_without_sliding(actors, app, monkeypatch):
    from app.application import chat_recovery
    (owner,_),(author,_),(member,_),_=actors
    room,queue=recovery_room(actors,app)
    path=room+'/recovery'
    at='2028-02-28T12:00:00+00:00'
    monkeypatch.setattr(chat_recovery,'now',lambda:at)
    body=consent(member,room)
    for days in (False,True,None,'1',2,0,91,1.0):
        assert member.put(path,json=dict(body,valid_days=days)).status_code==422
    timed=dict(body,valid_days=1)
    first=member.put(path,json=timed).json()
    assert first['expires_at']=='2028-02-29T12:00:00+00:00'
    at='2028-02-28T18:00:00+00:00'
    assert member.put(path,json=timed).json()==first
    assert member.put(path,json=body).status_code==409
    assert member.put(path,json=dict(body,valid_days=7)).status_code==409
    assert member.put(path,json=dict(consent(member,room,False),valid_days=1)).status_code==422
    assert 'expires_at' not in author.get(room).json()['recovery']
    second=author.put(path,json=dict(consent(author,room),valid_days=7)).json()
    assert second['waiting_owner']
    item,=owner.get(queue).json()['items']
    assert set(item)=={'id','event_id','changed_at'}
    decision=queue+'/'+item['id']+'/decision'
    approve=dict(decision='approved',confirm=True)
    at='2028-02-29T11:59:59.999999+00:00'
    assert member.get(room).json()['recovery']['waiting_owner']
    at=first['expires_at']
    assert owner.post(decision,json=approve).status_code==404
    assert not owner.get(queue).json()['items']
    expired=member.get(room).json()['recovery']
    assert expired['expired'] and not expired['agreed'] and not expired['waiting_owner']
    assert expired['count']==1 and 'expired' not in author.get(room).json()['recovery']
    assert member.put(path,json=timed).status_code==409
    renewed=member.put(path,json=dict(consent(member,room),valid_days=30)).json()
    assert renewed['waiting_owner'] and renewed['expires_at']!=first['expires_at']
    assert author.get(room).json()['recovery']['expires_at']==second['expires_at']
    assert owner.post(decision,json=approve).status_code==404
    new=queue+'/'+owner.get(queue).json()['items'][0]['id']+'/decision'
    owner.post(new,json=approve).raise_for_status()
    at='2028-05-01T12:00:00+00:00'
    owner.post(new,json=approve).raise_for_status()
    view=member.get(room).json()
    assert not view['room']['archived']
    member.post(path+'/pause',json=dict(revision=view['pause_recovery'],confirm=True)).raise_for_status()


def test_invalid_consent_deadlines_never_grant_access():
    from app.domain.chat_recovery import active_votes
    row=dict(approvals=['a'],scope_hash='x',state='ready')
    for limit in ([],{'a':None},{'a':dict(days=1,until='2035-01-01')},{'a':dict(days=1,until='bad')}):
        assert active_votes(dict(row,approval_deadlines=limit),'x','2028-03-01T12:00:00+00:00')==([], {})
