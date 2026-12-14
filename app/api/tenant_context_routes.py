from fastapi import Request
from app.application import tenant_context


def install_tenant_context_routes(app, engine, identify):
    @app.get('/api/account/tenant-context')
    def current(request: Request):
        with engine.connect() as tx:
            user, _ = identify(request, tx)
            return tenant_context.current(tx, user)

    @app.put('/api/account/tenant-context')
    def select(body: dict, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return tenant_context.choose(tx, user, body)
