"""Authenticated local analytics history. Mutations use the existing CSRF gate."""
from typing import Literal
from fastapi import Query, Request
from fastapi.responses import Response
from app.application import analytics_history_service as history
from app.application import analytics_schedule_service as schedules


def install_analytics_history_routes(app, engine, identify):
    prefix = '/api/admin/sites/{sid}/metrics/history'

    @app.get(prefix)
    def analytics_history(sid: str, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            return history.history_for_actor(tx, user, sid, getattr(app.state, 'analytics_delivery_adapter', None))

    @app.get(prefix + '/events.csv', response_class=Response,
             responses={200: {'content': {'text/csv': {'schema': {'type': 'string'}}}}})
    def export_analytics_events(
        sid: str, request: Request,
        review: Literal['all', 'open', 'snoozed', 'acknowledged'] = 'all',
        delivery: Literal['all', 'none', 'due', 'sending', 'retry_required', 'accepted'] = 'all',
        attempts: Literal['all', 'first', 'repeated'] = 'all',
        target_seconds: int | None = Query(None, ge=1, le=2592000),
        minimum_bps: int | None = Query(None, ge=1, le=10000),
        timing: Literal['all', 'within', 'late', 'waiting', 'overdue', 'none', 'inconsistent'] | None = None,
    ):
        """Filter the current private alert window by review, handoff and attempt band. Timing requires target_seconds. Send only minimum_bps and target_seconds for a one-row unfiltered window summary."""
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            output = history.events_csv(tx, user, sid, request.query_params.multi_items())
        name = 'pulsex-alert-window.csv' if 'minimum_bps' in request.query_params else 'pulsex-alert-receipts.csv'
        return Response('\ufeff' + output, media_type='text/csv; charset=utf-8',
                        headers={'Content-Disposition': f'attachment; filename="{name}"',
                                 'Cache-Control': 'private, no-store'})

    @app.post(prefix + '/events/{ident}/handoff')
    def handoff_metric_alert(sid: str, ident: str, body: dict, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            adapter = getattr(app.state, 'analytics_delivery_adapter', None)
            claim = history.prepare_handoff(tx, user, sid, ident, body, adapter)
        return history.dispatch_handoff(engine, adapter, *claim)

    @app.post(prefix + '/receipts/reconcile')
    def sync_analytics_receipts(sid: str, request: Request, response: Response):
        from app.application.analytics_receipts import reconcile
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
        response.headers['Cache-Control'] = 'private, no-store'
        return reconcile(engine, getattr(app.state,'analytics_delivery_adapter',None),user['id'],sid,execute=True)

    @app.post(prefix + '/snapshots')
    def create_analytics_snapshot(sid: str, body: dict, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return history.create_snapshot(tx, user, sid, body)

    @app.get(prefix + '/snapshots/{ident}.csv')
    def export_analytics_snapshot(sid: str, ident: str, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            output = history.snapshot_csv(tx, user, sid, ident)
        name = 'pulsex-alert-window.csv' if 'minimum_bps' in request.query_params else 'pulsex-alert-receipts.csv'
        return Response('\ufeff' + output, media_type='text/csv; charset=utf-8',
                        headers={'Content-Disposition': 'attachment; filename="pulsex-metrics-snapshot.csv"'})

    @app.get(prefix + '/snapshots/{ident}')
    def read_analytics_snapshot(sid: str, ident: str, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            return history.read_snapshot(tx, user, sid, ident)

    @app.delete(prefix + '/snapshots/{ident}')
    def delete_analytics_snapshot(sid: str, ident: str, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return history.delete_snapshot(tx, user, sid, ident)

    @app.post(prefix + '/rules')
    def create_analytics_rule(sid: str, body: dict, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return history.create_rule(tx, user, sid, body)

    @app.patch(prefix + '/rules/{ident}')
    def update_analytics_rule(sid: str, ident: str, body: dict, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return history.update_rule(tx, user, sid, ident, body)

    @app.delete(prefix + '/rules/{ident}')
    def delete_analytics_rule(sid: str, ident: str, body: dict, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return history.delete_rule(tx, user, sid, ident, body)

    @app.post(prefix + '/rules/{ident}/evaluate')
    def evaluate_analytics_rule(sid: str, ident: str, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return history.evaluate_rule(tx, user, sid, ident)

    @app.put(prefix + '/rules/{ident}/schedule')
    def change_analytics_schedule(sid: str, ident: str, body: dict, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return schedules.change(tx, user, sid, ident, body)

    @app.put(prefix + '/events/{ident}/review')
    def review_analytics_event(sid: str, ident: str, body: dict, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return history.review_event(tx, user, sid, ident, body)
