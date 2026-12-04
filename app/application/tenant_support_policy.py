"""Explicit bounded policy operations; callers acquire the tenant lock first."""
import hashlib
import json
from app.application import tenant_support as support
from app.application.ports import persistence
from app.application.audit_service import write_audit
from app.domain import tenant_support_policy as rules, tenant_support as ticket_rules
from app.domain.errors import InvalidInput, Conflict
from app.domain.values import now, utc_timestamp


def replay(tx,store,tenant,uid,action,body):
    key=ticket_rules.key(body)
    fingerprint=hashlib.sha256(json.dumps([action,body],sort_keys=True,separators=(',',':')).encode()).hexdigest()
    previous=store.replay(tx,tenant['id'],uid,key)
    if previous:
        ticket_rules.check_replay(previous['request_hash'],fingerprint)
    return key,fingerprint,json.loads(previous['result']) if previous else None


def save(tx,store,tenant,uid,body):
    key,fingerprint,previous=replay(tx,store,tenant,uid,'settings',body)
    if previous is not None: return previous
    config=rules.validate(body)
    current=store.get(tx,tenant['id'])
    rules.revision(body.get('revision'),current['revision'])
    if current.get('calendar_version',1)==2 and config.get('calendar_version',1)!=2:
        raise Conflict('SUPPORT_POLICY_CALENDAR_VERSION_REQUIRED')
    at=now()
    result={'policy':store.save(tx,tenant['id'],config,current['revision'],at)}
    store.record(tx,tenant['id'],uid,key,fingerprint,result,at)
    write_audit(tx,{'id':uid},None,'tenant_support_policy_saved',dict(tenant_id=tenant['id'],revision=current['revision']+1))
    return result


def targets(tx,store,tenant,uid,body):
    policy=store.get(tx,tenant['id'])
    rules.revision(body.get('policy_revision'),policy['revision'])
    items=body.get('tickets')
    if (not isinstance(items,list) or not 1<=len(items)<=20 or
        any(not isinstance(item,dict) or not isinstance(item.get('id'),str) for item in items) or
        len({item['id'] for item in items})!=len(items)):
        raise InvalidInput('SUPPORT_POLICY_TICKETS_INVALID')
    rows=[]
    for item in items:
        row=ticket_rules.require_ticket(persistence.tenant_support.ticket(tx,tenant,uid,item['id'],lock=True))
        if type(item.get('revision')) is not int or item['revision']!=row['revision']:
            raise Conflict('SUPPORT_REVISION_CONFLICT')
        ticket_rules.allow_reply(row)
        rows.append(row)
    return policy,rows


def preview(tx,store,tenant,uid,body):
    policy,rows=targets(tx,store,tenant,uid,body)
    return {'policy_revision':policy['revision'],'tickets':[
        {'id':row['id'],'revision':row['revision'],'due_at':rules.deadline(policy,row['created_at'],row['priority'])}
        for row in rows]}


def apply(tx,store,tenant,uid,body,escalate=False):
    action='escalate' if escalate else 'apply'
    key,fingerprint,previous=replay(tx,store,tenant,uid,action,body)
    if previous is not None: return previous
    policy,rows=targets(tx,store,tenant,uid,body)
    result={'policy_revision':policy['revision'],'tickets':[]}
    as_of=utc_timestamp()
    for row in rows:
        changes={'revision':row['revision']}
        if escalate:
            if not ticket_rules.overdue(row,as_of):
                raise Conflict('SUPPORT_POLICY_NOT_OVERDUE')
            changes['priority']='urgent'
            # Only an explicit new assignment refreshes a membership generation.
            if 'assignee_id' in body: changes['assignee_id']=body['assignee_id']
        else:
            changes['due_at']=rules.deadline(policy,row['created_at'],row['priority'])
        result['tickets'].append(support.triage(tx,tenant,uid,row['id'],changes)['ticket'])
    store.record(tx,tenant['id'],uid,key,fingerprint,result,now())
    write_audit(tx,{'id':uid},None,'tenant_support_policy_'+action,
                dict(tenant_id=tenant['id'],policy_revision=policy['revision'],ticket_ids=[row['id'] for row in rows]))
    return result
