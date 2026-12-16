"""Guest registration use cases (public, offline sync and staff registration)."""
from __future__ import annotations

import hashlib
import hmac
import os

from app.application.audit_service import new_id, write_audit
from app.application.ports import persistence
from app.application.event_visibility import require_active_event
from app.core.security import digest, new_session_token
from app.domain import now
from app.domain.guests import (
    EVENT_PASS_PATTERN,
    GuestRegistration,
    event_guest_view,
    new_event_pass_number,
    normalize_phone,
    pass_lookup_number,
    staff_guest_view,
)

# EVENT_PASS_PATTERN and normalize_phone remain importable from here for callers
# of the previous module layout (ops tools and tests).
__all__ = [
    'EVENT_PASS_PATTERN', 'backfill_event_pass_numbers', 'event_guest_by_number', 'guest_number_for_phone',
    'list_event_guests', 'normalize_phone', 'phone_hash', 'register_guest',
]


def _guest_identity_key() -> bytes:
    # Production requires GUEST_ID_SECRET via the release gate. The deterministic
    # fallback exists only so local/demo/test databases remain reproducible.
    raw = os.environ.get('GUEST_ID_SECRET') or 'pulsex-local-development-guest-identity-v1'
    return raw.encode('utf-8')


def _guest_hmac(namespace: str, phone_e164: str) -> str:
    return hmac.new(_guest_identity_key(), (namespace + ':' + phone_e164).encode('utf-8'), hashlib.sha256).hexdigest()


def phone_hash(phone_e164: str) -> str:
    # A keyed digest prevents an exported hash column from becoming a simple
    # phone-number enumeration oracle.
    return _guest_hmac('phone', phone_e164)


def guest_number_for_phone(phone_e164: str) -> str:
    # This stable identity is INTERNAL ONLY. A phone number is a deduplication
    # key, never evidence that its holder owns a pass for any event.
    value = _guest_hmac('guest-number', phone_e164).upper()
    return f'G-{value[:4]}-{value[4:8]}-{value[8:12]}-{value[12:16]}'


def backfill_event_pass_numbers(tx, event_id: str | None = None) -> int:
    """Upgrade legacy registrations inside a caller-owned write transaction."""
    return persistence.guests.backfill_pass_numbers(tx, event_id)


def _find_or_create_guest(tx, request: GuestRegistration) -> tuple[dict, bool]:
    guests = persistence.guests
    p_hash = phone_hash(request.phone)
    g_number = guest_number_for_phone(request.phone)
    guest = guests.find_by_identity(tx, request.phone, p_hash, g_number)
    updated_at = now()
    if guest:
        return guest, False
    candidate = {
        'id': new_id(), 'phone_e164': request.phone, 'phone_hash': p_hash, 'guest_number': g_number,
        'updated_at': updated_at, 'status': 'active', 'created_at': now(),
    }
    if guests.add_if_absent(tx, candidate):
        return candidate, True
    guest = guests.find_by_identity(tx, request.phone, p_hash, g_number)
    if not guest:
        raise RuntimeError('GUEST_IDENTITY_RACE_UNRESOLVED')
    return guest, False


