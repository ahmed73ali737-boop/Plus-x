from fastapi import Request
from app.application import legal_consent_service as legal


def install_legal_consent_routes(app, engine, identify):
    @app.post('/api/public/legal-context')
    def public_context(body: dict):
        with engine.connect() as tx:
            return legal.current_context(tx, body)

    @app.get('/api/admin/sites/{sid}/legal-consent')
    def receipts(sid: str, request: Request, offset: int = 0, limit: int = 30):
        with engine.connect() as tx:
            user, _ = identify(request, tx)
            return legal.admin_receipts(tx, user, sid, offset, limit)

    @app.get('/api/admin/sites/{sid}/legal-consent/{ident}')
    def receipt(sid: str, ident: str, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            return legal.admin_receipt(tx, user, sid, ident)
