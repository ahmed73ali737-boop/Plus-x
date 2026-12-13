from app.application import subscription_reactivation as service
from fastapi import Request


def install_subscription_reactivation_routes(app, engine, identify):
    @app.post('/api/account/tenants/{tenant_id}/billing/reactivation/preview')
    def preview(tenant_id: str, body: dict, request: Request):
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.preview(tx, actor, tenant_id, body)

    @app.post('/api/account/tenants/{tenant_id}/billing/reactivation/apply')
    def apply(tenant_id: str, body: dict, request: Request):
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.apply(tx, actor, tenant_id, body)
