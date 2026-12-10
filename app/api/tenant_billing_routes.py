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

    @app.get('/api/account/tenants/{tenant_id}/billing/history')
    def history(tenant_id:str,request:Request,after:str='',limit:int=25):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            return tenant_billing.history(tx,user,tenant_id,after,limit)

    @app.post('/api/account/tenants/{tenant_id}/billing/preview/proration')
    def preview_proration(tenant_id:str,body:dict,request:Request):
        from app.application.proration_preview import preview
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return preview(tx,user,tenant_id,body)

    @app.post('/api/account/tenants/{tenant_id}/billing/preview/change')
    def preview_change(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return tenant_billing.preview_change(tx,user,tenant_id,body)

    @app.post('/api/account/tenants/{tenant_id}/billing/{action}')
    def mutate(tenant_id:str,action:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return tenant_billing.mutate(tx,user,tenant_id,action,body)

    @app.get('/api/admin/tenants/{tenant_id}/billing')
    def admin_status(tenant_id:str,request:Request):
        with engine.connect() as tx:
            actor,_=identify(request,tx)
            require_platform(actor)
            from app.domain.errors import NotFound
            tenant=persistence.tenants.lock_owner(tx,tenant_id)
            tenant_billing.rules.check(tenant is not None,'TENANT_NOT_FOUND',NotFound)
            return tenant_billing.summary(tx,tenant_id,tenant)

    @app.post('/api/admin/tenants/{tenant_id}/billing/invoices/{invoice_id}/reconcile')
    def reconcile(tenant_id:str,invoice_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            actor,_=identify(request,tx,True)
            return tenant_billing.reconcile(tx,actor,tenant_id,invoice_id,body)
