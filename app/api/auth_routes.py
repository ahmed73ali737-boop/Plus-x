"""HTTP adapter: login sessions, passwords and account administration.

Direct phone/password signup. No OTP or unauthenticated password resets.
"""
from fastapi import Request, Response
from fastapi.responses import JSONResponse

from app.api.account_request_expiry import account_request_expiry
from app.api.errors import install_error_handlers
from app.application import account_requests as account_request_service
from app.application import account_service as accounts
from app.application import messaging_settings_service as messaging_settings
from app.application import phone_verification_service as phone_verification
from app.application.phone_accounts import account_phone
from app.core.security import hash_password
from app.domain import Conflict, Forbidden, fail
from app.domain.accounts import SESSION_MAX_SECONDS, check_registration_passwords

SESSION_COOKIE = 'px_session'
SESSION_MAX_AGE = SESSION_MAX_SECONDS


def session_response(app, tx, user, idle_seconds):
    token, body = accounts.open_session(tx, user, idle_seconds)
    response = JSONResponse(body)
    response.set_cookie(SESSION_COOKIE, token, httponly=True, secure=app.state.cookie_secure,
                        samesite='strict', max_age=SESSION_MAX_AGE, path='/')
    return response


def _signed_out(body: dict) -> JSONResponse:
    response = JSONResponse(body)
    response.delete_cookie(SESSION_COOKIE, path='/')
    return response


