"""Scoped replacement for the legacy unregistered admin-media upload endpoint."""
from fastapi import APIRouter, Request, Query
from pydantic import BaseModel, ConfigDict, Field

from app.application import registered_media as media


class Adoption(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    tenant_id: str = Field(pattern='^[A-Za-z0-9_-]{1,64}$')
    site_id: str = Field(pattern='^[A-Za-z0-9_-]{1,64}$')
    request_key: str = Field(pattern='^[A-Za-z0-9_-]{1,96}$')
    name: str = Field(pattern=r'^[a-f0-9]{64}\.(png|jpg|mp4|webp)$')
    revision: int = Field(ge=0,le=2147483647)
    bytes: int = Field(ge=1,le=4194304)
    confirmed: bool = Field(strict=True)


def install_registered_media_routes(app,engine,identify,artifacts,verifier):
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

    @router.get('/api/admin/sites/{site_id}/media-candidates')
    def media_candidates(site_id:str,tenant_id:str,request:Request,offset:int=Query(0,ge=0),
                         revision:int|None=Query(None,ge=0)):
        with engine.begin() as tx:
            user,_=identify(request,tx)
            return media.candidates(tx,user,site_id,tenant_id,offset,revision,verifier)

    @router.post('/api/admin/media/adopt')
    def adopt_media(body:Adoption,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True)
            return media.adopt(tx,user,body.model_dump(),verifier)

    app.include_router(router)
