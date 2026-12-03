"""Authorization and input rules for first-party tenant spaces."""
import re

from app.domain import Conflict, Forbidden, NotFound, fail, text


def membership(rows):
    if not rows:
        fail('TENANT_NOT_FOUND', NotFound)
    return dict(rows[0])


def require_owner(tenant):
    if tenant['role'] != 'owner':
        fail('TENANT_OWNER_REQUIRED', Forbidden)
    return tenant


def creation_fields(body):
    name = text(body.get('name'), 160, True)
    key = body.get('request_key')
    if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{32,80}', key):
        fail('TENANT_REQUEST_KEY_INVALID')
    return name, key


def require_same_creation(original_name, supplied_name):
    if original_name != supplied_name:
        fail('TENANT_CREATION_CONFLICT', Conflict)


def token_value(token):
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        fail('TENANT_INVITATION_UNAVAILABLE', NotFound)
    return token


def require_invitation(available):
    if not available:
        fail('TENANT_INVITATION_UNAVAILABLE', NotFound)


def require_removal_authority(role, self_removal):
    if role == 'owner' and self_removal:
        fail('TENANT_OWNER_CANNOT_LEAVE', Conflict)
    if role != 'owner' and not self_removal:
        fail('TENANT_OWNER_REQUIRED', Forbidden)


def require_removed(count):
    if not count:
        fail('TENANT_MEMBER_NOT_FOUND', NotFound)


def transfer_fields(body):
    _, key = creation_fields({'name':'transfer','request_key':body.get('request_key')})
    target = text(body.get('target_user_id'),64,True)
    return target,key


def require_transfer(row):
    if not row:
        fail('TENANT_TRANSFER_NOT_FOUND',NotFound)
    return row


def transfer_conflict(condition):
    if condition:
        fail('TENANT_TRANSFER_CONFLICT',Conflict)


def require_nominee(row, uid):
    if row['to_user_id'] != uid:
        fail('TENANT_TRANSFER_NOMINEE_REQUIRED',Forbidden)


def transfer_view(row, at):
    status = ('accepted' if row['accepted_at'] else 'cancelled' if row['cancelled_at']
              else 'expired' if row['expires_at'] <= at else 'pending')
    return {**{k:row[k] for k in ('id','from_user_id','to_user_id','expires_at')},'status':status}


def require_active(tenant):
    if tenant['state'] != 'active':
        fail('TENANT_SUSPENDED', Forbidden)


def lifecycle_fields(body):
    state, revision = body.get('state'), body.get('revision')
    if state not in ('active', 'suspended') or type(revision) is not int or not 1 <= revision <= 2147483647:
        fail('TENANT_STATE_INVALID')
    return state, revision


def lifecycle_change(tenant, state, revision):
    current = tenant['state_revision']
    if tenant['state'] == state and revision in (current, current - 1):
        return False
    if revision != current:
        fail('TENANT_STATE_REVISION_CONFLICT', Conflict)
    return True
