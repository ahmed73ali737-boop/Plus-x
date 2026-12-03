from fastapi import Request,Response,Query
from app.application import tenant_faq as faq


def install_tenant_faq_routes(app,engine,identify):
    @app.get('/api/public/faqs')
    def public(response:Response,tenant_id:str|None=Query(None,max_length=64),q:str=Query('',max_length=120)):
        response.headers['Cache-Control']='no-store'
        with engine.connect() as tx: return faq.published(tx,tenant_id,q)
    @app.get('/api/account/tenants/{tenant_id}/faqs')
    def member(tenant_id:str,request:Request,q:str=Query('',max_length=120)):
        with engine.connect() as tx:
            user,_=identify(request,tx);return faq.published(tx,tenant_id,q,user)
    @app.get('/api/account/tenants/{tenant_id}/faqs/manage')
    def manage(tenant_id:str,request:Request):
        with engine.connect() as tx:
            user,_=identify(request,tx);return faq.manage(tx,user,tenant_id)
    @app.put('/api/account/tenants/{tenant_id}/faqs/draft')
    def save(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True);return faq.change(tx,user,tenant_id,body,'save')
    @app.post('/api/account/tenants/{tenant_id}/faqs/publish')
    def publish(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True);return faq.change(tx,user,tenant_id,body,'publish')
    @app.get('/api/admin/faqs')
    def platform(request:Request):
        with engine.connect() as tx:
            user,_=identify(request,tx);return faq.manage(tx,user)
    @app.put('/api/admin/faqs/draft')
    def platform_save(body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True);return faq.change(tx,user,None,body,'save')
    @app.post('/api/admin/faqs/publish')
    def platform_publish(body:dict,request:Request):
        with engine.begin() as tx:
            user,_=identify(request,tx,True);return faq.change(tx,user,None,body,'publish')
