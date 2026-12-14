"""Existing access contract for new local metadata work; no billing mutation."""
from app.application.ports import persistence
from app.domain.metadata_authority import require_operation, require_subscription
from app.domain.values import now


def require_new_metadata(tx, tenant_id, operation):
    """Caller has authenticated and locked tenant authority in this transaction.

    Configuration repair, historical reads, cancellation/rejection and expiry do
    not use this new-work gate. Receipt replay must happen before this function,
    after current authorization, to acknowledge an already completed operation.
    Unsubscribed policy snapshots are never implicitly extended or restarted.
    """
    require_operation(operation)
    subscription = persistence.tenant_billing.get(tx, tenant_id)
    if subscription is not None:
        require_subscription(subscription, now())
        return
    from app.application.unsubscribed_policy import require_new
    require_new(tx, tenant_id, operation)
