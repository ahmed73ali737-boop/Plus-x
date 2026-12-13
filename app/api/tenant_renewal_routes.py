from fastapi import Request
from app.application import tenant_renewal


def install_tenant_renewal_routes(app,engine,identify):
    from app.infrastructure.persistence.tenant_renewal_repository import SqlTenantRenewals
    tenant_renewal.repository=SqlTenantRenewals()

    @app.get('/api/account/tenants/{tenant_id}/renewals')
    def status(tenant_id:str,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            return tenant_renewal.status(tx,user,tenant_id)

    @app.post('/api/account/tenants/{tenant_id}/renewals')
    def schedule(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return tenant_renewal.schedule(tx,user,tenant_id,body)

    @app.post('/api/account/tenants/{tenant_id}/renewals/plan-change/preview')
    def plan_change_preview(tenant_id:str,body:dict,request:Request):
        from app.application.scheduled_plan_change import preview
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return preview(tx,user,tenant_id,body)

    @app.post('/api/account/tenants/{tenant_id}/renewals/plan-change')
    def plan_change_schedule(tenant_id:str,body:dict,request:Request):
        from app.application.scheduled_plan_change import schedule as schedule_change
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return schedule_change(tx,user,tenant_id,body)

    @app.post('/api/account/tenants/{tenant_id}/renewals/{ident}/cancel')
    def cancel(tenant_id:str,ident:str,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return tenant_renewal.cancel(tx,user,tenant_id,ident)

    @app.post('/api/account/tenants/{tenant_id}/renewals/{ident}/apply')
    def apply(tenant_id:str,ident:str,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return tenant_renewal.apply(tx,user,tenant_id,ident)

    @app.get('/api/account/tenants/{tenant_id}/renewals/plans/{code}/{version}')
    def plan(tenant_id:str,code:str,version:int,request:Request):
        with engine.connect() as tx:
            user,_=identify(request,tx)
            return tenant_renewal.plan(tx,user,tenant_id,code,version)
