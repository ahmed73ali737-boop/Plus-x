"""Authenticated asynchronous tenant audit exports; no public artifact mounts."""
from fastapi import APIRouter, Request
from app.api.download_meter import ExportDownload
from app.application import tenant_audit_exports as exports
from app.application.tenant_usage import admit_download


def install_tenant_audit_export_routes(app, engine, identify, artifacts_factory):
    router = APIRouter(prefix='/api/account/tenants/{tenant_id}/audit/exports')

    @router.post('',status_code=202)
    def request_export(tenant_id:str,body:dict,request:Request):
        with engine.begin() as tx:
            user,_ = identify(request,tx,True)
            # Fail explicitly on unsupported/private-storage configuration before
            # accepting a job that this host cannot deliver.
            artifacts = artifacts_factory()
            try: artifacts.check_capacity()
            finally: artifacts.close()
            return exports.request(tx,user,tenant_id,body)

    @router.get('')
    def list_exports(tenant_id:str,request:Request):
        with engine.connect() as tx:
            user,_ = identify(request,tx)
            return exports.listing(tx,user,tenant_id)

    @router.get('/{job_id}')
    def get_export(tenant_id:str,job_id:str,request:Request):
        with engine.connect() as tx:
            user,_ = identify(request,tx)
            return exports.status(tx,user,tenant_id,job_id)

    @router.post('/{job_id}/cancel')
    def cancel_export(tenant_id:str,job_id:str,request:Request):
        with engine.begin() as tx:
            user,_ = identify(request,tx,True)
            return exports.change(tx,user,tenant_id,job_id,'cancel')

    @router.post('/{job_id}/retry')
    def retry_export(tenant_id:str,job_id:str,request:Request):
        with engine.begin() as tx:
            user,_ = identify(request,tx,True)
            return exports.change(tx,user,tenant_id,job_id,'retry')

    @router.get('/{job_id}/download')
    def download_export(tenant_id:str,job_id:str,request:Request):
        artifacts = artifacts_factory()
        stream = None
        try:
            with engine.begin() as tx:
                user,_ = identify(request,tx)
                job,stream = exports.download(tx,user,tenant_id,job_id,artifacts)
                ticket=admit_download(tx,tenant_id,'audit_export',job['size_bytes'],
                    receiver=user['id'] if request.headers.get('X-PX-Receipt')=='v1' else None)
        except Exception:
            if stream is not None:
                stream.close()
            raise
        finally:
            artifacts.close()
        def chunks():
            try:
                while data := stream.read(65536): yield data
            finally: stream.close()
        return ExportDownload(engine,ticket,chunks(),media_type='application/json',headers={
            'Content-Disposition':'attachment; filename="tenant-audit.json"',
            'Content-Length':str(job['size_bytes']), 'Cache-Control':'private, no-store',
            'X-Content-Type-Options':'nosniff','X-Content-SHA256':job['sha256']})

    app.include_router(router)
