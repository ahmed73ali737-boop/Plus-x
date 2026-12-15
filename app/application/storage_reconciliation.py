"""On-demand, read-only verification of explicitly registered tenant files."""
import re
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.domain.errors import InvalidInput
from app.domain.values import now
from app.domain.tenants import require_active


def inspect_page(tx, actor, tid, category, after, limit, verifier):
    require_active(require_tenant_owner(tx, actor, tid, lock=True))
    if category not in ('public_media', 'chat_files', 'audit_exports'):
        raise InvalidInput('USAGE_STORAGE_CATEGORY_INVALID')
    if not 1 <= limit <= 10 or (after and not re.fullmatch(r'[a-f0-9-]{1,64}', after)):
        raise InvalidInput('USAGE_STORAGE_PAGE_INVALID')
    candidates = persistence.tenant_usage.verification_page(
        tx, tid, actor['id'], category, after, limit + 1, now())
    items = []
    for row in candidates[:limit]:
        status, observed = verifier.check(category, row)
        items.append(dict(reference=row['reference'], registered_bytes=row['size_bytes'],
                          observed_bytes=observed, status=status))
    return dict(category=category, checked_at=now(), items=items,
                next_after=items[-1]['reference'] if len(candidates) > limit else None,
                financial_effect='none')
