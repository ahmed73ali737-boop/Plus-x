from fastapi import APIRouter, Query, Request
from app.application import subscription_reminders as reminders


def install_subscription_reminder_routes(app, engine, identify):
    from app.infrastructure.persistence.subscription_reminder_repository import SqlSubscriptionReminders
    store = SqlSubscriptionReminders()
    router = APIRouter(prefix='/api/account/tenants/{tenant_id}/subscription-reminders')

    @router.get('')
    def detail(tenant_id: str, request: Request, after: str = '', limit: int = Query(25, ge=1, le=100)):
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            return reminders.detail(tx, user, tenant_id, store, after, limit)

    @router.put('')
    def update(tenant_id: str, request: Request, body: dict):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return reminders.update(tx, user, tenant_id, body, store)

    app.include_router(router)
