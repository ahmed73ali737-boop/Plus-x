"""Explicit owner-operated notification dispatch. No automatic worker or send on save."""
from app.domain.errors import InvalidInput, Conflict
from app.domain.tenants import require_owner

CHANNELS=('email','sms','whatsapp')


def preferences(tx, store, tenant, uid, channel=None, body=None):
    if channel is not None:
        if channel not in CHANNELS or set(body)!={'enabled'} or type(body['enabled']) is not bool:
            raise InvalidInput('CHANNEL_CONSENT_INVALID')
        store.consent(tx,tenant['id'],uid,channel,body['enabled'])
    return {'preferences':store.preferences(tx,tenant['id'],uid)}


def action(tx, store, tenant, ident, body):
    require_owner(tenant)
    if set(body)!={'action'} or body['action'] not in ('cancel','retry'):
        raise InvalidInput('CHANNEL_ACTION_INVALID')
    if not store.action(tx,tenant['id'],ident,body['action']):
        raise Conflict('CHANNEL_ACTION_UNAVAILABLE')
    return {'ok':True}


def dispatch(engine, store, registry, tenant_id, authorize=None):
    with engine.begin() as tx:
        row=store.claim(tx,tenant_id)
    if row is None: return {'status':'empty'}
    with engine.begin() as tx:
        if authorize is not None: authorize(tx)
        destination=store.authorized_destination(tx,row,registry)
        try:
            outcome='cancelled' if destination is None else registry.deliver(row,destination)
        except Exception:
            outcome='unknown'
        if outcome not in ('accepted','rejected','unknown','cancelled','unconfigured'):
            outcome='unknown'
        return {'id':row['id'],'status':store.finish(tx,row,outcome)}
