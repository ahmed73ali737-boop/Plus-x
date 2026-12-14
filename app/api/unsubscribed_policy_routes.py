from fastapi import Request
from app.application import unsubscribed_policy as policy


def install_unsubscribed_policy_routes(app, engine, identify):
    @app.get('/api/admin/unsubscribed-policy')
    def catalog(request: Request):
        with engine.connect() as tx:
            actor, _ = identify(request, tx)
            return policy.catalog(tx, actor)

    @app.put('/api/admin/unsubscribed-policy')
    def save(body: dict, request: Request):
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return policy.save_draft(tx, actor, body)

    @app.post('/api/admin/unsubscribed-policy/submit')
    def submit(body: dict, request: Request):
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return policy.submit(tx, actor, body)

    @app.post('/api/admin/unsubscribed-policy/review')
    def review(body: dict, request: Request):
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return policy.review(tx, actor, body)

    @app.post('/api/admin/unsubscribed-policy/tenants/{tid}/preview')
    def admin_preview(tid: str, body: dict, request: Request):
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return policy.transition_preview(tx, actor, tid, body.get('version'), admin=True)

    @app.post('/api/admin/unsubscribed-policy/tenants/{tid}/apply')
    def admin_apply(tid: str, body: dict, request: Request):
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return policy.apply_transition(tx, actor, tid, body, admin=True)

    @app.get('/api/account/tenants/{tid}/access-transition')
    def view(tid: str, request: Request):
        with engine.connect() as tx:
            actor, _ = identify(request, tx)
            return policy.tenant_view(tx, actor, tid)

    @app.post('/api/account/tenants/{tid}/access-transition/preview')
    def preview(tid: str, body: dict, request: Request):
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return policy.transition_preview(tx, actor, tid, body.get('version'))

    @app.post('/api/account/tenants/{tid}/access-transition/apply')
    def apply(tid: str, body: dict, request: Request):
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return policy.apply_transition(tx, actor, tid, body)
