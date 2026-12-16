from fastapi import Request, Response
from pydantic import BaseModel, ConfigDict, Field
from app.application import tenant_usage, storage_reconciliation


class DownloadProof(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    digest: str = Field(pattern='^[a-f0-9]{64}$')


def install_tenant_usage_routes(app,engine,identify,verifier):
    @app.post('/api/account/tenants/{tenant_id}/usage/downloads/{receipt_id}/confirm')
    def confirm(tenant_id:str,receipt_id:str,body:DownloadProof,request:Request,response:Response):
        response.headers['Cache-Control']='private, no-store'
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return tenant_usage.confirm_download(tx,user,tenant_id,receipt_id,body.digest)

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
