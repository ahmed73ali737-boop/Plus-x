from fastapi import APIRouter, Query, Request
from fastapi.responses import Response
from app.application import tenants, tenant_audit, tenant_audit_export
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

    @router.post('/{tenant_id}/lifecycle')
    def change_tenant_lifecycle(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_ = identify(request,tx,True)
            return tenants.lifecycle(tx,user,tenant_id,body)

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

    @router.get('/{tenant_id}/audit')
    def tenant_activity(tenant_id:str, request:Request, limit:int=Query(30,ge=1,le=100),
                        action:str|None=Query(None,max_length=80), actor_id:str|None=Query(None,max_length=64),
                        before_at:str|None=Query(None,min_length=1,max_length=64),
                        before_id:str|None=Query(None,min_length=1,max_length=64)):
        with engine.connect() as tx:
            user,_ = identify(request,tx)
            return tenant_audit.activity(tx,user,tenant_id,limit,action,actor_id,before_at,before_id)

    @router.get('/{tenant_id}/audit/export')
    def export_tenant_activity(tenant_id:str, request:Request,
                              action:str|None=Query(None,max_length=80),
                              actor_id:str|None=Query(None,max_length=64)):
        payload = tenant_audit_export.prepare(engine, lambda tx:identify(request,tx)[0],
                                              tenant_id,action,actor_id)
        # Check fresh session/account/ownership after the preparation snapshot closes.
        with engine.connect() as tx:
            user,_ = identify(request,tx)
            tenants.require_tenant_owner(tx,user,tenant_id)
        return Response(payload,media_type='application/json',headers={
            'Content-Disposition':'attachment; filename="tenant-audit.json"',
            'Cache-Control':'private, no-store', 'X-Content-Type-Options':'nosniff'})

    @router.post('/{tenant_id}/ownership-transfers')
    def propose_ownership_transfer(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_ = identify(request,tx,True)
            return tenants.propose_transfer(tx,user,tenant_id,body)

    @router.post('/{tenant_id}/ownership-transfers/{transfer_id}/accept')
    def accept_ownership_transfer(tenant_id:str,transfer_id:str,request:Request):
        with engine.begin() as tx:
            user,_ = identify(request,tx,True)
            tenants.accept_transfer(tx,user,tenant_id,transfer_id)
            return {'ok':True}

    @router.delete('/{tenant_id}/ownership-transfers/{transfer_id}')
    def cancel_ownership_transfer(tenant_id:str,transfer_id:str,request:Request):
        with engine.begin() as tx:
            user,_ = identify(request,tx,True)
            tenants.cancel_transfer(tx,user,tenant_id,transfer_id)
            return {'ok':True}

    app.include_router(router)
