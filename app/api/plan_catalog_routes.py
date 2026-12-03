from fastapi import Query, Request

from app.application import plan_catalog
from app.application.ports import persistence
from app.domain.accounts import require_platform
from app.domain.commercial_plans import CURRENCIES, FEATURES
from app.domain.errors import NotFound, fail


def install_plan_catalog_routes(app, engine, identify):
    @app.get('/api/public/commercial/plans')
    def public_catalog(limit: int = Query(20, ge=1, le=100),
                       after: str = Query('', max_length=48, pattern=r'^[a-z0-9-]*$')):
        with engine.connect() as tx:
            return plan_catalog.public_catalog(tx, limit=limit, after=after)

    def platform(tx, request, *, mutation=False):
        actor, _ = identify(request, tx, mutation)
        require_platform(actor)
        return actor

    @app.get('/api/admin/commercial/plans')
    def catalog(request: Request):
        with engine.connect() as tx:
            platform(tx, request)
            return {'plans':persistence.plan_catalog.list(tx), 'currencies':CURRENCIES, 'features':FEATURES}

    @app.put('/api/admin/commercial/plans/{code}')
    def save(code: str, body: dict, request: Request):
        with engine.begin() as tx:
            actor = platform(tx, request, mutation=True)
            return plan_catalog.save_draft(tx, actor, code, body)

    @app.post('/api/admin/commercial/plans/{code}/publish')
    def publish(code: str, body: dict, request: Request):
        with engine.begin() as tx:
            actor = platform(tx, request, mutation=True)
            return plan_catalog.publish(tx, actor, code, body)

    @app.get('/api/admin/commercial/plans/{code}/versions')
    def history(code: str, request: Request):
        with engine.connect() as tx:
            platform(tx, request)
            return {'versions':persistence.plan_catalog.history(tx, code)}

    @app.get('/api/admin/commercial/plans/{code}/versions/{version}')
    def snapshot(code: str, version: int, request: Request):
        with engine.connect() as tx:
            platform(tx, request)
            record = persistence.plan_catalog.version(tx, code, version)
            if record is None:
                fail('PLAN_VERSION_NOT_FOUND', NotFound)
            return record
