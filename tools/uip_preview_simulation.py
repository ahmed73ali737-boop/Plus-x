"""Offline Plus-x preview evaluator. The caller owns identity, consent and observation lookup."""
from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5


_FIELDS = {"tenantId", "eventId", "guestRef", "observationId", "purpose", "correlationId", "idempotencyKey"}
_PURPOSES = ("entry_status", "notification_eligibility")


@dataclass(frozen=True)
class Grant:
    """Current, organizer-authorized scope from the host. Never deserialize this from a request."""
    actor: str
    tenant_id: str
    event_id: str
    guest_ref: str
    purpose: str
    consent: bool


@dataclass(frozen=True)
class Observation:
    """Immutable owner revision. Unknown decisions are represented by None."""
    tenant_id: str
    event_id: str
    guest_ref: str
    observation_id: str
    status: str | None
    notification_eligible: bool | None

    def key_for(self, purpose: str) -> str:
        parts = (self.tenant_id, self.event_id, self.guest_ref, self.observation_id, purpose)
        return str(uuid5(NAMESPACE_URL, "urn:pulsex:guest-preview:v1:" + ":".join(parts)))


def _opaque_uuid(value: object) -> bool:
    if not isinstance(value, str) or len(value) != 36:
        return False
    try:
        return str(UUID(value)) == value
    except ValueError:
        return False


def evaluate(request: dict, grant: Grant | None, observation: Observation | None, *, simulate: bool = False) -> dict:
    """Evaluate one local inquiry against current consent and an immutable Plus-x observation."""
    if simulate is not True or not isinstance(grant, Grant) or grant.actor != "service_principal":
        raise PermissionError("Preview unavailable")
    if not isinstance(request, dict) or request.keys() != _FIELDS:
        raise ValueError("Invalid preview fields")
    if not all(_opaque_uuid(request[key]) for key in _FIELDS - {"purpose"}):
        raise ValueError("Invalid preview reference")
    purpose = request["purpose"]
    if purpose not in _PURPOSES:
        raise ValueError("Invalid preview purpose")
    scope = (request["tenantId"], request["eventId"], request["guestRef"])
    if grant.consent is not True or grant.purpose != purpose or scope != (grant.tenant_id, grant.event_id, grant.guest_ref):
        raise PermissionError("Preview unavailable")
    if not isinstance(observation, Observation) or scope != (observation.tenant_id, observation.event_id, observation.guest_ref):
        raise ValueError("Observation unavailable")
    if request["observationId"] != observation.observation_id or request["idempotencyKey"] != observation.key_for(purpose):
        raise ValueError("Observation unavailable")
    if purpose == "entry_status" and observation.status in ("valid", "invalid"):
        return {"status": observation.status}
    if purpose == "notification_eligibility" and isinstance(observation.notification_eligible, bool):
        return {"eligible": observation.notification_eligible}
    raise ValueError("Decision unavailable")
