from fastapi import Request
from app.application import tenant_support_automation as service
from app.application.tenants import require_tenant_owner
from app.application.ports import persistence
from app.domain.tenants import require_active
from app.domain.errors import Unavailable
from app.infrastructure.persistence.tenant_support_automation_repository import SqlTenantSupportAutomation

BASE='/api/account/tenants/{tenant_id}/support-policy/automation'


def install_tenant_support_automation_routes(app,engine,identify):
    store=SqlTenantSupportAutomation()

    def access(tx,request,tenant_id,write=False):
        user,_=identify(request,tx,write)
        tenant=require_tenant_owner(tx,user,tenant_id,lock=True)
        if write:require_active(tenant)
        return tenant,user['id']

    @app.get(BASE)
    def support_automation_get(tenant_id:str,request:Request):
        with engine.begin() as tx:
            access(tx,request,tenant_id)
            return {'automation':service.view(tx,store,tenant_id,persistence.tenants.lock_owner(tx,tenant_id))}

    @app.put(BASE)
    def support_automation_save(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return service.save(tx,store,tenant,uid,body)

    @app.post(BASE+'/preview')
    def support_automation_preview(tenant_id:str,request:Request):
        with engine.begin() as tx:
            access(tx,request,tenant_id,True)
            return service.check(tx,store,tenant_id,preview=True)

    @app.post(BASE+'/run')
    def support_automation_run(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            result,failed=service.manual(tx,store,tenant,uid,body)
        if failed:raise Unavailable('SUPPORT_AUTOMATION_RUN_FAILED')
        return result
