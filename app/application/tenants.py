"""First-party tenant control plane. Membership grants no legacy resource permissions."""
from datetime import datetime, timedelta, timezone
from app.application.audit_service import write_audit
from app.application.ports import persistence
from app.core.security import digest, new_session_token
from app.domain import now, tenants as rules
from app.domain.values import new_id


def require_tenant_member(tx, user, tenant_id):
    return rules.membership(persistence.tenants.scope(tx,user['id'],tenant_id))


def require_tenant_owner(tx, user, tenant_id):
    return rules.require_owner(require_tenant_member(tx,user,tenant_id))


def create(tx, user, body):
    name, key = rules.creation_fields(body)
    row, added = persistence.tenants.create(tx,dict(id=new_id(),name=name,owner_user_id=user['id'],
                                                   request_key=key,created_at=now()))
    rules.require_same_creation(row['name'],name)
    if added:
        write_audit(tx,user,None,'tenant_created',{'tenant_id':row['id']})
    return {**row,'role':'owner'}


def detail(tx,user,tenant_id):
    tenant = require_tenant_member(tx,user,tenant_id)
    owner = tenant['role']=='owner'
    return {'tenant':tenant,'members':persistence.tenants.members(tx,tenant_id,None if owner else user['id']),
            'invitations':persistence.tenants.invitations(tx,tenant_id,now()) if owner else []}


def issue(tx,user,tenant_id):
    require_tenant_owner(tx,user,tenant_id)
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
    if not entry['accepted_by'] and entry['expires_at']>now():
        if not accept:
            return {'id':tenant_id,'name':entry['name'],'expires_at':entry['expires_at']}
        if persistence.tenants.claim(tx,hashed,user['id'],now()):
            persistence.tenants.join(tx,tenant_id,user['id'],now())
            write_audit(tx,user,None,'tenant_invitation_accepted',{'tenant_id':tenant_id})
            return require_tenant_member(tx,user,tenant_id)
        entry = persistence.tenants.invitation(tx,hashed)
    # Retry a lost acceptance acknowledgement only while membership still exists.
    rules.require_invitation(entry and entry['accepted_by']==user['id'] and accept)
    return require_tenant_member(tx,user,tenant_id)


def revoke(tx,user,tenant_id,invite_id):
    require_tenant_owner(tx,user,tenant_id)
    rules.require_invitation(persistence.tenants.revoke(tx,tenant_id,invite_id,now()))
    write_audit(tx,user,None,'tenant_invitation_revoked',{'tenant_id':tenant_id,'invitation_id':invite_id})


def remove(tx,user,tenant_id,target_id):
    tenant = require_tenant_member(tx,user,tenant_id)
    rules.require_removal_authority(tenant['role'],target_id==user['id'])
    rules.require_removed(persistence.tenants.remove_member(tx,tenant_id,target_id))
    write_audit(tx,user,None,'tenant_member_removed',{'tenant_id':tenant_id,'user_id':target_id})
