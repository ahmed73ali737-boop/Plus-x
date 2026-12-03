"""Only authenticated site operators can record acceptance or rotate credentials."""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from app.application import device_acceptance


def install_device_acceptance_routes(app,engine,identify):
    router=APIRouter(prefix='/api/admin/sites/{sid}/devices/{did}')
    @router.get('/operations')
    def report(sid:str,did:str,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            return JSONResponse(device_acceptance.report(tx,user,sid,did),headers={'Cache-Control':'no-store'})
    @router.post('/rotate-token')
    def rotate(sid:str,did:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return JSONResponse(device_acceptance.rotate(tx,user,sid,did,body),headers={'Cache-Control':'no-store'})
    @router.put('/acceptance')
    def record(sid:str,did:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return JSONResponse(device_acceptance.record(tx,user,sid,did,body),headers={'Cache-Control':'no-store'})
    app.include_router(router)
