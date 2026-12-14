"""Authenticated local definition workbench; all commands share the session/CSRF gate."""
from fastapi import APIRouter, Path, Query, Request

from app.application import metadata_definitions as definitions
from app.application.metadata_access import request_actor
from app.domain.errors import fail


def install_metadata_definition_routes(app, engine, identify):
    router = APIRouter(prefix='/api/account/tenants/{tenant_id}/metadata')

    def actor(request, tx, write=False, allowed_query=()):
        names = [key for key, _value in request.query_params.multi_items()]
        if any(name not in allowed_query for name in names) or len(names) != len(set(names)):
            fail('METADATA_QUERY_INVALID')
        return request_actor(identify, request, tx, write)

    @router.get('/templates')
    def metadata_definition_templates(tenant_id: str, request: Request):
        with engine.begin() as tx:
            return definitions.templates(tx, actor(request, tx), tenant_id)

    @router.get('/definitions')
    def metadata_definition_list(tenant_id: str, request: Request):
        with engine.begin() as tx:
            return definitions.listing(tx, actor(request, tx), tenant_id)

    @router.post('/definitions')
    def metadata_definition_create(tenant_id: str, body: dict, request: Request):
        with engine.begin() as tx:
            return definitions.create(tx, actor(request, tx, True), tenant_id, body)

    @router.get('/definitions/{definition_id}')
    def metadata_definition_detail(tenant_id: str, definition_id: str, request: Request):
        with engine.begin() as tx:
            return definitions.detail(tx, actor(request, tx), tenant_id, definition_id)

    @router.put('/definitions/{definition_id}')
    def metadata_definition_save(tenant_id: str, definition_id: str, body: dict, request: Request):
        with engine.begin() as tx:
            return definitions.save(tx, actor(request, tx, True), tenant_id, definition_id, body)

    @router.post('/definitions/{definition_id}/submit')
    def metadata_definition_submit(tenant_id: str, definition_id: str, body: dict, request: Request):
        with engine.begin() as tx:
            return definitions.submit(tx, actor(request, tx, True), tenant_id, definition_id, body)

    @router.post('/definitions/{definition_id}/decision')
    def metadata_definition_decision(tenant_id: str, definition_id: str, body: dict, request: Request):
        with engine.begin() as tx:
            return definitions.decision(tx, actor(request, tx, True), tenant_id, definition_id, body)

    @router.post('/definitions/{definition_id}/withdraw')
    def metadata_definition_withdraw(tenant_id: str, definition_id: str, body: dict, request: Request):
        with engine.begin() as tx:
            return definitions.withdraw(tx, actor(request, tx, True), tenant_id, definition_id, body)

    @router.post('/definitions/{definition_id}/archive')
    def metadata_definition_archive(tenant_id: str, definition_id: str, body: dict, request: Request):
        with engine.begin() as tx:
            return definitions.archive(tx, actor(request, tx, True), tenant_id, definition_id, body)

    @router.get('/definitions/{definition_id}/schema')
    def metadata_definition_schema(tenant_id: str, definition_id: str, request: Request):
        with engine.begin() as tx:
            return definitions.portable(tx, actor(request, tx), tenant_id, definition_id)

    @router.get('/definitions/{definition_id}/versions')
    def metadata_definition_versions(tenant_id: str, definition_id: str, request: Request,
                                     before: int | None = Query(None, ge=1, le=2147483647),
                                     limit: int = Query(20, ge=1, le=50)):
        with engine.begin() as tx:
            user = actor(request, tx, allowed_query=('before', 'limit'))
            return definitions.versions_history(tx, user, tenant_id, definition_id, before=before, limit=limit)

    @router.get('/definitions/{definition_id}/versions/{version}')
    def metadata_definition_version(tenant_id: str, definition_id: str, request: Request,
                                    version: int = Path(..., ge=1, le=2147483647)):
        with engine.begin() as tx:
            return definitions.published_version(tx, actor(request, tx), tenant_id, definition_id, version)

    @router.get('/definitions/{definition_id}/reviews')
    def metadata_definition_reviews(tenant_id: str, definition_id: str, request: Request,
                                    before: int | None = Query(None, ge=1, le=2147483647),
                                    limit: int = Query(50, ge=1, le=100)):
        with engine.begin() as tx:
            user = actor(request, tx, allowed_query=('before', 'limit'))
            return definitions.reviews_history(tx, user, tenant_id, definition_id, before=before, limit=limit)

    app.include_router(router)
