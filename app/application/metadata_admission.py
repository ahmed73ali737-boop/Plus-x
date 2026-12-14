"""Existing access contract for new local metadata work; no billing mutation."""
from app.application.ports import persistence
from app.domain.errors import Forbidden, fail
from app.domain.tenant_billing import access_contract
from app.domain.values import now


def require_new_metadata(tx, tenant_id, operation):
    """Caller has authenticated and locked tenant authority in this transaction.

    Configuration repair, historical reads, cancellation/rejection and expiry do
    not use this new-work gate. Receipt replay must happen before this function,
    after current authorization, to acknowledge an already completed operation.
    Unsubscribed policy snapshots are never implicitly extended or restarted.
    """
    if operation not in ('metadata_records', 'metadata_actions'):
        fail('ACCESS_POLICY_OPERATION_INVALID')
    subscription = persistence.tenant_billing.get(tx, tenant_id)
    if subscription is not None:
        if access_contract(subscription, now()) is None:
            fail('SUBSCRIPTION_INACTIVE', Forbidden)
        return
    from app.application.unsubscribed_policy import require_new
    require_new(tx, tenant_id, operation)
