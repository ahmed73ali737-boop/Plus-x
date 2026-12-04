from app.application.ports import persistence
from app.domain import tenant_notifications as rules
from app.domain.errors import NotFound


def support_event(tx,tenant_id,actor_id,ticket,event_key,kind):
    assert kind in rules.KINDS and kind.startswith('support_')
    store=persistence.tenant_notifications
    store.revoke_assignments(tx,tenant_id,ticket)
    for recipient in store.support_recipients(tx,tenant_id,ticket):
        if recipient['user_id']!=actor_id:
            store.emit(tx,tenant_id,recipient,event_key,'support',kind,ticket['id'])


def billing_event(tx,tenant_id,actor_id,event_key,kind):
    assert kind in rules.KINDS and kind.startswith('billing_')
    store=persistence.tenant_notifications
    for recipient in store.billing_recipients(tx,tenant_id):
        store.emit(tx,tenant_id,recipient,event_key,'billing',kind,tenant_id)


def listing(tx,tenant,uid,before,limit,category,unread):
    return persistence.tenant_notifications.listing(tx,tenant['id'],uid,before,limit,category,unread)


def mark(tx,tenant,uid,ident,body):
    if not persistence.tenant_notifications.mark(tx,tenant['id'],uid,ident,rules.read(body)):
        raise NotFound('NOTIFICATION_NOT_FOUND')
    return {'ok':True}


def mark_batch(tx,tenant,uid,body):
    through,category=rules.batch(body)
    return persistence.tenant_notifications.mark_batch(tx,tenant['id'],uid,through,category)


def preferences(tx,tenant,uid,category=None,body=None):
    store=persistence.tenant_notifications
    if category is not None:
        rules.preference(category,body);store.set_preference(tx,tenant['id'],uid,category,body)
    return {'preferences':store.preferences(tx,tenant['id'],uid)}
