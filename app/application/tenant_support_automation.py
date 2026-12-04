"""Execute only current consent, through the ordinary transaction-coupled triage path."""
from datetime import datetime,timedelta
from app.application import tenant_support as support
from app.application.tenant_support_policy import replay
from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.application.tenants import require_tenant_member
from app.domain.tenant_support_automation import validate
from app.domain.errors import Conflict, InvalidInput
from app.domain.values import utc_timestamp

PUBLIC=('enabled','delay_minutes','assignee_id','revision','last_checked_at','last_processed','last_attempt_at','last_error')


def state(tx,tenant_id,config,owner):
    closure=persistence.tenant_closure.get(tx,tenant_id)
    if not owner or owner['state']!='active' or (closure and closure['closed_at']):
        return 'tenant_inactive'
    if not config['enabled']: return 'disabled'
    if (config.get('owner_id')!=owner['user_id'] or config.get('owner_revision')!=owner['revision'] or
        config.get('owner_joined_at')!=persistence.tenants.membership_stamp(tx,tenant_id,owner['user_id']) or
        not config.get('owner_joined_at')):
        return 'authority_changed'
    if config['assignee_id'] and config.get('assignee_joined_at')!=persistence.tenants.membership_stamp(tx,tenant_id,config['assignee_id']):
        return 'assignee_changed'
    return 'ready'


def view(tx,store,tenant_id,owner):
    config=store.get(tx,tenant_id)
    return {**{k:config[k] for k in PUBLIC},'state':state(tx,tenant_id,config,owner),
            'consent_token':store.consent_token(tx,tenant_id,owner)}


def save(tx,store,tenant,uid,body):
    config=validate(body)
    key,fingerprint,previous=replay(tx,store,tenant,uid,'automation-settings',body)
    if previous is not None: return previous  # A receipt never writes or renews consent.
    current=store.get(tx,tenant['id'])
    if body['revision']!=current['revision']: raise Conflict('SUPPORT_AUTOMATION_REVISION_CONFLICT')
    owner=persistence.tenants.lock_owner(tx,tenant['id'])
    if body.get('consent_token')!=store.consent_token(tx,tenant['id'],owner):
        raise Conflict('SUPPORT_AUTOMATION_CONSENT_CHANGED')
    target=config['assignee_id']
    if target: require_tenant_member(tx,{'id':target},tenant['id'])
    config.update(owner_id=uid,owner_revision=owner['revision'],
        owner_joined_at=persistence.tenants.membership_stamp(tx,tenant['id'],uid),
        assignee_joined_at=persistence.tenants.membership_stamp(tx,tenant['id'],target) if target else None)
    at=utc_timestamp()
    store.save(tx,tenant['id'],config,current['revision'],at)
    result={'automation':view(tx,store,tenant['id'],owner)}
    store.record(tx,tenant['id'],uid,key,fingerprint,result,at)
    write_audit(tx,{'id':uid},None,'tenant_support_automation_saved',dict(tenant_id=tenant['id'],
        revision=current['revision']+1,enabled=config['enabled']))
    return result


def check(tx,store,tenant_id,*,preview=False):
    owner=persistence.tenants.lock_owner(tx,tenant_id)
    config=store.get(tx,tenant_id)
    status=state(tx,tenant_id,config,owner)
    at=utc_timestamp()
    rows=[]
    if status=='ready':
        cutoff=(datetime.fromisoformat(at)-timedelta(minutes=config['delay_minutes'])).isoformat(timespec='microseconds')
        rows=store.candidates(tx,tenant_id,cutoff)
    if not preview:
        tenant={'id':tenant_id,'role':'owner'}
        for row in rows:
            body={'revision':row['revision'],'priority':'urgent'}
            if config['assignee_id']:body['assignee_id']=config['assignee_id']
            support.triage(tx,tenant,owner['user_id'],row['id'],body)
            store.escalated(tx,tenant_id,row,config['revision'],at)
            write_audit(tx,{'id':owner['user_id']},None,'tenant_support_auto_escalated',dict(
                tenant_id=tenant_id,ticket_id=row['id'],config_revision=config['revision'],due_at=row['due_at']))
        store.checked(tx,tenant_id,at,len(rows))
    return {'state':status,'processed':0 if preview else len(rows),
            'tickets':[{'id':row['id'],'due_at':row['due_at'],'revision':row['revision']} for row in rows]}


def attempt(tx,store,tenant_id,receipt=None):
    """Keep ownership lock through rollback and outcome recording."""
    persistence.tenants.lock_owner(tx,tenant_id)
    try:
        with tx.begin_nested():
            result=check(tx,store,tenant_id)
            if receipt:
                uid,key,fingerprint=receipt
                store.record(tx,tenant_id,uid,key,fingerprint,result,utc_timestamp())
        return result,False
    except Exception:
        store.failed(tx,tenant_id,utc_timestamp())
        return None,True


def manual(tx,store,tenant,uid,body):
    revision=body.get('revision')
    if type(revision) is not int or revision<0:
        raise InvalidInput('SUPPORT_AUTOMATION_REVISION_INVALID')
    key,fingerprint,previous=replay(tx,store,tenant,uid,'automation-run',body)
    if previous is not None:return previous,False
    if revision!=store.get(tx,tenant['id'])['revision']:
        raise Conflict('SUPPORT_AUTOMATION_REVISION_CONFLICT')
    return attempt(tx,store,tenant['id'],(uid,key,fingerprint))


def run_batch(engine,store,tenant_limit=25):
    """Finite pass; tenant failure cannot roll back another tenant's completion."""
    if type(tenant_limit) is not int or not 1<=tenant_limit<=100:
        raise InvalidInput('SUPPORT_AUTOMATION_LIMIT_INVALID')
    with engine.begin() as tx:ids=store.pending(tx,tenant_limit)
    result={'checked':0,'processed':0,'errors':0}
    for tenant_id in ids:
        try:
            with engine.begin() as tx:outcome,failed=attempt(tx,store,tenant_id)
            if failed:result['errors']+=1
            else:
                result['checked']+=1
                result['processed']+=outcome['processed']
        except Exception:
            # Database-wide failure may prevent an outcome marker. Never expose SQL parameters.
            result['errors']+=1
    return result
