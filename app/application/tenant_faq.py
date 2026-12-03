import hashlib,json
from app.application.ports import persistence
from app.application.tenants import require_tenant_member,require_tenant_owner
from app.application.audit_service import write_audit
from app.domain.accounts import require_platform
from app.domain.tenants import require_active
from app.domain.tenant_closure import require_open
from app.domain import tenant_faq as rules
from app.domain.values import now


def scope(tenant_id): return 'tenant:'+tenant_id if tenant_id else 'platform'


def authorize(tx,user,tenant_id,write=False):
    if tenant_id:
        tenant=require_tenant_owner(tx,user,tenant_id,lock=write)
        if write:
            require_active(tenant);require_open(persistence.tenant_closure.get(tx,tenant_id))
    else: require_platform(user)


def manage(tx,user,tenant_id=None):
    authorize(tx,user,tenant_id)
    return rules.view(persistence.faq.get(tx,scope(tenant_id)))


def change(tx,user,tenant_id,body,operation):
    authorize(tx,user,tenant_id,True)
    items=rules.request(body,operation,platform=tenant_id is None)
    key=scope(tenant_id);store=persistence.faq
    row=store.lock(tx,key,tenant_id)
    fingerprint=hashlib.sha256(json.dumps([operation,body],sort_keys=True).encode()).hexdigest()
    old=store.receipt(tx,key,body['request_key'])
    if old:
        rules.same(old['fingerprint'],fingerprint)
        return {**rules.view(row),'applied_revision':old['revision'],'replayed':True}
    rules.same(row['revision'],body['revision'])
    values={'revision':row['revision']+1}
    if operation=='save': values['draft']=items
    else: values.update(published=row['draft'],published_revision=values['revision'],published_at=now())
    store.save(tx,key,values);store.add_receipt(tx,key,body['request_key'],fingerprint,values['revision'])
    write_audit(tx,user,None if tenant_id else 'platform',('tenant_' if tenant_id else '')+'faq_'+operation,
        {**({'tenant_id':tenant_id} if tenant_id else {}),'revision':values['revision']})
    return {**rules.view(store.get(tx,key)),'applied_revision':values['revision'],'replayed':False}


def published(tx,tenant_id,q,user=None):
    needle=rules.query(q)
    if tenant_id:
        if user: require_tenant_member(tx,user,tenant_id)
        elif not persistence.access.tenant_resource_authority(tx,tenant_id):
            return {'items':[],'published_revision':0}
    row=rules.view(persistence.faq.get(tx,scope(tenant_id)))
    items=[item for item in row['published'] if (user or item['audience']=='public') and
        (not needle or needle in ' '.join(item[k] for k in ('question','answer','category')).casefold())]
    return {'items':items,'published_revision':row['published_revision']}
