from fastapi import Request,Query
from app.application import tenant_event_channels as events,tenant_channel_operations as operations
from app.domain.errors import InvalidInput

BASE='/api/account/tenants/{tenant_id}/channel-operations/events'

def install_tenant_event_channel_routes(app,engine,access,store,registry):
    @app.get(BASE)
    def listing(tenant_id:str,request:Request,offset:int=Query(0,ge=0),limit:int=Query(30,ge=1,le=100)):
        with engine.connect() as tx:
            access(tx,request,tenant_id,owner=True)
            result=store.listing(tx,tenant_id,offset,limit)
            result['templates']={ch:registry.event_templates(tenant_id,ch) for ch in operations.CHANNELS}
            return result

    @app.put(BASE+'/policies/{category}/{channel}')
    def configure(tenant_id:str,category:str,channel:str,body:dict,request:Request):
        with engine.begin() as tx:
            _,uid=access(tx,request,tenant_id,True,True)
            return events.configure(tx,store,registry,tenant_id,uid,category,channel,body)

    @app.post(BASE+'/dispatch')
    def dispatch(tenant_id:str,body:dict,request:Request):
        if (set(body)!={'confirm_send','intent_id'} or body.get('confirm_send') is not True or
            not isinstance(body.get('intent_id'),str) or not 1<=len(body['intent_id'])<=64):raise InvalidInput('CHANNEL_SEND_CONFIRMATION_REQUIRED')
        return events.dispatch(engine,store,registry,tenant_id,lambda tx:access(tx,request,tenant_id,True,True),body['intent_id'])

    @app.get(BASE+'/intents/{ident}/attempts')
    def history(tenant_id:str,ident:str,request:Request):
        with engine.connect() as tx:
            access(tx,request,tenant_id,owner=True)
            return {'attempts':store.history(tx,tenant_id,ident),'receipts':store.receipt_history(tx,tenant_id,ident)}

    @app.post(BASE+'/intents/{ident}')
    def action(tenant_id:str,ident:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,_=access(tx,request,tenant_id,True,True)
            return operations.action(tx,store,tenant,ident,body)

    @app.post(BASE+'/intents/{ident}/receipt')
    def receipt(tenant_id:str,ident:str,body:dict,request:Request):
        if set(body)!={'confirm_query'} or body.get('confirm_query') is not True:raise InvalidInput('EVENT_CHANNEL_RECEIPT_CONFIRMATION_REQUIRED')
        with engine.begin() as tx:
            access(tx,request,tenant_id,True,True)
            return events.receipt(tx,store,registry,tenant_id,ident,lambda tx:access(tx,request,tenant_id,True,True))

    @app.get(BASE+'/preferences')
    def preferences(tenant_id:str,request:Request):
        with engine.connect() as tx:
            tenant,uid=access(tx,request,tenant_id)
            return operations.preferences(tx,store,tenant,uid)

    @app.put(BASE+'/preferences/{channel}')
    def consent(tenant_id:str,channel:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return operations.preferences(tx,store,tenant,uid,channel,body)
