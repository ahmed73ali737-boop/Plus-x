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
