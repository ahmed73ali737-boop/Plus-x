"""Actual app + SQLite session management behavior tests.

These tests must run with the canonical PulseX consolidated source.  They do
not assert availability of an external IAM provider or a user/device mapping.
"""
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.db import users
from app.server import create_app


def boot(tmp_path):
    app = create_app(
        "sqlite:///" + str(tmp_path / "px-session-revocation.sqlite"),
        origin="http://testserver",
        seed_demo=True,
    )
    assert len(app.state.seed_credentials) >= 3
    return app


def login(client, credentials):
    response = client.post("/api/auth/login", json={
        "email": credentials["email"],
        "password": credentials["password"],
    })
    assert response.status_code == 200
    return response.json()["csrf"]


def test_session_summary_is_owner_scoped_and_revoke_all_is_csrf_protected(tmp_path):
    app = boot(tmp_path)
    primary = app.state.seed_credentials[0]
    another = app.state.seed_credentials[2]
    with TestClient(app) as first, TestClient(app) as second, TestClient(app) as outsider:
        csrf = login(first, primary)
        _ = login(second, primary)
        _ = login(outsider, another)

        summary = first.get("/api/auth/sessions")
        assert summary.status_code == 200
        assert summary.json()["active_count"] == 2
        assert summary.json()["absolute_timeout_seconds"] == 28800
        assert summary.json()["device_inventory_available"] is False
        assert summary.json()["current_expires_at"]
        assert "token_hash" not in summary.text
        assert "csrf" not in summary.text

        assert first.post("/api/auth/sessions/revoke-all").status_code == 403
        assert first.post(
            "/api/auth/sessions/revoke-all", headers={"X-CSRF": "wrong"}
        ).status_code == 403
        assert second.get("/api/auth/me").status_code == 200

        revoked = first.post(
            "/api/auth/sessions/revoke-all", headers={"X-CSRF": csrf}
        )
        assert revoked.status_code == 200
        assert revoked.json() == {"ok": True, "revoked_sessions": 2}
        assert first.get("/api/auth/me").status_code == 401
        assert second.get("/api/auth/me").status_code == 401

        # Another user's session must remain valid after owner-wide revoke.
        assert outsider.get("/api/auth/me").status_code == 200
        assert outsider.get("/api/auth/sessions").json()["active_count"] == 1


def test_forced_password_change_user_can_still_revoke_suspicious_sessions(tmp_path):
    app = boot(tmp_path)
    primary = app.state.seed_credentials[0]
    with TestClient(app) as client:
        csrf = login(client, primary)
        me = client.get("/api/auth/me").json()
        with app.state.engine.begin() as connection:
            connection.execute(
                update(users)
                .where(users.c.id == me["user"]["id"])
                .values(must_change_password=1)
            )

        assert client.get("/api/auth/sessions").status_code == 200
        assert client.post(
            "/api/auth/sessions/revoke-all", headers={"X-CSRF": csrf}
        ).status_code == 200
        assert client.get("/api/auth/me").status_code == 401


