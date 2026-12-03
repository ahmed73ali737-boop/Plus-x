"""Explicit adapter hook. No adapter is installed and no external call runs by default.

An adapter must deduplicate by the durable outbox id. A successful provider call
followed by a lost acknowledgement can be retried after lease expiry.
"""
from datetime import datetime, timedelta, timezone
from app.application.ports import persistence
from app.domain.values import new_id


def deliver_one(engine, outbox_id, adapter=None):
    if adapter is None:
        return {'status':'unconfigured_adapter'}
    at=datetime.now(timezone.utc)
    token=new_id()
    with engine.begin() as tx:
        row=persistence.tenant_chat.claim(tx,outbox_id,token,at.isoformat(),(at+timedelta(seconds=60)).isoformat())
        if row is None:
            return {'status':'unavailable'}
    # The opaque reference is resolved inside the installed adapter, never here.
    # Payload is deliberately an id: adapters must apply recipient authorization
    # and resolve current message data using a separately provisioned service.
    try:
        accepted=adapter.deliver(dict(row),idempotency_key=row['id']) is True
    except Exception:
        accepted=False
    completed=datetime.now(timezone.utc)
    with engine.begin() as tx:
        recorded=persistence.tenant_chat.finish(tx,outbox_id,token,completed.isoformat(),
            None if accepted else (completed+timedelta(seconds=min(3600,30*2**min(row['attempts'],7)))).isoformat())
    return {'status':('delivered' if accepted else 'retry_pending') if recorded else 'lease_lost'}
