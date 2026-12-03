"""First-party tenant control plane. Membership grants no legacy resource permissions."""
from datetime import datetime, timedelta, timezone
from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.core.security import digest, new_session_token
from app.domain import now, tenants as rules
from app.domain.values import new_id
from app.domain import tenant_closure as closure_rules
from app.domain import tenant_service_settings as service_settings_rules


def require_tenant_member(tx, user, tenant_id, lock=False):
    if lock:
        persistence.tenants.lock_owner(tx,tenant_id)
    return rules.membership(persistence.tenants.scope(tx,user['id'],tenant_id))


def require_tenant_owner(tx, user, tenant_id, lock=False):
    return rules.require_owner(require_tenant_member(tx,user,tenant_id,lock))


def create(tx, user, body):
    name, key = rules.creation_fields(body)
    row, added = persistence.tenants.create(tx,dict(id=new_id(),name=name,owner_user_id=user['id'],
                                                   request_key=key,created_at=now()))
    rules.require_same_creation(row['name'],name)
    if added:
        write_audit(tx,user,None,'tenant_created',{'tenant_id':row['id']})
    scope = persistence.tenants.scope(tx,user['id'],row['id'])
    return dict(scope[0]) if scope else {**row,'role':None}


def detail(tx,user,tenant_id):
    tenant = require_tenant_member(tx,user,tenant_id)
    owner = tenant['role']=='owner'
    offer = persistence.tenants.pending_transfer(tx,tenant_id,now())
    visible = offer and (owner or offer['to_user_id']==user['id'])
    return {'service_settings':service_settings_rules.view(persistence.tenant_service_settings.get(tx,tenant_id)) if owner else None,
            'closure':closure_rules.view(persistence.tenant_closure.get(tx,tenant_id),now()) if owner else None, 'ownership_transfer':rules.transfer_view(offer,now()) if visible else None,
            'tenant':tenant,'members':persistence.tenants.members(tx,tenant_id,None if owner else user['id']),
            'invitations':persistence.tenants.invitations(tx,tenant_id,now()) if owner else []}


def issue(tx,user,tenant_id):
    rules.require_active(require_tenant_owner(tx,user,tenant_id,lock=True))
    token = new_session_token()
    expires = (datetime.now(timezone.utc)+timedelta(days=1)).isoformat()
    invite_id = new_id()
    persistence.tenants.issue(tx,dict(id=invite_id,tenant_id=tenant_id,token_digest=digest(token),expires_at=expires))
    write_audit(tx,user,None,'tenant_invitation_created',{'tenant_id':tenant_id,'invitation_id':invite_id})
    return {'id':invite_id,'token':token,'expires_at':expires}


def invitation(tx,user,token,accept):
    hashed = digest(rules.token_value(token))
    entry = persistence.tenants.invitation(tx,hashed)
    rules.require_invitation(entry and not entry['revoked_at'])
    tenant_id = entry['tenant_id']
    if accept:
        persistence.tenants.lock_owner(tx,tenant_id)
        entry = persistence.tenants.invitation(tx,hashed)
        rules.require_invitation(entry and not entry['revoked_at'])
    rules.require_active(entry)
    if not entry['accepted_by'] and entry['expires_at']>now():
        if not accept:
            return {'id':tenant_id,'name':entry['name'],'expires_at':entry['expires_at']}
        if persistence.tenants.claim(tx,hashed,user['id'],now()):
            from app.application.tenant_billing import reserve
            reserve(tx,tenant_id,'users',user['id'])
            persistence.tenants.join(tx,tenant_id,user['id'],now())
            write_audit(tx,user,None,'tenant_invitation_accepted',{'tenant_id':tenant_id})
            return require_tenant_member(tx,user,tenant_id)
        entry = persistence.tenants.invitation(tx,hashed)
    # Retry a lost acceptance acknowledgement only while membership still exists.
    rules.require_invitation(entry and entry['accepted_by']==user['id'] and accept)
    return require_tenant_member(tx,user,tenant_id)


def revoke(tx,user,tenant_id,invite_id):
    require_tenant_owner(tx,user,tenant_id,lock=True)
    rules.require_invitation(persistence.tenants.revoke(tx,tenant_id,invite_id,now()))
    write_audit(tx,user,None,'tenant_invitation_revoked',{'tenant_id':tenant_id,'invitation_id':invite_id})


