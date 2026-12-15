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