def register_guest(tx, event: dict, body: dict, *, allow_profile_update: bool = False,
                   allow_guest_type: bool = False) -> dict:
    require_active_event(tx, event['id'])
    request = GuestRegistration(event, body, allow_guest_type=allow_guest_type)
    guests = persistence.guests
    guest, created = _find_or_create_guest(tx, request)

    registration = guests.registration(tx, event['id'], guest['id'])
    registration_created = False
    issued_pass_token = None
    verified = False
    if not registration:
        issued_pass_token = request.supplied_pass_token or new_session_token()
        candidate = {
            'id': new_id(), 'event_id': event['id'], 'guest_id': guest['id'], 'status': 'registered',
            **request.profile, 'guest_type': request.guest_type, 'pass_number': new_event_pass_number(),
            'pass_token_hash': digest(issued_pass_token), 'metadata_json': request.metadata,
            'registered_at': now(), 'updated_at': now(),
        }
        if guests.add_registration_if_absent(tx, candidate):
            registration = candidate
            registration_created = True
            verified = True
        else:
            issued_pass_token = None
            registration = guests.registration(tx, event['id'], guest['id'])
            if not registration:
                raise RuntimeError('GUEST_REGISTRATION_RACE_UNRESOLVED')
    if not registration_created:
        token_hash = registration.get('pass_token_hash')
        verified = bool(allow_profile_update or (
            token_hash and request.supplied_pass_token
            and hmac.compare_digest(token_hash, digest(request.supplied_pass_token))))
        if allow_profile_update and not token_hash:
            issued_pass_token = new_session_token()
            guests.update_registration(tx, registration['id'], {'pass_token_hash': digest(issued_pass_token), 'updated_at': now()})
            registration = {**registration, 'pass_token_hash': digest(issued_pass_token), 'updated_at': now()}
            verified = True
    if not registration_created and allow_profile_update:
        updates = request.profile_updates(True)
        if updates:
            updates['updated_at'] = now()
            guests.update_registration(tx, registration['id'], updates)
            registration = {**registration, **updates}
    if allow_guest_type and request.guest_type != registration.get('guest_type'):
        guests.update_registration(tx, registration['id'], {'guest_type': request.guest_type, 'updated_at': now()})
        registration = {**registration, 'guest_type': request.guest_type, 'updated_at': now()}
    pass_number = persistence.guests.ensure_pass_number(tx, registration)
    return {
        'id': guest['id'],
        'guest_number': pass_number,
        'phone': guest['phone_e164'],
        'name': registration.get('name') or '',
        'job_title': registration.get('job_title') or '',
        'organization': registration.get('organization') or '',
        'status': registration['status'],
        'guest_type': registration.get('guest_type') or 'visitor',
        'created': created,
        'event_registration_created': registration_created,
        'verified': verified,
        'pass_token': issued_pass_token,
    }


def event_guest_by_number(tx, event_id: str, guest_number: str):
    require_active_event(tx, event_id)
    number = pass_lookup_number(guest_number)
    if number is None:
        return None
    row = persistence.guests.by_pass_number(tx, event_id, number)
    return event_guest_view(row) if row else None


def list_event_guests(tx, event_id: str) -> list[dict]:
    require_active_event(tx, event_id)
    return [staff_guest_view(event_guest_view(row)) for row in persistence.guests.for_event(tx, event_id)]



