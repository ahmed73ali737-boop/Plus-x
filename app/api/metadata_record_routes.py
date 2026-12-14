"""Session/CSRF HTTP boundary for the tenant metadata record workbench."""
from fastapi import Query, Request, Response

from app.application import metadata_access, metadata_records
from app.domain.errors import InvalidInput

PREFIX = '/api/account/tenants/{tenant_id}/metadata'
PRIVATE = 'private, no-store'


def _queries(request, allowed=()):
    keys = [key for key, _value in request.query_params.multi_items()]
    if len(keys) != len(set(keys)) or set(keys) - set(allowed):
        raise InvalidInput('METADATA_QUERY_INVALID')


def install_metadata_record_routes(app, engine, identify):
    @app.post(PREFIX + '/records-import-preview')
    def preview_import(tenant_id: str, body: dict, request: Request, response: Response):
        response.headers['Cache-Control'] = PRIVATE
        _queries(request)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            result = metadata_records.import_records(tx, user, tenant_id, body, preview=True)
            # Exercise every creation rule and aggregate quota, discard all effects.
            tx.rollback()
            return result

    @app.post(PREFIX + '/records-import')
    def apply_import(tenant_id: str, body: dict, request: Request, response: Response):
        response.headers['Cache-Control'] = PRIVATE
        _queries(request)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return metadata_records.import_records(tx, user, tenant_id, body, preview=False)

    @app.get(PREFIX + '/records')
    def listing(tenant_id: str, request: Request, response: Response,
                definition_id: str | None = Query(None, max_length=64), state: str | None = Query(None, max_length=64),
                q: str = Query('', max_length=120), offset: int = Query(0, ge=0, le=5000),
                limit: int = Query(50, ge=1, le=100)):
        response.headers['Cache-Control'] = PRIVATE
        _queries(request, ('definition_id', 'state', 'q', 'offset', 'limit'))
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return metadata_records.listing(tx, user, tenant_id, definition_id=definition_id,
                                             state=state, q=q, offset=offset, limit=limit)

    @app.get(PREFIX + '/records-summary')
    def summary(tenant_id: str, request: Request, response: Response,
                definition_id: str | None = Query(None, max_length=64), state: str | None = Query(None, max_length=64),
                q: str = Query('', max_length=120)):
        response.headers['Cache-Control'] = PRIVATE
        _queries(request, ('definition_id', 'state', 'q'))
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return metadata_records.summary(tx, user, tenant_id, definition_id=definition_id, state=state, q=q)

    @app.get(PREFIX + '/records-export', response_class=Response, responses={200: {
        'description': 'Bounded UTF-8 CSV of the current authorized record projection.',
        'content': {'text/csv': {'schema': {'type': 'string'}}}}})
    def export(tenant_id: str, request: Request,
               definition_id: str | None = Query(None, max_length=64), state: str | None = Query(None, max_length=64),
               q: str = Query('', max_length=120)):
        _queries(request, ('definition_id', 'state', 'q'))
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            payload = metadata_records.export_csv(tx, user, tenant_id, definition_id=definition_id, state=state, q=q)
        return Response(payload, media_type='text/csv; charset=utf-8', headers={
            'Cache-Control': PRIVATE, 'Content-Disposition': 'attachment; filename="metadata-records.csv"',
            'X-Content-Type-Options': 'nosniff'})

    @app.get(PREFIX + '/references')
    def references(tenant_id: str, request: Request, response: Response,
                   kind: str = Query(..., max_length=16), definition_id: str | None = Query(None, max_length=64),
                   q: str = Query('', max_length=120), record_id: str | None = Query(None, max_length=64)):
        response.headers['Cache-Control'] = PRIVATE
        _queries(request, ('kind', 'definition_id', 'record_id', 'q'))
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return metadata_records.references(tx, user, tenant_id, kind=kind, definition_id=definition_id, q=q, record_id=record_id)

    @app.post(PREFIX + '/records')
    def create(tenant_id: str, body: dict, request: Request, response: Response):
        response.headers['Cache-Control'] = PRIVATE
        _queries(request)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return metadata_records.create(tx, user, tenant_id, body)

    @app.get(PREFIX + '/records/{record_id}')
    def detail(tenant_id: str, record_id: str, request: Request, response: Response):
        response.headers['Cache-Control'] = PRIVATE
        _queries(request)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return metadata_records.detail(tx, user, tenant_id, record_id)

    @app.get(PREFIX + '/records/{record_id}/history')
    def history(tenant_id: str, record_id: str, request: Request, response: Response,
                before: int | None = Query(None, ge=1), limit: int = Query(50, ge=1, le=100)):
        response.headers['Cache-Control'] = PRIVATE
        _queries(request, ('before', 'limit'))
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return metadata_records.history(tx, user, tenant_id, record_id, before=before, limit=limit)

    @app.patch(PREFIX + '/records/{record_id}')
    def update(tenant_id: str, record_id: str, body: dict, request: Request, response: Response):
        response.headers['Cache-Control'] = PRIVATE
        _queries(request)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return metadata_records.mutate(tx, user, tenant_id, record_id, body, 'update')

    def command(action):
        def execute(tenant_id: str, record_id: str, body: dict, request: Request, response: Response):
            response.headers['Cache-Control'] = PRIVATE
            _queries(request)
            with engine.begin() as tx:
                user = metadata_access.request_actor(identify, request, tx, True)
                return metadata_records.mutate(tx, user, tenant_id, record_id, body, action)
        execute.__name__ = 'metadata_record_' + action
        return execute

    for path, action in (('assign', 'assign'), ('comments', 'comment'), ('archive', 'archive'),
                         ('actions', 'actions'), ('decision', 'decision'), ('cancel', 'cancel'), ('expire', 'expire')):
        app.post(PREFIX + '/records/{record_id}/' + path)(command(action))
