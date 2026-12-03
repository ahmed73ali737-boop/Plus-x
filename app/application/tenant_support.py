from app.application.ports import persistence
from app.application.tenants import require_tenant_member
from app.domain import tenant_support as rules
from app.domain.values import new_id, now

TICKET_FIELDS=('id','requester_id','assignee_id','kind','subject','state','revision','created_at','updated_at')
MESSAGE_FIELDS=('id','author_id','body','created_at')
EVENT_FIELDS=('revision','actor_id','from_state','to_state','from_assignee','to_assignee','at')


def fields(row,names):
    return {key:row[key] for key in names}


def list_tickets(tx,tenant,uid,offset,limit):
    rows=persistence.tenant_support.tickets(tx,tenant,uid,offset,limit+1)
    return {'tickets':[fields(r,TICKET_FIELDS) for r in rows[:limit]],'has_more':len(rows)>limit,'can_triage':tenant['role']=='owner'}


def detail(tx,tenant,uid,ident,offset,limit):
    store=persistence.tenant_support
    row=rules.require_ticket(store.ticket(tx,tenant,uid,ident))
    msgs=store.messages(tx,tenant['id'],ident,offset,limit+1)
    timeline=store.recent_events(tx,tenant['id'],ident)
    return {'ticket':fields(row,TICKET_FIELDS),'messages':[fields(m,MESSAGE_FIELDS) for m in msgs[:limit]],
            'has_more':len(msgs)>limit,'recent_transitions':[fields(e,EVENT_FIELDS) for e in reversed(timeline)]}


def create(tx,tenant,uid,body):
    store=persistence.tenant_support
    data, message=rules.new_ticket(body)
    at=now()
    row, added=store.create(tx,dict(**data,id=new_id(),tenant_id=tenant['id'],requester_id=uid,
                                    state='open',revision=1,created_at=at,updated_at=at))
    rules.check_replay(row['request_hash'],data['request_hash'])
    if added:
        store.add_message(tx,dict(id=new_id(),tenant_id=tenant['id'],ticket_id=row['id'],author_id=uid,
                                  body=message,request_key='initial',created_at=at))
        store.add_event(tx,dict(id=new_id(),tenant_id=tenant['id'],ticket_id=row['id'],actor_id=uid,
                                revision=1,from_state=None,to_state='open',from_assignee=None,to_assignee=None,at=at))
    return {'id':row['id']}


def reply(tx,tenant,uid,ident,body):
    store=persistence.tenant_support
    row=rules.require_ticket(store.ticket(tx,tenant,uid,ident,lock=True))
    key, content=rules.key(body),rules.content(body)
    existing=store.reply_by_key(tx,tenant['id'],ident,uid,key)
    if existing:
        rules.check_replay(existing['body'],content)
        return {'id':existing['id']}
    rules.allow_reply(row)
    message_id,at=new_id(),now()
    store.add_message(tx,dict(id=message_id,tenant_id=tenant['id'],ticket_id=ident,author_id=uid,
                              body=content,request_key=key,created_at=at))
    store.update(tx,tenant['id'],ident,{'updated_at':at})
    return {'id':message_id}


def triage(tx,tenant,uid,ident,body):
    store=persistence.tenant_support
    row=rules.require_ticket(store.ticket(tx,tenant,uid,ident,lock=True))
    state,assignee=rules.transition(tenant,row,body)
    stamp=row['assignee_joined_at']
    if 'assignee_id' in body:
        stamp=None
        if assignee is not None:
            require_tenant_member(tx,{'id':assignee},tenant['id'])
            stamp=rules.require_assignment_membership(store.membership_stamp(tx,tenant['id'],assignee))
    if (state,assignee,stamp)!=(row['state'],row['assignee_id'],row['assignee_joined_at']):
        at,rev=now(),row['revision']+1
        store.update(tx,tenant['id'],ident,dict(state=state,assignee_id=assignee,assignee_joined_at=stamp,revision=rev,updated_at=at))
        store.add_event(tx,dict(id=new_id(),tenant_id=tenant['id'],ticket_id=ident,actor_id=uid,revision=rev,
                                from_state=row['state'],to_state=state,from_assignee=row['assignee_id'],to_assignee=assignee,at=at))
    return {'ticket':fields(store.ticket(tx,tenant,uid,ident),TICKET_FIELDS)}