def pair_choice(tx, events, body):
    """Explicit self-service association only. Never copy fields or extend admission."""
    from app.domain import guest_link
    from app.core.serialization import canonical_json
    repo = persistence.guests
    rows = []
    if body.get('action') == 'withdraw_event':
        first = guest_link.lost_number(events, body)
        number = pass_lookup_number(first['number'])
        # Read only a hint here. Acquire both locks in event order below and
        # revalidate the proof, membership of the pair and both scopes there.
        registration = repo.by_pass_number(tx, events[0]['id'], number) if number else None
        source = repo.registration_by_id(tx, registration['event_guest_id']) if registration else None
        guest_link.verify(source, digest(first['proof']))
        peer = repo.registration(tx, events[1]['id'], source['guest_id'])
        body = dict(body, action='withdraw_only', second={'number':(peer or {}).get('pass_number') or ''})
    unilateral = body.get('action') == 'withdraw_only'
    acknowledged = dict(request_processed=True, grants_access=False, profile_shared=False)
    for eid, proof in guest_link.proofs(events, body):
        number = pass_lookup_number(proof['number'])
        row = repo.link_scope(tx, eid, number) if number else None
        if not unilateral or eid == events[0]['id']:
            guest_link.verify(row, digest(proof['proof']))
        rows.append(row)
    if unilateral and (not all(rows) or rows[0]['guest_id'] != rows[1]['guest_id']):
        return acknowledged
    pair = digest(canonical_json([body['purpose'], guest_link.basis(rows)]))
    scope = {}
    if any(row.get('generation') for row in rows) and not unilateral:
        # Return an opaque review stamp only to a caller holding both current proofs.
        scope['consent_scope'] = digest('guest-consent-v1:'+pair)
        if body['action']=='grant' and body.get('consent_scope') != scope['consent_scope']:
            from app.domain.errors import Conflict
            raise Conflict('GUEST_LINK_CONFLICT')
    current = repo.link_choice(tx, pair)
    days = guest_link.duration(body)
    term = repo.link_term(tx,pair,current['revision']) if current else None
    at = now()
    expired = guest_link.is_expired(term,at)
    if body['action']=='history':
        version = current['revision'] if current else 0
        before = guest_link.history_cursor(body,version)
        page = repo.link_history(tx, pair, before)
        return dict(items=[{k:v for k,v in row.items() if v is not None} for row in page[:10]],revision=version,
                    next_before=page[9]['revision'] if len(page)>10 else None,
                    profile_shared=False, grants_access=False)
    if body['action']=='issue_withdrawal':
        import secrets
        guest_link.issuance(current,body)
        guest_link.require_current_term(term,term['valid_days'] if term else None,expired)
        code='PXW1-'+secrets.token_hex(32)
        record = dict(pair_key=pair, revision=current['revision'], code_hash=digest(code), issued_at=now())
        repo.replace_withdrawal_code(tx, record)
        write_audit(tx, None, None, 'guest_withdrawal_code_issued', {'revision':current['revision']})
        return dict(code=code,revision=current['revision'],grants_access=False,
                    withdrawal_code=guest_link.code_receipt(pair, record))
    if body['action'] in ('status', 'cancel_withdrawal_code'):
        linked = bool(current and current['decision'] == 'grant' and not expired)
        record = repo.withdrawal_record(tx, pair, current['revision']) if linked else None
        receipt = guest_link.code_receipt(pair, record)
        if body['action'] == 'cancel_withdrawal_code' and guest_link.cancellation(current, body, receipt):
            guest_link.require_cancelled(repo.cancel_withdrawal_code(
                tx, pair, current['revision'], record['code_hash']))
            write_audit(tx, None, None, 'guest_withdrawal_code_cancelled', {'revision':current['revision']})
            receipt = None
        return dict(**scope, linked=linked, revision=current['revision'] if current else 0,
                    **(dict(expires_at=term['expires_at'],expired=expired) if term else {}),
                    changed_at=current['created_at'] if current else None, withdrawal_code=receipt,
                    purpose='self_history_v1', profile_shared=False, grants_access=False)
    if unilateral:
        if current and current['decision'] == 'grant':
            repo.append_choice(tx, dict(pair_key=pair, revision=current['revision']+1,
                                        decision='withdraw', created_at=now()))
        return acknowledged
    # A fresh consent after expiry needs the current revision. Replaying an older
    # command must never restart its lifetime or turn an expired grant back on.
    renewal = expired and body['action']=='grant' and body.get('revision')==current['revision']
    prior = dict(current,decision='withdraw') if renewal else current
    revision = guest_link.transition(prior, body)
    if not revision and body['action']=='grant':
        guest_link.require_current_term(term,days,expired)
    if revision:
        current = dict(pair_key=pair, revision=revision, decision=body['action'], created_at=at)
        repo.append_choice(tx, current)
        term, expired = None, False
        if days:
            term = dict(pair_key=pair,revision=revision,valid_days=days,expires_at=guest_link.term_end(at,days))
            repo.add_link_term(tx,term)
    return dict(**scope, linked=bool(current and current['decision'] == 'grant' and not expired),
                **(dict(expires_at=term['expires_at'],expired=expired) if term else {}),
                revision=current['revision'] if current else 0,
                changed_at=current['created_at'] if current else None,
                purpose='self_history_v1', profile_shared=False, grants_access=False)


def withdraw_pair(tx, body):
    from app.domain.guest_link import withdrawal_code
    persistence.guests.withdraw_by_code(tx,digest(withdrawal_code(body)),now())
    return dict(request_processed=True,grants_access=False,profile_shared=False)


def withdraw_pass_links(tx, event_id, body):
    """Only withdraw grants involving this exact registration. Never enumerate peers to the client."""
    from app.domain import guest_link
    from app.core.serialization import canonical_json
    guest_link.sweep(body)
    repo = persistence.guests
    number = pass_lookup_number(body['number'])
    source = repo.link_scope(tx, event_id, number) if number else None
    guest_link.verify(source, digest(body['proof']))
    ack = dict(request_processed=True, grants_access=False, profile_shared=False)
    key = digest(canonical_json(['withdraw-pass-v1', source['id'], body['request_key']]))
    at = now()
    if not repo.mark_guest_withdrawal(tx, key, at):
        return ack
    after = ''
    while True:
        peers = repo.peer_scopes(tx, source['guest_id'], event_id, after)
        if not peers:
            break
        keys = []
        for peer in peers:
            rows = sorted((source, peer), key=lambda r:r['event_id'])
            keys.append(digest(canonical_json(['self_history_v1', guest_link.basis(rows)])))
        for key in repo.linked_pairs(tx, keys):
            current = repo.link_choice(tx, key)
            if current and current['decision']=='grant':
                repo.append_choice(tx, dict(pair_key=key,revision=current['revision']+1,
                                            decision='withdraw',created_at=at))
        after = peers[-1]['id']
    return ack