def remove(tx,user,tenant_id,target_id):
    tenant = require_tenant_member(tx,user,tenant_id,lock=True)
    rules.require_removal_authority(tenant['role'],target_id==user['id'])
    rules.require_removed(persistence.tenants.remove_member(tx,tenant_id,target_id))
    from app.application.tenant_billing import release
    release(tx,tenant_id,'users',target_id)
    write_audit(tx,user,None,'tenant_member_removed',{'tenant_id':tenant_id,'user_id':target_id})


def propose_transfer(tx,user,tenant_id,body):
    store = persistence.tenants
    ownership = store.lock_owner(tx,tenant_id)
    require_tenant_member(tx,user,tenant_id)
    target,key = rules.transfer_fields(body)
    # The durable receipt remains replayable by its original proposer after
    # acceptance, but never performs a second ownership mutation.
    existing = store.transfer_by_key(tx,tenant_id,user['id'],key)
    if existing:
        rules.transfer_conflict(existing['to_user_id'] != target)
        return {'transfer':rules.transfer_view(existing,now())}
    require_tenant_owner(tx,user,tenant_id)
    rules.require_active(ownership)
    rules.transfer_conflict(target==user['id'])
    require_tenant_member(tx,{'id':target},tenant_id)
    stamp = store.membership_stamp(tx,tenant_id,target)
    at = now()
    rules.transfer_conflict(store.pending_transfer(tx,tenant_id,at) is not None)
    row = dict(id=new_id(),tenant_id=tenant_id,from_user_id=user['id'],to_user_id=target,
               target_joined_at=stamp,owner_revision=ownership['revision'],request_key=key,
               created_at=at,expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
               accepted_at=None,cancelled_at=None)
    store.add_transfer(tx,row)
    write_audit(tx,user,None,'tenant_ownership_proposed',dict(tenant_id=tenant_id,transfer_id=row['id'],
                from_user_id=user['id'],to_user_id=target))
    return {'transfer':rules.transfer_view(row,at)}


def accept_transfer(tx,user,tenant_id,ident):
    store = persistence.tenants
    ownership = store.lock_owner(tx,tenant_id)
    require_tenant_member(tx,user,tenant_id)
    row = rules.require_transfer(store.transfer(tx,tenant_id,ident))
    rules.require_nominee(row,user['id'])
    rules.transfer_conflict(store.membership_stamp(tx,tenant_id,user['id']) != row['target_joined_at'])
    if row['accepted_at']:
        return
    rules.require_active(ownership)
    at = now()
    rules.transfer_conflict(row['cancelled_at'] is not None or row['expires_at']<=at or
                            ownership['revision']!=row['owner_revision'] or
                            ownership['user_id']!=row['from_user_id'])
    store.accept_transfer(tx,row,at)
    write_audit(tx,user,None,'tenant_ownership_accepted',dict(tenant_id=tenant_id,transfer_id=ident,
                from_user_id=row['from_user_id'],to_user_id=row['to_user_id']))


def cancel_transfer(tx,user,tenant_id,ident):
    store = persistence.tenants
    store.lock_owner(tx,tenant_id)
    require_tenant_member(tx,user,tenant_id)
    row = rules.require_transfer(store.transfer(tx,tenant_id,ident))
    require_tenant_owner(tx,user,tenant_id)
    if row['cancelled_at']:
        return
    rules.transfer_conflict(row['accepted_at'] is not None or row['expires_at']<=now())
    store.cancel_transfer(tx,ident,now())
    write_audit(tx,user,None,'tenant_ownership_cancelled',dict(tenant_id=tenant_id,transfer_id=ident))


def lifecycle(tx, user, tenant_id, body):
    tenant = require_tenant_owner(tx,user,tenant_id,lock=True)
    state, revision = rules.lifecycle_fields(body)
    if state == 'active':
        from app.domain.tenant_closure import require_open
        require_open(persistence.tenant_closure.get(tx,tenant_id))
    if rules.lifecycle_change(tenant,state,revision):
        persistence.tenants.set_lifecycle(tx,tenant_id,state)
        write_audit(tx,user,None,'tenant_suspended' if state=='suspended' else 'tenant_resumed',
                    {'tenant_id':tenant_id,'revision':tenant['state_revision']+1})
    return {'tenant':require_tenant_member(tx,user,tenant_id)}
