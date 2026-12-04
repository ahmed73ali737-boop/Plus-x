from typing import Literal
from fastapi import Query,Request,Response
from app.application import tenant_overview


def install_tenant_overview_routes(app,engine,identify):
    @app.get('/api/account/tenants/{tenant_id}/overview')
    def tenant_overview_get(tenant_id:str,request:Request,response:Response):
        response.headers['Cache-Control']='private, no-store'
        with engine.begin() as tx:
            user,_=identify(request,tx)
            return tenant_overview.overview(tx,user,tenant_id)

    @app.get('/api/admin/tenants')
    def tenant_directory_get(request:Request,response:Response,limit:int=Query(25,ge=1,le=100),
                             after:str|None=Query(None,min_length=1,max_length=64),
                             q:str=Query('',max_length=160),state:Literal['active','suspended','closed']|None=None):
        response.headers['Cache-Control']='private, no-store'
        with engine.connect() as tx:
            user,_=identify(request,tx)
            return tenant_overview.directory(tx,user,limit,after,q,state)
