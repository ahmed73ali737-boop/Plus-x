"""Bounded aggregate results; never materialize ticket bodies or invoice records."""
from sqlalchemy import select,func,case
from app.infrastructure.persistence.tenant_tables import tenants,tenant_ownerships as owners,tenant_memberships as members
from app.infrastructure.persistence.tenant_closure_tables import closures
from app.infrastructure.persistence.tenant_support_tables import tickets
from app.infrastructure.persistence.tenant_billing_tables import invoices
from app.infrastructure.persistence.resource_ownership_tables import resource_ownerships
from app.infrastructure.persistence.device_tenant_tables import device_tenant_bindings
from app.infrastructure.persistence.tables import users,devices


def overview(tx,tid,at):
    active=case((users.c.active==1,'active'),else_='inactive')
    membership=dict(active=0,inactive=0)
    membership.update(dict(tx.execute(select(active,func.count()).select_from(members).join(users,users.c.id==members.c.user_id)
                                     .where(members.c.tenant_id==tid).group_by(active)).all()))
    support=dict(open=0,pending=0,closed=0)
    support.update(dict(tx.execute(select(tickets.c.state,func.count()).where(tickets.c.tenant_id==tid).group_by(tickets.c.state)).all()))
    support['overdue']=tx.execute(select(func.count()).select_from(tickets).where(tickets.c.tenant_id==tid,
        tickets.c.state!='closed',tickets.c.due_at.is_not(None),tickets.c.due_at<at)).scalar_one()
    currency=invoices.c.value['currency'].as_string();state=invoices.c.value['status'].as_string()
    invoice_counts=[dict(currency=c,status=s,count=n) for c,s,n in tx.execute(select(currency,state,func.count()).where(
        invoices.c.tenant_id==tid).group_by(currency,state).order_by(currency,state))]
    resources=dict(event=0,agency=0,organization=0)
    resources.update(dict(tx.execute(select(resource_ownerships.c.kind,func.count()).where(resource_ownerships.c.tenant_id==tid)
                                    .group_by(resource_ownerships.c.kind)).all()))
    device_counts=dict(tx.execute(select(devices.c.status,func.count()).select_from(device_tenant_bindings)
                                 .join(devices,devices.c.id==device_tenant_bindings.c.device_id)
                                 .where(device_tenant_bindings.c.tenant_id==tid).group_by(devices.c.status)).all())
    return dict(members=membership,support=support,invoice_counts=invoice_counts,resources=resources,devices=device_counts)


def directory(tx,limit,after,query,state):
    effective=case((closures.c.closed_at.is_not(None),'closed'),else_=owners.c.state)
    stmt=select(tenants.c.id,tenants.c.name,effective.label('state')).join(owners,owners.c.tenant_id==tenants.c.id).outerjoin(closures,closures.c.tenant_id==tenants.c.id)
    if after: stmt=stmt.where(tenants.c.id>after)
    if query: stmt=stmt.where(tenants.c.name.contains(query,autoescape=True))
    if state: stmt=stmt.where(effective==state)
    rows=[dict(r) for r in tx.execute(stmt.order_by(tenants.c.id).limit(limit+1)).mappings()]
    more=len(rows)>limit;rows=rows[:limit]
    return dict(tenants=rows,has_more=more,next_after=rows[-1]['id'] if more else None)
