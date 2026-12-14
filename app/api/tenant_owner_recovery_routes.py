"""Account-party and independent platform-review surfaces for recovery cases."""
from fastapi import Query, Request, Response
from app.application.tenant_owner_recovery import TenantOwnerRecovery

ACCOUNT = '/api/account/tenants/{tenant_id}/owner-recovery'
ADMIN = '/api/admin/tenant-owner-recovery'
PRIVATE = {'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'}


def install_tenant_owner_recovery_routes(app, engine, identify, repository):
    service = TenantOwnerRecovery(repository)

    @app.get(ACCOUNT)
    def member_list(tenant_id: str, request: Request, response: Response,
                    offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100), status: str | None = None):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx)
            return service.listing(tx, actor, tenant_id=tenant_id, offset=offset, limit=limit, status=status)

    @app.post(ACCOUNT)
    def create(tenant_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.create(tx, actor, tenant_id, body)

    @app.get(ACCOUNT + '/{case_id}')
    def member_detail(tenant_id: str, case_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx)
            return service.detail(tx, actor, case_id, tenant_id=tenant_id)

    @app.post(ACCOUNT + '/{case_id}/accept')
    def accept(tenant_id: str, case_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.accept(tx, actor, tenant_id, case_id, body)

    @app.post(ACCOUNT + '/{case_id}/cancel')
    def cancel(tenant_id: str, case_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.cancel(tx, actor, tenant_id, case_id, body)

    @app.post(ACCOUNT + '/{case_id}/acknowledge')
    def acknowledge(tenant_id: str, case_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.acknowledge(tx, actor, tenant_id, case_id, body)

    @app.post(ACCOUNT + '/{case_id}/object')
    def object_case(tenant_id: str, case_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.object(tx, actor, tenant_id, case_id, body)

    @app.post(ACCOUNT + '/{case_id}/expire')
    def member_expire(tenant_id: str, case_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.retire(tx, actor, case_id, body, tenant_id=tenant_id, action='expire')

    @app.post(ACCOUNT + '/{case_id}/invalidate')
    def member_invalidate(tenant_id: str, case_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.retire(tx, actor, case_id, body, tenant_id=tenant_id, action='invalidate')

    @app.get(ADMIN)
    def platform_list(request: Request, response: Response, offset: int = Query(0, ge=0),
                      limit: int = Query(30, ge=1, le=100), status: str | None = None):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx)
            return service.listing(tx, actor, platform=True, offset=offset, limit=limit, status=status)

    @app.get(ADMIN + '/{case_id}')
    def platform_detail(case_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx)
            return service.detail(tx, actor, case_id, platform=True)

    @app.post(ADMIN + '/{case_id}/evidence')
    def evidence(case_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.evidence(tx, actor, case_id, body)

    @app.post(ADMIN + '/{case_id}/approve')
    def approve(case_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.approve(tx, actor, case_id, body)

    @app.post(ADMIN + '/{case_id}/reject')
    def reject(case_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.reject(tx, actor, case_id, body)

    @app.post(ADMIN + '/{case_id}/notice')
    def notice(case_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.notice(tx, actor, case_id, body)

    @app.post(ADMIN + '/{case_id}/open-window')
    def open_window(case_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.open_window(tx, actor, case_id, body)

    @app.get(ADMIN + '/{case_id}/apply-preview')
    def apply_preview(case_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx)
            return service.apply_preview(tx, actor, case_id)

    @app.post(ADMIN + '/{case_id}/apply')
    def apply(case_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.apply(tx, actor, case_id, body)

    @app.post(ADMIN + '/{case_id}/expire')
    def platform_expire(case_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.retire(tx, actor, case_id, body, platform=True, action='expire')

    @app.post(ADMIN + '/{case_id}/invalidate')
    def platform_invalidate(case_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return service.retire(tx, actor, case_id, body, platform=True, action='invalidate')
