"""Declared subscriber profile and fenced, read-only billing delegation."""
from app.application.ports import persistence
from app.application.tenants import require_tenant_member,require_tenant_owner
from app.application.audit_service import write_audit
from app.domain import billing_party as rules
from app.domain.tenant_billing import check,key
from app.domain.commercial_plans import revision
from app.domain.tenants import require_active
from app.domain.tenant_closure import require_open
from app.domain.errors import NotFound
from app.domain.values import now,new_id


def require_reader(tx,user,tenant_id):
    """Actor row before tenant lock; active account/membership checked after waiting."""
    persistence.billing_party.lock_users(tx,[user['id']])
    ownership=persistence.tenants.lock_owner(tx,tenant_id)
    tenant=require_tenant_member(tx,user,tenant_id)
    if tenant['role']=='owner':
        return tenant,{'read':True,'manage':True,'source':'owner'}
    require_active(tenant)
    require_open(persistence.tenant_closure.get(tx,tenant_id))
    grant=persistence.billing_party.grant(tx,tenant_id,user['id'])
    rules.require_viewer(rules.grant_effective(grant,ownership,persistence.tenants.membership_stamp(tx,tenant_id,user['id'])))
    write_audit(tx,user,None,'tenant_billing_delegated_read',{'tenant_id':tenant_id,'user_id':user['id']})
    return tenant,{'read':True,'manage':False,'source':'delegated'}


def _owner(tx,user,tenant_id,target=None):
    persistence.billing_party.lock_users(tx,[user['id']]+([target] if target else []))
    ownership=persistence.tenants.lock_owner(tx,tenant_id)
    tenant=require_tenant_owner(tx,user,tenant_id)
    require_active(tenant)
    require_open(persistence.tenant_closure.get(tx,tenant_id))
    return ownership


def status(tx,user,tenant_id,after='',limit=50):
    tenant,permission=require_reader(tx,user,tenant_id)
    check(type(limit) is int and 1<=limit<=100,'BILLING_PARTY_LIMIT_INVALID')
    if after:rules.user_id(after)
    check(isinstance(after,str),'BILLING_PARTY_CURSOR_INVALID')
    store=persistence.billing_party
    result={'profile':store.get(tx,tenant_id),'billing_permissions':permission,'delegations':[],'next_after':None,
            'identity_status':'owner_declared_not_legally_verified','subscription_owner':'tenant','financial_policy':'unchanged'}
    if permission['manage']:
        ownership=persistence.tenants.lock_owner(tx,tenant_id)
        rows,result['next_after']=store.grants(tx,tenant_id,after,limit)
        result['delegations']=[{**row,'effective':rules.grant_effective(row,ownership,persistence.tenants.membership_stamp(tx,tenant_id,row['user_id']))} for row in rows]
    return result


def _replay(tx,tenant_id,request):
    saved=persistence.billing_party.receipt(tx,tenant_id,request['request_key'])
    if saved:
        check(saved['request']==request,'BILLING_PARTY_IDEMPOTENCY_CONFLICT')
        return saved['response']


def save_profile(tx,user,tenant_id,body):
    ownership=_owner(tx,user,tenant_id)
    request={'action':'profile','request_key':key(body.get('request_key')),'revision':revision(body.get('revision')),
             'profile':rules.value(body.get('profile')),'actor_id':user['id'],'owner_revision':ownership['revision']}
    previous=_replay(tx,tenant_id,request)
    if previous is not None:return previous
    store=persistence.billing_party;current=store.get(tx,tenant_id)
    check((current['revision'] if current else 0)==request['revision'],'BILLING_PARTY_REVISION_CONFLICT')
    profile={'id':current['id'] if current else new_id(),'tenant_id':tenant_id,'revision':request['revision']+1,
             'data':request['profile'],'updated_at':now(),'updated_by':user['id'],'verification':'owner_declared'}
    store.save(tx,tenant_id,profile)
    response={'profile':profile}
    store.add_receipt(tx,tenant_id,request['request_key'],{'request':request,'response':response})
    write_audit(tx,user,None,'tenant_billing_party_saved',{'tenant_id':tenant_id,'revision':profile['revision']})
    return response


def delegate(tx,user,tenant_id,body):
    target=rules.user_id(body.get('user_id'))
    ownership=_owner(tx,user,tenant_id,target)
    check(target!=user['id'],'BILLING_DELEGATE_OWNER_REDUNDANT')
    check(type(body.get('enabled')) is bool,'BILLING_DELEGATE_MODE_INVALID')
    request={'action':'delegate','request_key':key(body.get('request_key')),'revision':revision(body.get('revision')),
             'user_id':target,'enabled':body['enabled'],'actor_id':user['id'],'owner_revision':ownership['revision']}
    previous=_replay(tx,tenant_id,request)
    if previous is not None:return previous
    store=persistence.billing_party;current=store.grant(tx,tenant_id,target)
    check((current['revision'] if current else 0)==request['revision'],'BILLING_PARTY_REVISION_CONFLICT')
    stamp=persistence.tenants.membership_stamp(tx,tenant_id,target)
    if request['enabled']:
        check(stamp is not None,'BILLING_DELEGATE_MEMBER_REQUIRED',NotFound)
        grant={'user_id':target,'revision':request['revision']+1,'scope':'billing_read',
               'owner_id':user['id'],'owner_revision':ownership['revision'],'member_stamp':stamp,
               'created_at':now(),'revoked_at':None}
    else:
        check(current is not None,'BILLING_DELEGATE_NOT_FOUND',NotFound)
        grant={**current,'revision':request['revision']+1,'revoked_at':now(),'revoked_by':user['id']}
    store.save_grant(tx,tenant_id,target,grant)
    response={'delegation':grant}
    store.add_receipt(tx,tenant_id,request['request_key'],{'request':request,'response':response})
    write_audit(tx,user,None,'tenant_billing_view_granted' if request['enabled'] else 'tenant_billing_view_revoked',{'tenant_id':tenant_id,'user_id':target,'revision':grant['revision']})
    return response


def invoice_snapshot(tx,tenant_id):
    """New financial documents only. Missing legacy parties remain absent."""
    profile=persistence.billing_party.get(tx,tenant_id)
    if profile is None:return None
    return {'id':profile['id'],'tenant_id':tenant_id,'revision':profile['revision'],'data':dict(profile['data']),
            'verification':profile['verification'],'profile_updated_at':profile['updated_at']}


def delegation(tx,user,tenant_id,target):
    target=rules.user_id(target)
    ownership=_owner(tx,user,tenant_id,target)
    row=persistence.billing_party.grant(tx,tenant_id,target)
    return {'delegation':None if row is None else {**row,'effective':rules.grant_effective(row,ownership,persistence.tenants.membership_stamp(tx,tenant_id,target))}}
