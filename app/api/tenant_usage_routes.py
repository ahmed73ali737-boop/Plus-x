from fastapi import Request, Response
from app.application import tenant_usage, storage_reconciliation


def install_tenant_usage_routes(app,engine,identify,verifier):
    @app.get('/api/account/tenants/{tenant_id}/usage')
    def status(tenant_id:str,request:Request,response:Response,after:str='',limit:int=25):
        response.headers['Cache-Control']='private, no-store'
        with engine.begin() as tx:
            user,_=identify(request,tx)
            return tenant_usage.status(tx,user,tenant_id,after,limit)

    @app.get('/api/account/tenants/{tenant_id}/usage/reconciliation')
    def reconcile(tenant_id:str,request:Request,response:Response,category:str,after:str='',limit:int=5):
        response.headers['Cache-Control']='private, no-store'
        with engine.begin() as tx:
            user,_=identify(request,tx)
            return storage_reconciliation.inspect_page(tx,user,tenant_id,category,after,limit,verifier)
