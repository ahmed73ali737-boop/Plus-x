from fastapi import Request, Response
from app.application.tenant_ownership_setup import TenantOwnershipSetup


def install_tenant_ownership_setup_routes(app, engine, identify, repository):
    service = TenantOwnershipSetup(repository)

    @app.get('/api/admin/tenant-ownership-setup')
    def inventory(request: Request, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        with repository.snapshot(engine) as tx:
            actor, _ = identify(request, tx)
            return service.inspect(tx, actor)

    @app.post('/api/admin/tenant-ownership-setup/validate')
    def validate(body: dict, request: Request, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        with repository.snapshot(engine) as tx:
            actor, _ = identify(request, tx, True)
            return service.validate(tx, actor, body)

    @app.post('/api/admin/tenant-ownership-setup/export')
    def export(body: dict, request: Request, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        with repository.snapshot(engine) as tx:
            actor, _ = identify(request, tx, True)
            return service.validate(tx, actor, body, export=True)