def test_anonymous_request_cannot_learn_session_counts_or_revoke(tmp_path):
    app = boot(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/auth/sessions").status_code == 401
        assert client.post(
            "/api/auth/sessions/revoke-all", headers={"X-CSRF": "random"}
        ).status_code == 401


def test_revoke_others_retains_current_and_unrelated_accounts(tmp_path):
    app = boot(tmp_path)
    owner, peer = app.state.seed_credentials[0], app.state.seed_credentials[2]
    with TestClient(app) as first, TestClient(app) as second, TestClient(app) as outsider:
        csrf = login(first, owner)
        login(second, owner)
        login(outsider, peer)
        path = '/api/auth/sessions/revoke-others'
        assert first.post(path).status_code == 403
        assert second.get('/api/auth/me').status_code == 200
        assert first.post(path, headers={'X-CSRF': csrf}).json() == {'revoked_sessions': 1}
        assert second.get('/api/auth/me').status_code == 401
        assert first.get('/api/auth/sessions').json()['active_count'] == 1
        assert first.post(path, headers={'X-CSRF': csrf}).json() == {'revoked_sessions': 0}
        assert outsider.get('/api/auth/me').status_code == 200


def test_idle_deadline_requires_interaction_and_never_exceeds_absolute_cap(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.db import sessions
    from app.core.security import digest

    monkeypatch.setenv('SESSION_IDLE_SECONDS', '120')
    app = boot(tmp_path)
    with TestClient(app) as client:
        csrf = login(client, app.state.seed_credentials[0])
        assert client.get('/api/auth/me').json().get('idle_timeout_seconds') == 120
        token_hash = digest(client.cookies['px_session'])
        row = sessions.c.token_hash == token_hash
        now = datetime.now(timezone.utc)

        def set_deadlines(idle, absolute):
            with app.state.engine.begin() as tx:
                tx.execute(update(sessions).where(row).values(
                    expires_at=(now + timedelta(seconds=idle)).isoformat(),
                    absolute_expires_at=(now + timedelta(seconds=absolute)).isoformat()))

        set_deadlines(20, 80)
        pending = client.get('/api/auth/sessions').json()
        assert pending['current_expires_at'] == (now + timedelta(seconds=20)).isoformat()
        assert client.get('/api/account/notifications').status_code == 200
        assert client.post('/api/auth/activity', headers={'X-CSRF':'invalid'}).status_code == 403
        assert client.get('/api/auth/sessions').json() == pending
        assert client.post('/api/auth/activity', headers={'X-CSRF':csrf}).status_code == 200
        summary = client.get('/api/auth/sessions').json()
        assert summary['current_expires_at'] == (now + timedelta(seconds=80)).isoformat()

        set_deadlines(-1, 80)
        assert client.get('/api/auth/me').status_code == 401
        assert client.post('/api/auth/activity', headers={'X-CSRF':csrf}).status_code == 401


def test_invalid_idle_timeout_rejected_before_startup(tmp_path, monkeypatch):
    import pytest
    for invalid in ('0','28801','abc'):
        monkeypatch.setenv('SESSION_IDLE_SECONDS',invalid)
        with pytest.raises(ValueError, match='SESSION_IDLE_SECONDS'):
            boot(tmp_path)


def test_local_upgrade_preserves_legacy_deadline_and_forced_change_restrictions(tmp_path, monkeypatch):
    from app.db import ensure_compat_schema, sessions
    from app.core.security import digest
    from sqlalchemy import inspect

    monkeypatch.setenv('SESSION_IDLE_SECONDS', '90')
    app = boot(tmp_path)
    with TestClient(app) as client:
        csrf = login(client, app.state.seed_credentials[0])
        user = client.get('/api/auth/me').json()['user']
        with app.state.engine.begin() as tx:
            tx.execute(update(users).where(users.c.id == user['id']).values(must_change_password=1))
        assert client.post('/api/auth/activity', headers={'X-CSRF':csrf}).is_success
        assert client.get('/api/admin/sites').status_code == 428
        assert client.post('/api/auth/sessions/revoke-others', headers={'X-CSRF':csrf}).status_code == 428

        # Recreate the pre-023 schema around the existing live session.
        row = sessions.c.token_hash == digest(client.cookies['px_session'])
        with app.state.engine.begin() as tx:
            deadline = tx.execute(sessions.select().where(row)).mappings().one()['absolute_expires_at']
            tx.execute(update(sessions).where(row).values(expires_at=deadline))
            tx.exec_driver_sql('ALTER TABLE px_sessions DROP COLUMN absolute_expires_at')
            tx.exec_driver_sql('ALTER TABLE px_sessions DROP COLUMN idle_timeout_seconds')
        ensure_compat_schema(app.state.engine)
        ensure_compat_schema(app.state.engine)
        assert {'absolute_expires_at','idle_timeout_seconds'} <= {
            col['name'] for col in inspect(app.state.engine).get_columns('px_sessions')}
        assert client.post('/api/auth/activity', headers={'X-CSRF':csrf}).is_success
        assert 'idle_timeout_seconds' not in client.get('/api/auth/me').json()
        summary = client.get('/api/auth/sessions').json()
        assert summary['idle_timeout_seconds'] == summary['absolute_timeout_seconds'] == 28800
        assert summary['current_expires_at'] == summary['absolute_expires_at'] == deadline
