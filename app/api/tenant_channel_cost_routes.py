from fastapi import Request,Query
from app.application import tenant_channel_costs as costs
from app.application.ports import persistence
from app.domain import tenant_channel_costs as rules

BASE='/api/account/tenants/{tenant_id}/channel-operations/costs'

def install_tenant_channel_cost_routes(app,engine,access,store):
    @app.get(BASE)
    def listing(tenant_id:str,request:Request,section:str=Query('rates',pattern='^(rates|usage|invoices|sources)$'),offset:int=Query(0,ge=0,le=2147483647),limit:int=Query(30,ge=1,le=100)):
        with engine.begin() as tx:
            access(tx,request,tenant_id,owner=True)
            persistence.tenants.lock_owner(tx,tenant_id)
            access(tx,request,tenant_id,owner=True)
            return store.listing(tx,tenant_id,section,offset,limit)

    @app.post(BASE+'/rates')
    def publish(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            _,uid=access(tx,request,tenant_id,True,True)
            return costs.publish(tx,store,tenant_id,uid,body)

    @app.post(BASE+'/usage')
    def record(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            _,uid=access(tx,request,tenant_id,True,True)
            return costs.record(tx,store,tenant_id,uid,body)

    @app.post(BASE+'/usage/{ident}/corrections')
    def correct(tenant_id:str,ident:str,body:dict,request:Request):
        with engine.begin() as tx:
            _,uid=access(tx,request,tenant_id,True,True)
            return costs.correct(tx,store,tenant_id,uid,ident,body)

    @app.get(BASE+'/usage/{ident}/history')
    def history(tenant_id:str,ident:str,request:Request,offset:int=Query(0,ge=0,le=2147483647),limit:int=Query(30,ge=1,le=100)):
        with engine.begin() as tx:
            access(tx,request,tenant_id,owner=True)
            persistence.tenants.lock_owner(tx,tenant_id)
            access(tx,request,tenant_id,owner=True)
            return store.history(tx,tenant_id,ident,offset,limit)

    @app.post(BASE+'/invoices/preview')
    def preview(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            access(tx,request,tenant_id,True,True)
            return costs.preview(tx,store,tenant_id,body)

    @app.post(BASE+'/invoices')
    def commit(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            _,uid=access(tx,request,tenant_id,True,True)
            return costs.commit(tx,store,tenant_id,uid,body)

    @app.get(BASE+'/invoices/{ident}')
    def report(tenant_id:str,ident:str,request:Request):
        with engine.begin() as tx:
            access(tx,request,tenant_id,owner=True)
            persistence.tenants.lock_owner(tx,tenant_id)
            access(tx,request,tenant_id,owner=True)
            return store.report(tx,tenant_id,ident)

    @app.post(BASE+'/invoices/{ident}/mapping')
    def map_line(tenant_id:str,ident:str,body:dict,request:Request):
        with engine.begin() as tx:
            _,uid=access(tx,request,tenant_id,True,True)
            return costs.map_line(tx,store,tenant_id,uid,ident,body)

    @app.get(BASE+'/invoices/{ident}/mapping')
    def mapping_history(tenant_id:str,ident:str,request:Request,line_ref:str=Query(...,max_length=160),offset:int=Query(0,ge=0,le=2147483647),limit:int=Query(30,ge=1,le=100)):
        rules.reference(line_ref)
        with engine.begin() as tx:
            access(tx,request,tenant_id,owner=True)
            persistence.tenants.lock_owner(tx,tenant_id)
            access(tx,request,tenant_id,owner=True)
            return store.mapping_history(tx,tenant_id,ident,line_ref,offset,limit)
