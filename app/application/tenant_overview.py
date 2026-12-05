"""Read-only owner overview and separate platform tenant directory."""
from app.application.ports import persistence
from app.application.tenants import require_tenant_owner
from app.domain.accounts import require_platform
from app.domain.tenant_billing import effective_status,access_view
from app.domain.tenant_closure import view as closure_view
from app.domain.values import now,utc_timestamp


def overview(tx,user,tenant_id):
    tenant=require_tenant_owner(tx,user,tenant_id,lock=True)
    at=now()
    subscription=persistence.tenant_billing.get(tx,tenant_id)
    return dict(tenant=dict(tenant),as_of=at,subscription=subscription,effective_status=effective_status(subscription,at),
        access=access_view(subscription,at,tenant['state']=='active'),
        closure=closure_view(persistence.tenant_closure.get(tx,tenant_id),at),
        quota_usage={key:persistence.tenant_billing.usage(tx,tenant_id,key) for key in ('users','sites','devices')},
        **persistence.tenants.overview(tx,tenant_id,utc_timestamp()))


def directory(tx,user,limit,after,query,state):
    require_platform(user)
    return persistence.tenants.directory(tx,limit,after,query,state)
