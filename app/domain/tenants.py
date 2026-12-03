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
