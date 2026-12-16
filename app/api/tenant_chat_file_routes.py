from app.api.download_meter import FileDownload
from app.application.tenant_usage import admit_download
from urllib.parse import quote
from fastapi import Query, Request
from starlette.responses import Response
from starlette.concurrency import run_in_threadpool
from app.application import tenant_chat_files as chat
from app.application.tenants import require_tenant_member
from app.domain.tenants import require_active
from app.domain.errors import InvalidInput
from app.domain.tenant_chat_files import MAX_SIZE, metadata

BASE='/api/account/tenants/{tenant_id}/chat/rooms/{room_id}'
PRIVATE={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'}


def install_tenant_chat_file_routes(app,engine,identify,artifacts_factory,validate_payload):
    def access(tx,request,tid,rid,write=False):
        user,_=identify(request,tx,write)
        tenant=require_tenant_member(tx,user,tid,lock=True)
        require_active(tenant)
        chat.authorized(tx,tenant,user['id'],rid)
        return tenant,user['id']

    def authorize_upload(request,tid,rid):
        with engine.begin() as tx:
            access(tx,request,tid,rid,True)

    def save(request,tid,rid,mid,filename,media_type,key,data):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tid,rid,True)
            artifacts=artifacts_factory()
            try: return chat.upload(tx,tenant,uid,rid,mid,filename,media_type,key,data,artifacts)
            finally: artifacts.close()

    @app.post(BASE+'/messages/{message_id}/files')
    async def upload(tenant_id:str,room_id:str,message_id:str,request:Request,
                     filename:str=Query(...,max_length=160),media_type:str=Query(...,max_length=32),
                     request_key:str=Query(...,min_length=16,max_length=96)):
        await run_in_threadpool(authorize_upload,request,tenant_id,room_id)
        metadata(filename,media_type)
        if request.headers.get('content-encoding','identity')!='identity': raise InvalidInput('CHAT_FILE_ENCODING_INVALID')
        raw_length=request.headers.get('content-length')
        if raw_length is not None:
            try: length=int(raw_length)
            except ValueError: raise InvalidInput('CHAT_FILE_SIZE_INVALID')
            if not 0<length<=MAX_SIZE: raise InvalidInput('CHAT_FILE_SIZE_INVALID')
        content=bytearray()
        async for chunk in request.stream():
            if len(content)+len(chunk)>MAX_SIZE: raise InvalidInput('CHAT_FILE_SIZE_INVALID')
            content.extend(chunk)
        data=bytes(content)
        await run_in_threadpool(validate_payload,data,media_type)
        return await run_in_threadpool(save,request,tenant_id,room_id,message_id,filename,media_type,request_key,data)

    @app.get(BASE+'/files')
    def listing(tenant_id:str,room_id:str,request:Request,response:Response,
                after:str=Query('',max_length=64),limit:int=Query(50,ge=1,le=100)):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,room_id)
            response.headers.update(PRIVATE)
            return chat.listing(tx,tenant,uid,room_id,after,limit)

    @app.get(BASE+'/files/{file_id}')
    def download(tenant_id:str,room_id:str,file_id:str,request:Request):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,room_id)
            row=chat.download(tx,tenant,uid,room_id,file_id)
            artifacts=artifacts_factory()
            try: data=artifacts.read(row)
            finally: artifacts.close()
            ticket=admit_download(tx,tenant_id,'chat',len(data),
                receiver=uid if request.headers.get('X-PX-Receipt')=='v1' else None)
            # Bounded read under authority lock; never public FileResponse or path-based streaming.
            return FileDownload(engine,ticket,data,media_type='application/octet-stream',headers={**PRIVATE,
                'Content-Disposition':"attachment; filename=download; filename*=UTF-8''"+quote(row['filename'],safe=''),
                'Content-Security-Policy':"sandbox; default-src 'none'"})

    @app.get(BASE+'/search')
    def search(tenant_id:str,room_id:str,request:Request,response:Response,
               q:str=Query(...,min_length=1,max_length=200),after:int=Query(0,ge=0),limit:int=Query(30,ge=1,le=100)):
        with engine.begin() as tx:
            tenant,uid=access(tx,request,tenant_id,room_id)
            response.headers.update(PRIVATE)
            return chat.search(tx,tenant,uid,room_id,q,after,limit)
