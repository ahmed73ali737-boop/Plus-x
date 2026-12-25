import asyncio
import json
from fastapi import Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from app.application import chat_recovery, tenant_chat as chat
from app.application import tenant_chat_moderation as moderation
from app.application.tenants import require_tenant_member
from app.domain.errors import DomainError
from app.domain.tenants import require_active
from app.infrastructure.chat_ws_broker import ChatRoomBroker

BASE='/api/account/tenants/{tenant_id}'
PRIVATE={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'}


class RecoveryObjection(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    scope: str = Field(pattern='^[a-f0-9]{64}$')
    revision: int = Field(ge=0, le=2147483647)
    objected: bool


def install_tenant_chat_routes(app, engine, identify, broker=None):
    broker = broker or ChatRoomBroker()

    def access(tx, request, tenant_id, write=False):
        user,_=identify(request,tx,write)
        tenant=require_tenant_member(tx,user,tenant_id,lock=True)
        if write:
            require_active(tenant)
        return tenant,user['id']

    @app.put(BASE+'/chat/rooms/{room_id}/recovery')
    def vote_recovery(tenant_id:str,room_id:str,body:dict,request:Request,response:Response):
        """Submit scope, revision and agree. Only agreement may include valid_days (1, 7, 30 or 90).
        Omit for untimed consent. Own timed vote returns valid_days and expires_at in UTC.
        At expiry, refresh revision before consenting again. An expired vote cannot authorize recovery.
        """
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            response.headers.update(PRIVATE)
            return chat_recovery.vote(tx,tenant,uid,room_id,body)

    @app.put(BASE+'/chat/rooms/{room_id}/recovery/objection')
    def object_recovery(tenant_id:str,room_id:str,body:RecoveryObjection,request:Request,response:Response):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            response.headers.update(PRIVATE)
            return chat_recovery.vote(tx,tenant,uid,room_id,body.model_dump(),objection=True)

    @app.post(BASE+'/chat/rooms/{room_id}/recovery/pause')
    def pause_recovery(tenant_id:str,room_id:str,body:dict,request:Request,response:Response):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            response.headers.update(PRIVATE)
            return chat_recovery.pause(tx,tenant,uid,room_id,body)

    @app.get(BASE+'/chat/recoveries')
    def recoveries(tenant_id:str,request:Request,response:Response,after:str=Query('',max_length=64),
                   limit:int=Query(20,ge=1,le=50)):
        with engine.begin() as tx:
            tenant,_=access(tx,request,tenant_id)
            response.headers.update(PRIVATE)
            return chat_recovery.queue(tx,tenant,after,limit)

    @app.post(BASE+'/chat/recoveries/{request_id}/decision')
    def decide_recovery(tenant_id:str,request_id:str,body:dict,request:Request,response:Response):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            response.headers.update(PRIVATE)
            return chat_recovery.decide(tx,tenant,uid,request_id,body)

    @app.get(BASE+'/chat/events')
    def events(tenant_id:str, request:Request, response:Response, after:str=Query('',max_length=64),
               limit:int=Query(50,ge=1,le=100)):
        with engine.begin() as tx:
            tenant,_=access(tx,request,tenant_id)
            response.headers.update(PRIVATE)
            return chat.list_events(tx,tenant,after,limit)

    @app.put(BASE+'/chat/rooms/{room_id}/continuation')
    def request_continuation(tenant_id:str,room_id:str,body:dict,request:Request,response:Response):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            response.headers.update(PRIVATE)
            return chat.request_continuation(tx,tenant,uid,room_id,body)

    @app.get(BASE+'/chat/continuations')
    def requested_rooms(tenant_id:str,request:Request,response:Response,after:str=Query('',max_length=64),
                        limit:int=Query(30,ge=1,le=100),
                        event_id:str|None=Query(None,min_length=1,max_length=64),
                        requester:str|None=Query(None,min_length=1,max_length=64)):
        with engine.begin() as tx:
            tenant,_=access(tx,request,tenant_id)
            response.headers.update(PRIVATE)
            return chat.requested_rooms(tx,tenant,after,limit,event_id,requester)

    @app.get(BASE+'/chat/continuations/mine')
    def own_requested_rooms(tenant_id:str,request:Request,response:Response,
                            after:str=Query('',max_length=64),limit:int=Query(30,ge=1,le=100),
                            event_id:str|None=Query(None,min_length=1,max_length=64)):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id)
            response.headers.update(PRIVATE)
            return chat.own_requested_rooms(tx,tenant,uid,after,limit,event_id)

    @app.post(BASE+'/chat/continuations/{request_id}/decline')
    def decline_request(tenant_id:str,request_id:str,body:dict,request:Request,response:Response):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            response.headers.update(PRIVATE)
            return chat.decline_continuation(tx,tenant,uid,request_id,body)

    @app.post(BASE+'/chat/continuations/{request_id}/accept')
    def accept_request(tenant_id:str,request_id:str,body:dict,request:Request,response:Response):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            response.headers.update(PRIVATE)
            return chat.accept_continuation(tx,tenant,uid,request_id,body)

    @app.get(BASE+'/chat/orphans')
    def orphans(tenant_id:str, request:Request, response:Response, after:str=Query('',max_length=64),
                limit:int=Query(30,ge=1,le=100)):
        with engine.begin() as tx:
            tenant,_=access(tx,request,tenant_id)
            response.headers.update(PRIVATE)
            return chat.list_orphans(tx,tenant,after,limit)

    @app.post(BASE+'/chat/rooms/{room_id}/successor')
    def continue_event(tenant_id:str,room_id:str,body:dict,request:Request,response:Response):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            response.headers.update(PRIVATE)
            return chat.continue_event(tx,tenant,uid,room_id,body)

    @app.get(BASE+'/chat/rooms')
    def rooms(tenant_id:str,request:Request,response:Response,offset:int=Query(0,ge=0),
              limit:int=Query(30,ge=1,le=100), archived:bool | None=Query(None)):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id)
            response.headers.update(PRIVATE)
            return chat.list_rooms(tx,tenant,uid,offset,limit,archived)

    @app.post(BASE+'/chat/rooms')
    def create(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            return chat.create(tx,tenant,uid,body)

    @app.get(BASE+'/chat/rooms/{room_id}')
    def detail(tenant_id:str,room_id:str,request:Request,response:Response,after:int=Query(0,ge=0),
               limit:int=Query(50,ge=1,le=100),after_moderation:int=Query(0,ge=0)):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id)
            response.headers.update(PRIVATE)
            return chat.detail(tx,tenant,uid,room_id,after,limit,after_moderation)

    @app.put(BASE+'/chat/rooms/{room_id}/archive')
    def archive(tenant_id:str,room_id:str,body:dict,request:Request,response:Response):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            response.headers.update(PRIVATE)
            return chat.archive(tx,tenant,uid,room_id,body)

    @app.post(BASE+'/chat/rooms/{room_id}/messages')
    def send(tenant_id:str,room_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,True)
            result = chat.send(tx,tenant,uid,room_id,body)
        broker.publish(tenant_id, room_id, {'type': 'message', 'room_id': room_id, 'message': result.get('message', result)})
        return result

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
        with engine.begin() as tx:
            tenant,_=access(tx,request,tenant_id)
            return chat.list_channels(tx,tenant)

    @app.put(BASE+'/channels/{channel}')
    def configure(tenant_id:str,channel:str,body:dict,request:Request):
        with engine.begin() as tx:
            tenant,_=access(tx,request,tenant_id,True)
            return chat.configure(tx,tenant,channel,body)

    @app.get(BASE+'/chat/moderation/policy')
    def moderation_policy(tenant_id:str,request:Request,response:Response):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            response.headers.update(PRIVATE)
            return moderation.policy(tx,user,tenant_id)

    @app.post(BASE+'/chat/rooms/{room_id}/messages/{message_id}/report')
    def report_message(tenant_id:str,room_id:str,message_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return moderation.report_message(tx,user,tenant_id,room_id,message_id,body)

    @app.get(BASE+'/chat/rooms/{room_id}/reports')
    def own_reports(tenant_id:str,room_id:str,request:Request,response:Response,
                    offset:int=Query(0,ge=0),limit:int=Query(30,ge=1,le=100)):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            response.headers.update(PRIVATE)
            return moderation.own_reports(tx,user,tenant_id,room_id,offset,limit)

    @app.get(BASE+'/chat/moderation')
    def moderation_queue(tenant_id:str,request:Request,response:Response,status:str='pending',
                         offset:int=Query(0,ge=0),limit:int=Query(30,ge=1,le=100)):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            response.headers.update(PRIVATE)
            return moderation.queue(tx,user,tenant_id,offset,limit,status)

    @app.post(BASE+'/chat/rooms/{room_id}/reports/{report_id}/consent')
    def report_consent(tenant_id:str,room_id:str,report_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return moderation.change_consent(tx,user,tenant_id,room_id,report_id,body)

    @app.get(BASE+'/chat/moderation/{report_id}/access')
    def moderation_access(tenant_id:str,report_id:str,request:Request,response:Response):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            response.headers.update(PRIVATE)
            return moderation.report_access(tx,user,tenant_id,report_id)

    @app.get(BASE+'/chat/moderation/{report_id}/reviewer-candidates')
    def reviewer_candidates(tenant_id:str,report_id:str,request:Request,response:Response,
                            offset:int=Query(0,ge=0),limit:int=Query(100,ge=1,le=100)):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            response.headers.update(PRIVATE)
            return moderation.reviewer_candidates(tx,user,tenant_id,report_id,offset,limit)

    @app.get(BASE+'/chat/moderation/{report_id}/reviewers')
    def reviewer_grants(tenant_id:str,report_id:str,request:Request,response:Response,
                        offset:int=Query(0,ge=0),limit:int=Query(30,ge=1,le=100)):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            response.headers.update(PRIVATE)
            return moderation.reviewer_grants(tx,user,tenant_id,report_id,offset,limit)

    @app.post(BASE+'/chat/moderation/{report_id}/reviewers')
    def assign_reviewer(tenant_id:str,report_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return moderation.assign_reviewer(tx,user,tenant_id,report_id,body)

    @app.post(BASE+'/chat/moderation/{report_id}/reviewers/{grant_id}/revoke')
    def revoke_reviewer(tenant_id:str,report_id:str,grant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return moderation.revoke_reviewer(tx,user,tenant_id,report_id,grant_id,body)

    @app.get(BASE+'/chat/moderation/{report_id}')
    def moderation_detail(tenant_id:str,report_id:str,request:Request,response:Response):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            response.headers.update(PRIVATE)
            return moderation.report_detail(tx,user,tenant_id,report_id)

    @app.post(BASE+'/chat/moderation/{report_id}/decision')
    def moderation_decision(tenant_id:str,report_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return moderation.decide(tx,user,tenant_id,report_id,body)

    @app.get(BASE+'/chat/rooms/{room_id}/messages/{message_id}/moderation')
    def message_moderation(tenant_id:str,room_id:str,message_id:str,request:Request,response:Response):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            response.headers.update(PRIVATE)
            return moderation.author_status(tx,user,tenant_id,room_id,message_id)

    @app.post(BASE+'/chat/rooms/{room_id}/messages/{message_id}/appeal')
    def moderation_appeal(tenant_id:str,room_id:str,message_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return moderation.appeal(tx,user,tenant_id,room_id,message_id,body)

    @app.post(BASE+'/chat/rooms/{room_id}/messages/{message_id}/appeal-consent')
    def appeal_consent(tenant_id:str,room_id:str,message_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return moderation.change_appeal_consent(tx,user,tenant_id,room_id,message_id,body)

    @app.get(BASE+'/chat/rooms/{room_id}/messages/{message_id}/appeals')
    def author_appeal_scopes(tenant_id:str,room_id:str,message_id:str,request:Request,response:Response,
                            offset:int=Query(0,ge=0),limit:int=Query(30,ge=1,le=100)):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            response.headers.update(PRIVATE)
            return moderation.author_appeal_scopes(tx,user,tenant_id,room_id,message_id,offset,limit)

    @app.post(BASE+'/chat/rooms/{room_id}/messages/{message_id}/appeals/{report_id}/consent')
    def specific_appeal_consent(tenant_id:str,room_id:str,message_id:str,report_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return moderation.change_appeal_consent(tx,user,tenant_id,room_id,message_id,body,report_id)

    @app.get(BASE+'/chat/rooms/{room_id}/stream')
    async def room_stream(tenant_id: str, room_id: str, request: Request):
        with engine.begin() as tx:
            tenant, uid = access(tx, request, tenant_id, False)
            chat.detail(tx, tenant, uid, room_id, 0, 1, 0)

        async def events():
            sub = broker.subscribe(tenant_id, room_id)
            _, queue = sub
            try:
                yield 'data: ' + json.dumps({'type': 'connected', 'tenant_id': tenant_id, 'room_id': room_id}) + '\n\n'
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=20.0)
                        yield 'data: ' + json.dumps(event, ensure_ascii=False) + '\n\n'
                    except asyncio.TimeoutError:
                        yield ': keepalive\n\n'
            finally:
                broker.unsubscribe(tenant_id, room_id, sub)

        return StreamingResponse(events(), media_type='text/event-stream', headers={
            **PRIVATE,
            'X-Accel-Buffering': 'no',
        })

    @app.websocket(BASE+'/chat/rooms/{room_id}/ws')
    async def room_ws(websocket: WebSocket, tenant_id: str, room_id: str):
        try:
            with engine.begin() as tx:
                tenant, uid = access(tx, websocket, tenant_id, False)
                chat.detail(tx, tenant, uid, room_id, 0, 1, 0)
        except DomainError:
            await websocket.close(code=4403)
            return
        except Exception:
            await websocket.close(code=4401)
            return
        await websocket.accept()
        sub = broker.subscribe(tenant_id, room_id)
        _, queue = sub
        await websocket.send_json({'type': 'connected', 'tenant_id': tenant_id, 'room_id': room_id})
        try:
            while True:
                recv_task = asyncio.create_task(websocket.receive_text())
                send_task = asyncio.create_task(queue.get())
                done, pending = await asyncio.wait({recv_task, send_task}, timeout=25, return_when=asyncio.FIRST_COMPLETED)
                for task in pending:
                    task.cancel()
                if not done:
                    await websocket.send_json({'type': 'ping'})
                    continue
                if recv_task in done:
                    try:
                        frame = recv_task.result()
                    except WebSocketDisconnect:
                        break
                    if frame == 'ping':
                        await websocket.send_json({'type': 'pong'})
                if send_task in done:
                    event = send_task.result()
                    await websocket.send_json(event)
        except WebSocketDisconnect:
            pass
        finally:
            broker.unsubscribe(tenant_id, room_id, sub)
