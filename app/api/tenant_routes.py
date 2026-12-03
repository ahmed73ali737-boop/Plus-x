from fastapi import APIRouter, Request
from app.application import tenants
from app.application.ports import persistence


def install_tenant_routes(app, engine, identify):
    router = APIRouter(prefix='/api/account/tenants')

    @router.get('')
    def list_tenants(request: Request):
        with engine.connect() as tx:
            user,_ = identify(request,tx)
            return {'tenants':persistence.tenants.scope(tx,user['id'])}

    @router.post('')
    def create_tenant(body:dict,request:Request):
        with engine.begin() as tx:
            user,_ = identify(request,tx,True)
            return tenants.create(tx,user,body)

    @router.post('/invitations/inspect')
    def inspect_tenant_invitation(body:dict,request:Request):
        with engine.connect() as tx:
            user,_ = identify(request,tx,True)
            return tenants.invitation(tx,user,body.get('token'),False)

    @router.post('/invitations/accept')
    def accept_tenant_invitation(body:dict,request:Request):
        with engine.begin() as tx:
            user,_ = identify(request,tx,True)
            return tenants.invitation(tx,user,body.get('token'),True)

    @router.get('/{tenant_id}')
    def get_tenant(tenant_id:str,request:Request):
        with engine.connect() as tx:
            user,_ = identify(request,tx)
            return tenants.detail(tx,user,tenant_id)

    @router.post('/{tenant_id}/invitations')
    def invite_to_tenant(tenant_id:str,request:Request):
        with engine.begin() as tx:
            user,_ = identify(request,tx,True)
            return tenants.issue(tx,user,tenant_id)

    @router.delete('/{tenant_id}/invitations/{invite_id}')
    def revoke_tenant_invitation(tenant_id:str,invite_id:str,request:Request):
        with engine.begin() as tx:
            user,_ = identify(request,tx,True)
            tenants.revoke(tx,user,tenant_id,invite_id)
            return {'ok':True}

    @router.delete('/{tenant_id}/members/{user_id}')
    def remove_tenant_member(tenant_id:str,user_id:str,request:Request):
        with engine.begin() as tx:
            user,_ = identify(request,tx,True)
            tenants.remove(tx,user,tenant_id,user_id)
            return {'ok':True}

    app.include_router(router)
