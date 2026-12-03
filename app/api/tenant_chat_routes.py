from fastapi import Query, Request
from app.application import tenant_chat as chat
from app.application.tenants import require_tenant_member
from app.domain.tenants import require_active

BASE='/api/account/tenants/{tenant_id}'


def install_tenant_chat_routes(app, engine, identify):
    def access(tx, request, tenant_id, write=False):
        user,_=identify(request,tx,write)
        tenant=require_tenant_member(tx,user,tenant_id,lock=write)
        if write:
            require_active(tenant)
        return tenant,user['id']

    @app.get(BASE+'/chat/rooms')
    def rooms(tenant_id:str,request:Request,offset:int=Query(0,ge=0),limit:int=Query(30,ge=1,le=100)):
        with engine.connect() as tx:
            tenant,uid=access(tx,request,tenant_id)
            return chat.list_rooms(tx,tenant,uid,offset,limit)

    @app.post(BASE+'/chat/rooms')
    def create(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return chat.create(tx,tenant,uid,body)

    @app.get(BASE+'/chat/rooms/{room_id}')
    def detail(tenant_id:str,room_id:str,request:Request,after:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=100)):
        with engine.connect() as tx:
            tenant,uid=access(tx,request,tenant_id)
            return chat.detail(tx,tenant,uid,room_id,after,limit)

    @app.post(BASE+'/chat/rooms/{room_id}/messages')
    def send(tenant_id:str,room_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return chat.send(tx,tenant,uid,room_id,body)

    @app.put(BASE+'/chat/rooms/{room_id}/read')
    def read(tenant_id:str,room_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return chat.read(tx,tenant,uid,room_id,body)

    @app.put(BASE+'/chat/rooms/{room_id}/participants/{user_id}')
    def add(tenant_id:str,room_id:str,user_id:str,request:Request):
        with engine.begin() as tx:
            tenant,_=access(tx,request,tenant_id,True)
            return chat.participant(tx,tenant,room_id,user_id)

    @app.delete(BASE+'/chat/rooms/{room_id}/participants/{user_id}')
    def remove(tenant_id:str,room_id:str,user_id:str,request:Request):
        with engine.begin() as tx:
            tenant,_=access(tx,request,tenant_id,True)
            return chat.participant(tx,tenant,room_id,user_id,True)

    @app.get(BASE+'/channels')
    def channels(tenant_id:str,request:Request):
        with engine.connect() as tx:
            tenant,_=access(tx,request,tenant_id)
            return chat.list_channels(tx,tenant)

    @app.put(BASE+'/channels/{channel}')
    def configure(tenant_id:str,channel:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,_=access(tx,request,tenant_id,True)
            return chat.configure(tx,tenant,channel,body)
