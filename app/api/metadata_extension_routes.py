"""Authenticated HTTP routes for tenant departments, custom business roles,
private metadata record attachments, bulk schema version migrations,
computed fields & business aggregates, and parallel timed approval workflows."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from app.application import metadata_access, metadata_extensions as ext
from app.domain.errors import InvalidInput
from app.domain.metadata_extensions import MAX_ATTACHMENT_BYTES

PRIVATE = {'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'}


def install_metadata_extension_routes(app, engine, identify, attachment_store, validate_attachment_bytes):
    router = APIRouter(prefix='/api/account/tenants/{tenant_id}')

    # ---- R04: Departments & Custom Business Roles ----
    @router.get('/departments')
    def tenant_departments_list(tenant_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return ext.list_departments(tx, user, tenant_id)

    @router.post('/departments')
    def tenant_departments_create(tenant_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.create_department(tx, user, tenant_id, body)

    @router.patch('/departments/{department_id}')
    def tenant_departments_update(tenant_id: str, department_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.update_department(tx, user, tenant_id, department_id, body)

    @router.delete('/departments/{department_id}')
    def tenant_departments_delete(tenant_id: str, department_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.delete_department(tx, user, tenant_id, department_id)

    @router.get('/business-roles')
    def tenant_business_roles_list(tenant_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return ext.list_business_roles(tx, user, tenant_id)

    @router.get('/business-roles/me')
    def tenant_business_roles_me(tenant_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return ext.my_business_roles(tx, user, tenant_id)

    @router.post('/business-roles')
    def tenant_business_roles_create(tenant_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.create_business_role(tx, user, tenant_id, body)

    @router.patch('/business-roles/{role_id}')
    def tenant_business_roles_update(tenant_id: str, role_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.update_business_role(tx, user, tenant_id, role_id, body)

    @router.delete('/business-roles/{role_id}')
    def tenant_business_roles_delete(tenant_id: str, role_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.delete_business_role(tx, user, tenant_id, role_id)

    @router.post('/business-roles/{role_id}/assignments')
    def tenant_business_roles_assign(tenant_id: str, role_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.assign_business_role(tx, user, tenant_id, role_id, body)

    @router.delete('/business-roles/assignments/{assignment_id}')
    def tenant_business_roles_revoke(tenant_id: str, assignment_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.revoke_business_role(tx, user, tenant_id, assignment_id)

    # ---- R03: Private Metadata Record Attachments ----
    @router.get('/metadata/records/{record_id}/attachments')
    def metadata_record_attachments_list(tenant_id: str, record_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return ext.list_attachments(tx, user, tenant_id, record_id)

    @router.post('/metadata/records/{record_id}/attachments')
    async def metadata_record_attachments_upload(
        tenant_id: str,
        record_id: str,
        request: Request,
        response: Response,
        filename: str = Query(..., max_length=160),
        content_type: str = Query(..., max_length=120),
        field_key: str = Query('attachment', max_length=48),
    ):
        response.headers.update(PRIVATE)
        if request.headers.get('content-encoding', 'identity') != 'identity':
            raise InvalidInput('METADATA_ATTACHMENT_INVALID')
        body = await request.body()
        if not (0 < len(body) <= MAX_ATTACHMENT_BYTES):
            raise InvalidInput('METADATA_ATTACHMENT_SIZE_INVALID')
        sha256_hex = await run_in_threadpool(validate_attachment_bytes, body, content_type)

        def _commit():
            with engine.begin() as tx:
                user = metadata_access.request_actor(identify, request, tx, True)
                return ext.upload_attachment(
                    tx, user, tenant_id, record_id, filename, content_type, field_key, body, sha256_hex, attachment_store,
                )

        return await run_in_threadpool(_commit)

    @router.get('/metadata/records/{record_id}/attachments/{attachment_id}/download')
    def metadata_record_attachments_download(tenant_id: str, record_id: str, attachment_id: str, request: Request):
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            row, data = ext.download_attachment(tx, user, tenant_id, record_id, attachment_id, attachment_store)
        return Response(
            content=data,
            media_type='application/octet-stream',
            headers={
                **PRIVATE,
                'Content-Disposition': "attachment; filename=attachment; filename*=UTF-8''" + quote(row['filename'], safe=''),
                'Content-Security-Policy': "sandbox; default-src 'none'",
            },
        )

    @router.delete('/metadata/records/{record_id}/attachments/{attachment_id}')
    def metadata_record_attachments_delete(tenant_id: str, record_id: str, attachment_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.delete_attachment(tx, user, tenant_id, record_id, attachment_id, attachment_store)

    # ---- R02: Bulk Schema Version Migrations ----
    @router.get('/metadata/definitions/{definition_id}/migrations')
    def metadata_schema_migrations_list(tenant_id: str, definition_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return ext.list_migrations(tx, user, tenant_id, definition_id)

    @router.post('/metadata/definitions/{definition_id}/migrations/preview')
    def metadata_schema_migrations_preview(tenant_id: str, definition_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.preview_migration(tx, user, tenant_id, definition_id, body)

    @router.post('/metadata/definitions/{definition_id}/migrations')
    def metadata_schema_migrations_commit(tenant_id: str, definition_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.commit_migration(tx, user, tenant_id, definition_id, body)

    @router.post('/metadata/definitions/{definition_id}/migrations/{migration_id}/rollback')
    def metadata_schema_migrations_rollback(tenant_id: str, definition_id: str, migration_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.rollback_migration(tx, user, tenant_id, definition_id, migration_id, body)

    # ---- R05: Computed Fields & Business Aggregates ----
    @router.get('/metadata/definitions/{definition_id}/computed-fields')
    def metadata_computed_fields_list(tenant_id: str, definition_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return ext.list_computed_fields(tx, user, tenant_id, definition_id)

    @router.post('/metadata/definitions/{definition_id}/computed-fields')
    def metadata_computed_fields_create(tenant_id: str, definition_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.create_computed_field(tx, user, tenant_id, definition_id, body)

    @router.post('/metadata/definitions/{definition_id}/computed-fields/preview')
    def metadata_computed_fields_preview(tenant_id: str, definition_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.preview_computed_field(tx, user, tenant_id, definition_id, body)

    @router.patch('/metadata/definitions/{definition_id}/computed-fields/{field_id}')
    def metadata_computed_fields_update(tenant_id: str, definition_id: str, field_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.update_computed_field(tx, user, tenant_id, definition_id, field_id, body)

    @router.delete('/metadata/definitions/{definition_id}/computed-fields/{field_id}')
    def metadata_computed_fields_delete(tenant_id: str, definition_id: str, field_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.delete_computed_field(tx, user, tenant_id, definition_id, field_id)

    @router.get('/metadata/records/{record_id}/computed')
    def metadata_record_computed_values(tenant_id: str, record_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return ext.record_computed_values(tx, user, tenant_id, record_id)

    @router.get('/metadata/records-aggregates')
    def metadata_records_aggregates(
        tenant_id: str,
        request: Request,
        response: Response,
        definition_id: str = Query(..., max_length=64),
        metric_field: str = Query(..., max_length=64),
        group_by: str | None = Query(None, max_length=64),
        state: str | None = Query(None, max_length=64),
        q: str = Query('', max_length=120),
    ):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return ext.records_aggregates(tx, user, tenant_id, definition_id, metric_field, group_by=group_by, state=state, q=q)

    # ---- R06: Parallel Timed Approval Workflows ----
    @router.get('/metadata/definitions/{definition_id}/workflow-policies')
    def metadata_workflow_policies_list(tenant_id: str, definition_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return ext.list_workflow_policies(tx, user, tenant_id, definition_id)

    @router.post('/metadata/definitions/{definition_id}/workflow-policies')
    def metadata_workflow_policies_create(tenant_id: str, definition_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.create_workflow_policy(tx, user, tenant_id, definition_id, body)

    @router.patch('/metadata/definitions/{definition_id}/workflow-policies/{policy_id}')
    def metadata_workflow_policies_update(tenant_id: str, definition_id: str, policy_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.update_workflow_policy(tx, user, tenant_id, definition_id, policy_id, body)

    @router.delete('/metadata/definitions/{definition_id}/workflow-policies/{policy_id}')
    def metadata_workflow_policies_delete(tenant_id: str, definition_id: str, policy_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.delete_workflow_policy(tx, user, tenant_id, definition_id, policy_id)

    @router.get('/metadata/records/{record_id}/workflows')
    def metadata_record_workflows_list(tenant_id: str, record_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return ext.list_record_workflows(tx, user, tenant_id, record_id)

    @router.post('/metadata/records/{record_id}/workflows')
    def metadata_record_workflows_start(tenant_id: str, record_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.start_workflow_run(tx, user, tenant_id, record_id, body)

    @router.post('/metadata/workflows/{run_id}/vote')
    def metadata_workflow_run_vote(tenant_id: str, run_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.vote_workflow_run(tx, user, tenant_id, run_id, body)

    @router.post('/metadata/workflows/{run_id}/cancel')
    def metadata_workflow_run_cancel(tenant_id: str, run_id: str, body: dict, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.cancel_workflow_run(tx, user, tenant_id, run_id, body)

    @router.post('/metadata/workflows/process-escalations')
    def metadata_workflow_process_escalations(tenant_id: str, request: Request, response: Response,
                                              run_id: str | None = Query(None, max_length=64)):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx, True)
            return ext.process_workflow_escalations(tx, user, tenant_id, force_run_id=run_id)

    @router.get('/metadata/workflows/inbox')
    def metadata_workflow_inbox(tenant_id: str, request: Request, response: Response):
        response.headers.update(PRIVATE)
        with engine.begin() as tx:
            user = metadata_access.request_actor(identify, request, tx)
            return ext.workflow_inbox(tx, user, tenant_id)

    app.include_router(router)
