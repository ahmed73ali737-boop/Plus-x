import hashlib
import json
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.application.audit_service import write_audit
from app.domain.tenants import require_active
from app.domain.tenant_closure import require_open
from app.domain import tenant_service_settings as rules
from app.domain.commercial_plans import CURRENCIES


def detail(tx, user, tenant_id):
    tenant = require_tenant_owner(tx, user, tenant_id)
    closed = persistence.tenant_closure.get(tx, tenant_id)
    return {'settings': rules.view(persistence.tenant_service_settings.get(tx, tenant_id)),
        'currencies': sorted(CURRENCIES),
        'writable': tenant['state'] == 'active' and not (closed and closed['closed_at']),
        'readiness': {'manual_reconciliation': 'available_to_authorized_admin',
            'external_payment': 'not_verified_or_active', 'channel_delivery': 'see_channel_operations'}}


def update(tx, user, tenant_id, body):
    tenant = require_tenant_owner(tx, user, tenant_id, lock=True)
    require_active(tenant)
    require_open(persistence.tenant_closure.get(tx, tenant_id))
    values = rules.fields(body)
    store = persistence.tenant_service_settings
    fingerprint = hashlib.sha256(json.dumps({'values':values,'revision':body['revision']},sort_keys=True).encode()).hexdigest()
    receipt = store.receipt(tx, tenant_id, body['request_key'])
    if receipt:
        rules.same(receipt['fingerprint'], fingerprint)
        return {**detail(tx,user,tenant_id), 'applied_revision':receipt['revision'], 'replayed':True}
    row = store.get(tx, tenant_id)
    current = row['revision'] if row else 0
    rules.same(current, body['revision'])
    store.save(tx, tenant_id, {**values, 'revision':current+1}, current)
    store.add_receipt(tx,tenant_id,body['request_key'],fingerprint,current+1)
    write_audit(tx,user,None,'tenant_service_settings_updated',{'tenant_id':tenant_id,'revision':current+1})
    return {**detail(tx,user,tenant_id), 'applied_revision':current+1, 'replayed':False}
