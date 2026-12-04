from fastapi import Request
from app.application import tenant_support_policy as service
from app.application.tenants import require_tenant_owner
from app.domain.tenants import require_active
from app.infrastructure.persistence.tenant_support_policy_repository import SqlTenantSupportPolicy

BASE='/api/account/tenants/{tenant_id}/support-policy'


def install_tenant_support_policy_routes(app,engine,identify):
    store=SqlTenantSupportPolicy()

    def access(tx,request,tenant_id,write=False):
        user,_=identify(request,tx,write)
        tenant=require_tenant_owner(tx,user,tenant_id,lock=True)
        # Previews are advisory operations for active tenants, never stale authority.
        require_active(tenant)
        return tenant,user['id']

    @app.get(BASE)
    def support_policy_get(tenant_id:str,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id)
            return {'policy':store.get(tx,tenant['id'])}

    @app.put(BASE)
    def support_policy_save(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return service.save(tx,store,tenant,uid,body)

    @app.post(BASE+'/preview')
    def support_policy_preview(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return service.preview(tx,store,tenant,uid,body)

    @app.post(BASE+'/apply')
    def support_policy_apply(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return service.apply(tx,store,tenant,uid,body)

    @app.post(BASE+'/escalate')
    def support_policy_escalate(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return service.apply(tx,store,tenant,uid,body,escalate=True)
