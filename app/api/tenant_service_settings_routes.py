from fastapi import APIRouter, Request
from app.application import tenant_service_settings


def install_tenant_service_settings_routes(app, engine, identify):
    router = APIRouter(prefix='/api/account/tenants/{tenant_id}/service-settings')
    @router.get('')
    def detail(tenant_id: str, request: Request):
        with engine.connect() as tx:
            user, _ = identify(request, tx)
            return tenant_service_settings.detail(tx, user, tenant_id)
    @router.put('')
    def update(tenant_id: str, body: dict, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return tenant_service_settings.update(tx, user, tenant_id, body)
    app.include_router(router)
