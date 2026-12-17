from app.application.tenant_notifications import support_event
from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.application.tenants import require_tenant_member
from app.domain import tenant_support as rules
from app.domain.values import new_id, now, utc_timestamp

TICKET_FIELDS=('id','requester_id','assignee_id','kind','subject','state','priority','due_at','revision','created_at','updated_at')
RATING_FIELDS=('author_id','ticket_revision','score','comment','created_at')
MESSAGE_FIELDS=('id','author_id','body','created_at')
EVENT_FIELDS=('revision','actor_id','from_state','to_state','from_assignee','to_assignee','from_priority','to_priority','from_due_at','to_due_at','at')


def fields(row,names):
    return {key:row[key] for key in names}


def ticket_view(row,as_of):
    result = {**fields(row,TICKET_FIELDS), 'overdue':rules.overdue(row,as_of)}
    if row['request_key'].startswith('guest-loss:'):
        result['guest_loss_review'] = True
    return result


def list_tickets(tx,tenant,uid,offset,limit,filters):
    as_of=utc_timestamp()
    rows=persistence.tenant_support.tickets(tx,tenant,uid,offset,limit+1,filters,as_of)
    return {'tickets':[ticket_view(r,as_of) for r in rows[:limit]],'has_more':len(rows)>limit,'can_triage':tenant['role']=='owner'}


def detail(tx,tenant,uid,ident,offset,limit):
    store=persistence.tenant_support
    row=rules.require_ticket(store.ticket(tx,tenant,uid,ident))
    msgs=store.messages(tx,tenant['id'],ident,offset,limit+1)
    timeline=store.recent_events(tx,tenant['id'],ident)
    rating=store.rating(tx,tenant['id'],ident)
    return {'rating':fields(rating,RATING_FIELDS) if rating else None, 'ticket':ticket_view(row,utc_timestamp()),'messages':[fields(m,MESSAGE_FIELDS) for m in msgs[:limit]],
            'has_more':len(msgs)>limit,'recent_transitions':[fields(e,EVENT_FIELDS) for e in reversed(timeline)]}


def create(tx,tenant,uid,body):
    return _create(tx,tenant,uid,*rules.new_ticket(body))


def guest_loss(tx,tenant,uid,reference,confirmed):
    from app.domain.tenants import require_owner
    require_owner(tenant)
    return _create(tx,tenant,uid,*rules.guest_loss_ticket(reference,confirmed))


def _create(tx,tenant,uid,data,message):
    store=persistence.tenant_support
    at=now()
    row, added=store.create(tx,dict(**data,id=new_id(),tenant_id=tenant['id'],requester_id=uid,
                                    state='open',revision=1,created_at=at,updated_at=at))
    rules.check_replay(row['request_hash'],data['request_hash'])
    if added:
        store.add_message(tx,dict(id=new_id(),tenant_id=tenant['id'],ticket_id=row['id'],author_id=uid,
                                  body=message,request_key='initial',created_at=at))
        store.add_event(tx,dict(id=new_id(),tenant_id=tenant['id'],ticket_id=row['id'],actor_id=uid,
                                revision=1,to_priority='normal',from_state=None,to_state='open',from_assignee=None,to_assignee=None,at=at))
        write_audit(tx,{'id':uid},None,'tenant_support_created',dict(tenant_id=tenant['id'],ticket_id=row['id'],kind=row['kind'],revision=1))
        support_event(tx,tenant['id'],uid,row,'created:'+row['id'],'support_created')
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
    write_audit(tx,{'id':uid},None,'tenant_support_replied',dict(tenant_id=tenant['id'],ticket_id=ident,message_id=message_id))
    support_event(tx,tenant['id'],uid,row,'reply:'+message_id,'support_replied')
    return {'id':message_id}


def triage(tx,tenant,uid,ident,body):
    store=persistence.tenant_support
    row=rules.require_ticket(store.ticket(tx,tenant,uid,ident,lock=True))
    state,assignee,priority,due=rules.transition(tenant,row,body)
    stamp=row['assignee_joined_at']
    if 'assignee_id' in body:
        stamp=None
        if assignee is not None:
            require_tenant_member(tx,{'id':assignee},tenant['id'])
            stamp=rules.require_assignment_membership(store.membership_stamp(tx,tenant['id'],assignee))
    changes=dict(state=state,assignee_id=assignee,assignee_joined_at=stamp,priority=priority,due_at=due)
    if any(row[key] != value for key,value in changes.items()):
        at,rev=now(),row['revision']+1
        store.update(tx,tenant['id'],ident,dict(**changes,revision=rev,updated_at=at))
        store.add_event(tx,dict(id=new_id(),tenant_id=tenant['id'],ticket_id=ident,actor_id=uid,revision=rev,
                                from_priority=row['priority'],to_priority=priority,from_due_at=row['due_at'],to_due_at=due,
                                from_state=row['state'],to_state=state,from_assignee=row['assignee_id'],to_assignee=assignee,at=at))
        write_audit(tx,{'id':uid},None,'tenant_support_triaged',dict(tenant_id=tenant['id'],ticket_id=ident,revision=rev))
        support_event(tx,tenant['id'],uid,store.ticket(tx,tenant,uid,ident),f'triage:{ident}:{rev}','support_triaged')
    return {'ticket':ticket_view(store.ticket(tx,tenant,uid,ident),utc_timestamp())}


def rate(tx,tenant,uid,ident,body):
    store=persistence.tenant_support
    row=rules.require_ticket(store.ticket(tx,tenant,uid,ident,lock=True))
    score,comment=rules.rating_input(row,uid,body)
    existing=store.rating(tx,tenant['id'],ident)
    if existing:
        rules.check_rating_replay(existing,score,comment)
        return {'rating':fields(existing,RATING_FIELDS)}
    rules.allow_rating(row,body)
    saved,added=store.add_rating(tx,dict(tenant_id=tenant['id'],ticket_id=ident,author_id=uid,
                                 ticket_revision=row['revision'],score=score,comment=comment,created_at=now()))
    rules.check_rating_replay(saved,score,comment)
    if added:
        write_audit(tx,{'id':uid},None,'tenant_support_rated',dict(tenant_id=tenant['id'],ticket_id=ident,revision=row['revision'],score=score))
        support_event(tx,tenant['id'],uid,row,'rating:'+ident,'support_rated')
    return {'rating':fields(saved,RATING_FIELDS)}
