from fastapi import APIRouter,Request,Query
from app.application import tenant_closure


def install_tenant_closure_routes(app,engine,identify):
    router=APIRouter(prefix='/api/account/tenants/{tenant_id}/closure')
    @router.get('/retention-preview')
    def preview(tenant_id: str, request: Request):
        with engine.begin() as tx:
            user, _ = identify(request, tx)
            return tenant_closure.retention_preview(tx, user, tenant_id)

    @router.get('')
    def get(tenant_id:str,request:Request,retention_days:int | None = Query(None,ge=1,le=36500)):
        """Preview an optional total duration in days. A plan never authorizes erasure."""
        with engine.begin() as tx:
            user,_=identify(request,tx)
            if retention_days is not None:
                return tenant_closure.plan_retention(tx,user,tenant_id,retention_days)
            return tenant_closure.detail(tx,user,tenant_id)
    def change(tenant_id,body,request,operation):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return tenant_closure.change(tx,user,tenant_id,body,operation)
    @router.post('')
    def close(tenant_id:str,body:dict,request:Request):
        """Close or extend using revision and total retention_days. Include plan_hash to pin a preview."""
        return change(tenant_id,body,request,'close')
    @router.post('/reopen')
    def reopen(tenant_id:str,body:dict,request:Request):
        return change(tenant_id,body,request,'reopen')
    @router.put('/hold')
    def hold(tenant_id:str,body:dict,request:Request):
        return change(tenant_id,body,request,'hold')
    app.include_router(router)
