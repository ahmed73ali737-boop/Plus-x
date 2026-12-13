from fastapi import Request
from app.application import billing_party


def install_billing_party_routes(app,engine,identify):
    @app.get('/api/account/tenants/{tenant_id}/billing-party')
    def status(tenant_id:str,request:Request,after:str='',limit:int=50):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            return billing_party.status(tx,user,tenant_id,after,limit)

    @app.put('/api/account/tenants/{tenant_id}/billing-party')
    def save(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return billing_party.save_profile(tx,user,tenant_id,body)

    @app.post('/api/account/tenants/{tenant_id}/billing-party/delegations')
    def delegate(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return billing_party.delegate(tx,user,tenant_id,body)

    @app.get('/api/account/tenants/{tenant_id}/billing-party/delegations/{user_id}')
    def delegation(tenant_id:str,user_id:str,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            return billing_party.delegation(tx,user,tenant_id,user_id)
