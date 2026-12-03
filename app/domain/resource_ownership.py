"""Rules for explicit operational resource ownership."""
from app.domain.errors import Forbidden, fail


def require_owned_creation(tenant_id):
    if not tenant_id:
        fail('TENANT_REQUIRED', Forbidden)
