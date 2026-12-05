from fastapi import Request, Query
from app.application import tenant_channel_operations as operations
from app.application.tenants import require_tenant_member
from app.domain.tenants import require_active, require_owner
from app.domain.errors import InvalidInput
from app.application.ports import persistence

BASE='/api/account/tenants/{tenant_id}/channel-operations'


def install_tenant_channel_routes(app, engine, identify, store, registry):
    def access(tx,request,tid,write=False,owner=False):
        user,_=identify(request,tx,write)
        tenant=require_tenant_member(tx,user,tid,lock=write)
        if write: require_active(tenant)
        if owner: require_owner(tenant)
        return tenant,user['id']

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

    @app.get(BASE)
    def listing(tenant_id:str,request:Request,offset:int=Query(0,ge=0),limit:int=Query(30,ge=1,le=100)):
        with engine.connect() as tx:
            tenant,_=access(tx,request,tenant_id,owner=True)
            result=store.listing(tx,tenant_id,offset,limit)
            result['channels']=[dict(x) for x in persistence.tenant_chat.channels(tx,tenant_id)]
            result['providers']={ch:registry.available(tenant_id,ch) for ch in operations.CHANNELS}
            return result

    @app.put(BASE+'/configuration/{channel}')
    def configure(tenant_id:str,channel:str,body:dict,request:Request):
        from app.domain.tenant_chat import channel as validate
        with engine.begin() as tx:
            access(tx,request,tenant_id,True,True)
            enabled,ref=validate(channel,body)
            if enabled and ref not in registry.available(tenant_id,channel):
                raise InvalidInput('CHANNEL_PROVIDER_NOT_PROVISIONED')
            persistence.tenant_chat.configure(tx,tenant_id,channel,enabled,ref)
            return {'ok':True}

    @app.get(BASE+'/intents/{ident}/attempts')
    def history(tenant_id:str,ident:str,request:Request):
        with engine.connect() as tx:
            access(tx,request,tenant_id,owner=True)
            return {'attempts':store.history(tx,tenant_id,ident)}

    @app.post(BASE+'/intents/{ident}')
    def action(tenant_id:str,ident:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,_=access(tx,request,tenant_id,True,True)
            return operations.action(tx,store,tenant,ident,body)

    @app.post(BASE+'/dispatch')
    def dispatch(tenant_id:str,body:dict,request:Request):
        if set(body)!={'confirm_send'} or body.get('confirm_send') is not True: raise InvalidInput('CHANNEL_SEND_CONFIRMATION_REQUIRED')
        with engine.begin() as tx:
            access(tx,request,tenant_id,True,True)
        return operations.dispatch(engine,store,registry,tenant_id,lambda tx: access(tx,request,tenant_id,True,True))

    from app.api.tenant_event_channel_routes import install_tenant_event_channel_routes
    install_tenant_event_channel_routes(app,engine,access,persistence.tenant_event_channels,registry)

    from app.api.tenant_channel_cost_routes import install_tenant_channel_cost_routes
    install_tenant_channel_cost_routes(app,engine,access,persistence.tenant_channel_costs)
