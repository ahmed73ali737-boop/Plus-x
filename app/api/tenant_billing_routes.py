from fastapi import Request
from app.application import tenant_billing
from app.application.ports import persistence
from app.domain.accounts import require_platform


def install_tenant_billing_routes(app,engine,identify):
    @app.get('/api/account/tenants/{tenant_id}/billing')
    def status(tenant_id:str,request:Request):
        with engine.connect() as tx:
            user,_=identify(request,tx)
            return tenant_billing.status(tx,user,tenant_id)

    @app.post('/api/account/tenants/{tenant_id}/billing/{action}')
    def mutate(tenant_id:str,action:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return tenant_billing.mutate(tx,user,tenant_id,action,body)

    @app.get('/api/admin/tenants/{tenant_id}/billing')
    def admin_status(tenant_id:str,request:Request):
        from app.application import tenant_billing_ports as ports
        with engine.connect() as tx:
            actor,_=identify(request,tx)
            require_platform(actor)
            subscription=persistence.tenant_billing.get(tx,tenant_id)
            return {'subscription':subscription,'effective_status':tenant_billing.rules.effective_status(subscription,tenant_billing.now()),'invoices':persistence.tenant_billing.invoices(tx,tenant_id),
                    'payments':ports.payments.capability}

    @app.post('/api/admin/tenants/{tenant_id}/billing/invoices/{invoice_id}/reconcile')
    def reconcile(tenant_id:str,invoice_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            actor,_=identify(request,tx,True)
            return tenant_billing.reconcile(tx,actor,tenant_id,invoice_id,body)