def install_session_routes(app, engine, identify, dummy_hash: str, idle_seconds: int):
    """Login, current account, logout, session summary and password change."""
    install_error_handlers(app)

    @app.post('/api/auth/login')
    def login(body: dict, request: Request):
        with engine.begin() as tx:
            user = accounts.authenticate(tx, body, dummy_hash)
            return session_response(app, tx, user, idle_seconds)

    @app.get('/api/auth/me')
    def me(request: Request):
        with engine.connect() as tx:
            user, session = identify(request, tx)
            return accounts.current_account(tx, user, session)

    @app.post('/api/auth/activity')
    def session_activity(request: Request):
        """Record foreground interaction for the current session, within its absolute lifetime."""
        with engine.begin() as tx:
            _, session = identify(request, tx, True)
            accounts.record_session_activity(tx, session)
        return {'ok': True}

    @app.post('/api/auth/logout')
    def logout(request: Request):
        with engine.begin() as tx:
            user, session = identify(request, tx, True)
            accounts.logout(tx, user, session)
        return _signed_out({'ok': True})

    @app.get('/api/auth/sessions')
    def my_sessions(request: Request):
        """Return an owner-only session summary, never session hashes or CSRF secrets."""
        with engine.connect() as tx:
            user, session = identify(request, tx)
            return accounts.session_summary(tx, user, session)

    @app.post('/api/auth/sessions/revoke-others')
    def revoke_other_sessions(request: Request):
        with engine.begin() as tx:
            user, session = identify(request, tx, True)
            revoked = accounts.revoke_other_sessions(tx, user, session)
        return {'revoked_sessions': revoked}

    @app.post('/api/auth/sessions/revoke-all')
    def revoke_all_my_sessions(request: Request):
        """Explicit account-wide revoke; CSRF and identity checks precede mutation."""
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            revoked = accounts.revoke_all_sessions(tx, user)
        return _signed_out({'ok': True, 'revoked_sessions': revoked})

    @app.post('/api/auth/password')
    def change_password(body: dict, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            accounts.change_password(tx, user, body)
        return _signed_out({'ok': True})


def install_auth_routes(app, engine, identify, settings):
    install_error_handlers(app)

    @app.get('/api/auth/options')
    def options():
        with engine.connect() as tx:
            verification_available = phone_verification.available(tx)
        return {'authentication': 'phone_password', 'verification_required': False, 'approval_required': True,
                'recovery_available': False, 'recovery': 'administrator_assisted',
                'phone_verification_available': verification_available,
                'legacy_email_login_available': True}

    @app.post('/api/auth/phone/verify/start')
    def phone_verify_start(request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return phone_verification.start(tx, user)

    @app.post('/api/auth/phone/verify/check')
    def phone_verify_check(body: dict, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return phone_verification.check(tx, user, body)

    @app.get('/api/admin/runtime-settings')
    def runtime_settings(request: Request):
        # Whitelist only effective public endpoints and non-secret flags.
        with engine.connect() as tx:
            user, _ = identify(request, tx)
            messaging_settings.require_platform(user)
        return JSONResponse({
            'environment': settings.environment,
            'public_base': settings.public_base_url,
            'public_site': settings.public_site_origin,
            'workers': settings.workers,
            'postgres_required': settings.production_mode,
            'idle_seconds': settings.session_idle_seconds,
            'demo': settings.seed_demo,
        }, headers={'Cache-Control': 'private, no-store'})

    @app.get('/api/admin/integrations/messaging')
    def messaging_get(request: Request):
        with engine.connect() as tx:
            user, _ = identify(request, tx)
            messaging_settings.require_platform(user)
            return messaging_settings.view(tx)

    @app.put('/api/admin/integrations/messaging')
    def messaging_put(body: dict, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return messaging_settings.save(tx, user, body)

    @app.post('/api/admin/integrations/messaging/preview')
    def messaging_preview(body: dict, request: Request, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return messaging_settings.preview(user, body)

    @app.post('/api/admin/integrations/messaging/test')
    def messaging_test(request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx, True)
            return messaging_settings.test(tx, user)

    @app.post('/api/auth/register', dependencies=[account_request_expiry(engine)])
    def register(body: dict):
        phone = account_phone(body.get('phone'))
        check_registration_passwords(body)
        # Validate policy before persisting the pending identity; never issue a session.
        hash_password(body.get('password'))
        with engine.begin() as tx:
            return account_request_service.submit(tx, actor=None, body={**body, 'phone': phone, 'email': None},
                                                  purpose='personal', scope_type='site', scope_id='platform',
                                                  role='member')

    @app.post('/api/auth/phone')
    def add_my_phone(body: dict, request: Request):
        phone = account_phone(body.get('phone'))
        try:
            with engine.begin() as tx:
                user, _ = identify(request, tx, True)
                accounts.add_phone_login(tx, user, phone, body.get('current'))
        except Exception as error:
            if not accounts.is_conflict(error):
                raise
            fail('PHONE_ALREADY_REGISTERED', Conflict)
        return _signed_out({'ok': True, 'phone': phone, 'login_required': True})

    @app.post('/api/auth/password/reset')
    def unauthenticated_reset_unavailable():
        # Knowing a phone number must never be enough to replace a password.
        fail('RECOVERY_REQUIRES_ADMIN', Forbidden)

    @app.post('/api/admin/users/{user_id}/password/reset')
    def admin_reset(user_id: str, request: Request, body: dict):
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            return accounts.admin_reset_password(tx, actor, user_id, body.get('identity_checked'))

    @app.post('/api/auth/recovery/complete')
    def complete_recovery(body: dict):
        with engine.begin() as tx:
            accounts.complete_recovery(tx, body)
        return {'ok': True, 'login_required': True}

    @app.get('/api/admin/users')
    def lookup_user(phone: str, request: Request):
        with engine.connect() as tx:
            actor, _ = identify(request, tx)
            return {'users': accounts.lookup_by_phone(tx, actor, phone)}

    @app.patch('/api/admin/users/{user_id}')
    def set_account_status(user_id: str, body: dict, request: Request):
        active = body.get('active')
        with engine.begin() as tx:
            actor, _ = identify(request, tx, True)
            accounts.set_account_status(tx, actor, user_id, active)
        return {'id': user_id, 'active': active, 'sessions_revoked': not active}
