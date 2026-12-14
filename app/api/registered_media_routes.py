"""Scoped replacement for the legacy unregistered admin-media upload endpoint."""
from fastapi import APIRouter, Request
from app.application import registered_media as media


def install_registered_media_routes(app,engine,identify,artifacts):
    router=APIRouter()

    @router.get('/api/admin/sites/{site_id}/media-scope')
    def media_scope(site_id:str,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            return media.scope(tx,user,site_id)

    @router.post('/api/admin/media')
    def upload(body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return media.upload(tx,user,body,artifacts)

    app.include_router(router)
