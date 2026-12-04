"""Personal internal inbox; every read revalidates live membership and authority."""
from typing import Literal
from fastapi import Query, Request
from app.application import tenant_notifications as inbox
from app.application.tenants import require_tenant_member

BASE='/api/account/tenants/{tenant_id}/notifications'


def install_tenant_notification_routes(app,engine,identify):
    def access(tx,request,tenant_id,write=False):
        user,_=identify(request,tx,write)
        return require_tenant_member(tx,user,tenant_id,lock=True),user['id']

    @app.get(BASE)
    def notification_list(tenant_id:str,request:Request,before:int=Query(0,ge=0,le=2147483647),limit:int=Query(30,ge=1,le=100),category:Literal['all','support','billing']='all',unread:bool=False):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id)
            return inbox.listing(tx,tenant,uid,before,limit,category,unread)

    @app.get(BASE+'/preferences')
    def notification_preferences(tenant_id:str,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id)
            return inbox.preferences(tx,tenant,uid)

    @app.put(BASE+'/preferences/{category}')
    def notification_preference(tenant_id:str,category:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return inbox.preferences(tx,tenant,uid,category,body)

    @app.post(BASE+'/read')
    def notification_read_batch(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return inbox.mark_batch(tx,tenant,uid,body)

    @app.patch(BASE+'/{notification_id}')
    def notification_read(tenant_id:str,notification_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return inbox.mark(tx,tenant,uid,notification_id,body)
