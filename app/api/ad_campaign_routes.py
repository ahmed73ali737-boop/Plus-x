"""HTTP adapter for local site campaign editorial work and fresh public ads."""
from fastapi import Query, Request, Response

from app.application import ad_campaigns, site_admin
from app.application.public_service import build_public_ad_projection

PRIVATE = 'private, no-store'


def install_ad_campaign_routes(app, engine, identify, public_origin=None):
    @app.get('/api/admin/sites/{site_id}/ad-campaigns')
    def listing(site_id: str, request: Request, response: Response,
                limit: int = Query(50, ge=1, le=100), after: str = Query('', max_length=64),
                state: str = Query('', max_length=20)):
        response.headers['Cache-Control'] = PRIVATE
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            return ad_campaigns.listing(tx, user, site_id, limit=limit, after=after, state=state)

    @app.post('/api/admin/sites/{site_id}/ad-campaigns')
    def create(site_id: str, body: dict, request: Request, response: Response):
        response.headers['Cache-Control'] = PRIVATE
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return ad_campaigns.create(tx, user, site_id, body)

    @app.get('/api/admin/sites/{site_id}/ad-campaigns/{campaign_id}')
    def detail(site_id: str, campaign_id: str, request: Request, response: Response):
        response.headers['Cache-Control'] = PRIVATE
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            return ad_campaigns.detail(tx, user, site_id, campaign_id)

    @app.get('/api/admin/sites/{site_id}/ad-campaigns/{campaign_id}/history')
    def history(site_id: str, campaign_id: str, request: Request, response: Response,
                before: int | None = Query(None, ge=1), limit: int = Query(50, ge=1, le=100)):
        response.headers['Cache-Control'] = PRIVATE
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            return ad_campaigns.history(tx, user, site_id, campaign_id, before=before, limit=limit)

    @app.get('/api/admin/sites/{site_id}/ad-campaigns/{campaign_id}/snapshots/{revision}')
    def snapshot(site_id: str, campaign_id: str, revision: int, request: Request, response: Response):
        response.headers['Cache-Control'] = PRIVATE
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            return ad_campaigns.snapshot(tx, user, site_id, campaign_id, revision)

    @app.get('/api/admin/sites/{site_id}/ad-campaigns/{campaign_id}/measurement')
    def measurement(site_id: str, campaign_id: str, request: Request, response: Response,
                    received_from: str | None = Query(None, max_length=80),
                    received_until: str | None = Query(None, max_length=80),
                    revision: int | None = Query(None, ge=1)):
        response.headers['Cache-Control'] = PRIVATE
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            return ad_campaigns.measurement(tx, user, site_id, campaign_id,
                received_from=received_from, received_until=received_until, revision=revision)

    @app.put('/api/admin/sites/{site_id}/ad-campaigns/{campaign_id}/draft')
    def save(site_id: str, campaign_id: str, body: dict, request: Request, response: Response):
        response.headers['Cache-Control'] = PRIVATE
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return ad_campaigns.change(tx, user, site_id, campaign_id, 'save', body)

    @app.post('/api/admin/sites/{site_id}/ad-campaigns/{campaign_id}/actions/{action}')
    def action(site_id: str, campaign_id: str, action: str, body: dict, request: Request, response: Response):
        response.headers['Cache-Control'] = PRIVATE
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return ad_campaigns.change(tx, user, site_id, campaign_id, action, body)

    @app.get('/api/public/site/{slug}/ad-campaigns')
    def public_ads(slug: str, response: Response, source: str = Query('web', max_length=20)):
        response.headers['Cache-Control'] = 'no-store'
        with engine.begin() as tx:
            return build_public_ad_projection(tx, site_admin.site_by_slug(tx, slug), source=source)
