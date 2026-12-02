from dataclasses import replace
from uuid import uuid4

import pytest

from tools import uip_preview_simulation as preview


@pytest.fixture
def inquiry():
    tenant, event, guest, revision, correlation = [str(uuid4()) for _ in range(5)]
    observation = preview.Observation(tenant, event, guest, revision, "invalid", False)
    grant = preview.Grant("service_principal", tenant, event, guest, "entry_status", True)
    request = {
        "tenantId": tenant, "eventId": event, "guestRef": guest,
        "observationId": revision, "purpose": grant.purpose, "correlationId": correlation,
        "idempotencyKey": observation.key_for(grant.purpose),
    }
    return request, grant, observation


def test_simulation_requires_explicit_local_opt_in(inquiry):
    with pytest.raises(PermissionError):
        preview.evaluate(*inquiry)
    with pytest.raises(PermissionError):
        preview.evaluate(*inquiry, simulate="true")


def test_reconnect_returns_same_status_while_rechecking_consent(inquiry):
    request, grant, observation = inquiry
    assert preview.evaluate(*inquiry, simulate=True) == {"status": "invalid"}
    retry = dict(request, correlationId=str(uuid4()))
    assert preview.evaluate(retry, grant, observation, simulate=True) == {"status": "invalid"}
    with pytest.raises(PermissionError):
        preview.evaluate(retry, replace(grant, consent=False), observation, simulate=True)
    with pytest.raises(PermissionError):
        preview.evaluate(retry, None, observation, simulate=True)


@pytest.mark.parametrize("actor", ["device", "kiosk", "mobile", "organizer"])
def test_only_service_principals_can_inquire(inquiry, actor):
    request, grant, observation = inquiry
    with pytest.raises(PermissionError):
        preview.evaluate(request, replace(grant, actor=actor), observation, simulate=True)


@pytest.mark.parametrize("field", ["tenant_id", "event_id", "guest_ref", "purpose"])
def test_grant_is_scoped(inquiry, field):
    request, grant, observation = inquiry
    with pytest.raises(PermissionError):
        preview.evaluate(request, replace(grant, **{field: str(uuid4())}), observation, simulate=True)


@pytest.mark.parametrize("field", ["tenant_id", "event_id", "guest_ref", "observation_id"])
def test_reject_unrelated_owner_observation(inquiry, field):
    request, grant, observation = inquiry
    with pytest.raises(ValueError):
        preview.evaluate(request, grant, replace(observation, **{field: str(uuid4())}), simulate=True)


def test_notify_preview_is_purpose_bound_and_minimal(inquiry):
    request, grant, observation = inquiry
    purpose = "notification_eligibility"
    notify = dict(request, purpose=purpose)
    with pytest.raises(PermissionError):
        preview.evaluate(notify, grant, observation, simulate=True)
    grant = replace(grant, purpose=purpose)
    with pytest.raises(ValueError):
        preview.evaluate(notify, grant, observation, simulate=True)
    for eligible in (False, True):
        revision = replace(observation, observation_id=str(uuid4()), notification_eligible=eligible)
        notify.update(observationId=revision.observation_id, idempotencyKey=revision.key_for(purpose))
        assert preview.evaluate(notify, grant, revision, simulate=True) == {"eligible": eligible}
    unknown = replace(observation, notification_eligible=None)
    notify.update(observationId=unknown.observation_id, idempotencyKey=unknown.key_for(purpose))
    with pytest.raises(ValueError):
        preview.evaluate(notify, grant, unknown, simulate=True)


@pytest.mark.parametrize("change", [
    {"actor": "service_principal"}, {"guestRef": "guest@example.invalid"},
    {"command": "replay"}, {"purpose": ["entry_status"]}, {"correlationId": None},
])
def test_request_allowlist(inquiry, change):
    request, grant, observation = inquiry
    with pytest.raises(ValueError):
        preview.evaluate(dict(request, **change), grant, observation, simulate=True)


def test_unknown_owner_status_cannot_be_promoted_to_a_decision(inquiry):
    request, grant, observation = inquiry
    with pytest.raises(ValueError):
        preview.evaluate(request, grant, replace(observation, status="unknown"), simulate=True)


def test_old_key_cannot_read_a_new_revision(inquiry):
    request, grant, observation = inquiry
    new = replace(observation, observation_id=str(uuid4()), status="valid")
    updated = dict(request, observationId=new.observation_id)
    with pytest.raises(ValueError):
        preview.evaluate(updated, grant, new, simulate=True)
    updated["idempotencyKey"] = new.key_for(grant.purpose)
    assert preview.evaluate(updated, grant, new, simulate=True) == {"status": "valid"}


def test_missing_offline_observation_stays_unavailable(inquiry):
    request, grant, _ = inquiry
    with pytest.raises(ValueError):
        preview.evaluate(request, grant, None, simulate=True)
