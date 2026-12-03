from typing import Literal

from fastapi import Query, Request
from app.application import tenant_support as support
from app.application.tenants import require_tenant_member
from app.domain.tenants import require_active

BASE='/api/account/tenants/{tenant_id}/support'


def install_tenant_support_routes(app,engine,identify):
    def access(tx,request,tenant_id,write=False):
        user,_=identify(request,tx,write)
        tenant = require_tenant_member(tx,user,tenant_id,lock=write)
        if write:
            require_active(tenant)
        return tenant,user['id']

    @app.get(BASE)
    def support_list(tenant_id:str,request:Request,offset:int=Query(0,ge=0),limit:int=Query(30,ge=1,le=100),
                     state:Literal['open','pending','closed']|None=None, kind:Literal['complaint','suggestion','request']|None=None,
                     priority:Literal['low','normal','high','urgent']|None=None, overdue:bool|None=None):
        with engine.connect() as tx:
            tenant,uid=access(tx,request,tenant_id)
            return support.list_tickets(tx,tenant,uid,offset,limit,dict(state=state,kind=kind,priority=priority,overdue=overdue))

    @app.post(BASE)
    def support_create(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return support.create(tx,tenant,uid,body)

    @app.get(BASE+'/{ticket_id}')
    def support_detail(tenant_id:str,ticket_id:str,request:Request,offset:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=100)):
        with engine.connect() as tx:
            tenant,uid=access(tx,request,tenant_id)
            return support.detail(tx,tenant,uid,ticket_id,offset,limit)

    @app.post(BASE+'/{ticket_id}/messages')
    def support_reply(tenant_id:str,ticket_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return support.reply(tx,tenant,uid,ticket_id,body)

    @app.patch(BASE+'/{ticket_id}')
    def support_triage(tenant_id:str,ticket_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return support.triage(tx,tenant,uid,ticket_id,body)

    @app.post(BASE+'/{ticket_id}/rating')
    def support_rate(tenant_id:str,ticket_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return support.rate(tx,tenant,uid,ticket_id,body)
