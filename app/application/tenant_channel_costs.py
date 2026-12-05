from app.domain import tenant_channel_costs as rules
from app.domain.errors import InvalidInput
from app.application.audit_service import write_audit

def audit(tx,uid,tid,action,ident):
    write_audit(tx,{'id':uid},None,'tenant_channel_cost_'+action,dict(tenant_id=tid,record_id=ident))

def publish(tx,store,tid,uid,body):
    result=store.publish(tx,tid,uid,rules.rate(body));audit(tx,uid,tid,'rate',result['id']);return {'rate':result}

def record(tx,store,tid,uid,body):
    result,created=store.record(tx,tid,uid,rules.usage(body))
    if created:audit(tx,uid,tid,'usage',result['id'])
    return {'usage':result}

def correct(tx,store,tid,uid,ident,body):
    result=store.correct(tx,tid,uid,ident,rules.correction(body));audit(tx,uid,tid,'correction',ident);return {'usage':result}

def preview(tx,store,tid,body):return store.preview(tx,tid,rules.invoice(body))

def map_line(tx,store,tid,uid,ident,body):
    result=store.map_line(tx,tid,uid,ident,rules.mapping(body));audit(tx,uid,tid,'mapping',ident);return result

def commit(tx,store,tid,uid,body):
    rules.fields(body,('invoice','preview_token','confirm_import'))
    if body['confirm_import'] is not True:raise InvalidInput('CHANNEL_COST_CONFIRMATION_REQUIRED')
    rules.reference(body['preview_token'],64)
    result,created=store.commit(tx,tid,uid,rules.invoice(body['invoice']),body['preview_token'])
    if created:audit(tx,uid,tid,'invoice',result['id'])
    return {'invoice':result}
