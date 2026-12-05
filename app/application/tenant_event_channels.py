"""One explicitly confirmed event transport; no background sends or implicit activation."""
import re
from app.domain import tenant_event_channels as rules
from app.domain.errors import InvalidInput,Conflict,NotFound

def configure(tx,store,registry,tid,uid,category,channel,body):
    rules.configuration(category,channel,body)
    if body['enabled'] and body['template_ref'] not in registry.event_templates(tid,channel).get(body['provider_ref'],[]):
        raise InvalidInput('EVENT_CHANNEL_TEMPLATE_NOT_PROVISIONED')
    result=store.configuration(tx,tid,category,channel,body)
    from app.application.audit_service import write_audit
    write_audit(tx,{'id':uid},None,'tenant_event_channel_policy_saved',
                dict(tenant_id=tid,revision=result['revision'],category=category,channel=channel))
    return {'policy':result}

def dispatch(engine,store,registry,tid,authorize,ident=None):
    with engine.begin() as tx:
        _,actor_id=authorize(tx)
        store.lock_users(tx,[actor_id])
        authorize(tx)
        row=store.claim(tx,tid,ident)
    if row is None:return {'status':'empty'}
    with engine.begin() as tx:
        _,actor_id=authorize(tx)
        store.lock_users(tx,[actor_id,row['user_id']])
        authorize(tx)
        destination=store.authorized_destination(tx,row,registry)
        result={'status':'cancelled'}
        if destination is not None:
            try:result=registry.deliver_event(row,destination)
            except Exception:result={'status':'unknown'}
        if not isinstance(result,dict):result={'status':'unknown'}
        outcome=result.get('status');receipt=result.get('receipt_ref')
        if outcome not in ('accepted','rejected','unknown','cancelled','unconfigured'):outcome='unknown'
        if outcome=='accepted' and (not isinstance(receipt,str) or re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/-]{0,159}',receipt) is None):
            outcome='unknown'
        return {'id':row['id'],'status':store.finish_event(tx,row,outcome,receipt if outcome=='accepted' else None)}


def receipt(tx,store,registry,tid,ident,authorize):
    row=store.receipt_row(tx,tid,ident)
    if row is None:raise NotFound('EVENT_CHANNEL_INTENT_NOT_FOUND')
    _,actor_id=authorize(tx)
    store.lock_users(tx,[actor_id,row['user_id']])
    authorize(tx)
    if row['state'] in ('delivered','undeliverable'):return {'id':ident,'status':row['state']}
    if row['state']!='accepted' or store.authorized_destination(tx,row,registry,receipt=True) is None:
        raise Conflict('EVENT_CHANNEL_RECEIPT_UNAVAILABLE')
    history=store.receipt_history(tx,tid,ident)
    if len(history)>=20:raise Conflict('EVENT_CHANNEL_RECEIPT_LIMIT')
    ref=store.receipt_reference(tx,ident)
    if not ref:raise Conflict('EVENT_CHANNEL_RECEIPT_UNAVAILABLE')
    try:result=registry.receipt_event(row,ref)
    except Exception:result={}
    outcome=result.get('status') if isinstance(result,dict) else None
    if outcome not in ('delivered','undeliverable','pending') or result.get('receipt_ref')!=ref:outcome='unknown'
    store.record_receipt(tx,row,outcome,ref)
    return {'id':ident,'status':outcome}
