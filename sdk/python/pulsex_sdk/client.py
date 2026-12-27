from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
import http.cookiejar


class PulseXError(RuntimeError):
    def __init__(self, status: int, detail):
        super().__init__(f'PulseX API error {status}: {detail}')
        self.status = status
        self.detail = detail


class PulseXClient:
    """Small zero-dependency Python client for PulseX API v1 semantics.

    The current server keeps legacy `/api/...` URLs for compatibility while
    responses advertise `X-PulseX-API-Version: 1`.
    """

    def __init__(self, base_url: str, timeout: float = 20.0):
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))
        self.csrf: str | None = None

    def _request(self, method: str, path: str, payload=None, headers=None):
        body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8')
        req_headers = {'Accept': 'application/json'}
        if body is not None:
            req_headers['Content-Type'] = 'application/json'
        if self.csrf and method.upper() in {'POST','PUT','PATCH','DELETE'}:
            req_headers['X-CSRF'] = self.csrf
        if headers:
            req_headers.update(headers)
        req = urllib.request.Request(self.base_url + path, data=body, headers=req_headers, method=method.upper())
        try:
            with self.opener.open(req, timeout=self.timeout) as response:
                raw = response.read()
                return json.loads(raw.decode('utf-8')) if raw else None
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                detail = json.loads(raw.decode('utf-8')).get('detail')
            except Exception:
                detail = raw.decode('utf-8', errors='replace')
            raise PulseXError(exc.code, detail) from exc

    def health(self):
        return self._request('GET', '/api/health')

    def login(self, email: str, password: str):
        data = self._request('POST', '/api/auth/login', {'email': email, 'password': password})
        self.csrf = data['csrf']
        return data['user']

    def me(self):
        data = self._request('GET', '/api/auth/me')
        self.csrf = data.get('csrf', self.csrf)
        return data

    def logout(self):
        data = self._request('POST', '/api/auth/logout', {})
        self.csrf = None
        return data

    def public_site(self, slug: str):
        return self._request('GET', f'/api/public/site/{urllib.parse.quote(slug)}')

    def public_results(self, slug: str):
        return self._request('GET', f'/api/public/site/{urllib.parse.quote(slug)}/results')

    def collect(self, items: list[dict]):
        return self._request('POST', '/api/collect', {'items': items})

    def guest_config(self, event_slug: str):
        return self._request('GET', f'/api/public/events/{urllib.parse.quote(event_slug)}/guest-config')

    def register_guest(self, event_slug: str, phone: str, country_code: str = '+967', pass_token: str | None = None, **profile):
        payload={'phone': phone, 'country_code': country_code, 'consent': True, **profile}
        if pass_token:
            payload['pass_token']=pass_token
        return self._request('POST', f'/api/public/events/{urllib.parse.quote(event_slug)}/guests/register', payload)

    def sync_guests(self, event_slug: str, items: list[dict]):
        return self._request('POST', f'/api/public/events/{urllib.parse.quote(event_slug)}/guests/sync', {'items': items})

    def public_guest(self, event_slug: str, guest_number: str):
        return self._request('GET', f'/api/public/events/{urllib.parse.quote(event_slug)}/guests/{urllib.parse.quote(guest_number)}')

    def admin_sites(self):
        return self._request('GET', '/api/admin/sites')

    def admin_site(self, site_id: str):
        return self._request('GET', f'/api/admin/sites/{urllib.parse.quote(site_id)}')

    def save_site(self, site_id: str, draft_rev: int, config: dict):
        return self._request('PUT', f'/api/admin/sites/{urllib.parse.quote(site_id)}', {'draft_rev': draft_rev, 'config': config})

    def publish_site(self, site_id: str, draft_rev: int):
        return self._request('POST', f'/api/admin/sites/{urllib.parse.quote(site_id)}/publish', {'draft_rev': draft_rev})

    def metrics(self, site_id: str):
        return self._request('GET', f'/api/admin/sites/{urllib.parse.quote(site_id)}/metrics')

    def organizations(self):
        return self._request('GET', '/api/admin/organizations')

    def devices(self, site_id: str):
        return self._request('GET', f'/api/admin/sites/{urllib.parse.quote(site_id)}/devices')

    def create_device(self, site_id: str, name: str, device_type: str, app_version: str = ''):
        return self._request('POST', f'/api/admin/sites/{urllib.parse.quote(site_id)}/devices', {'name': name, 'device_type': device_type, 'app_version': app_version})

    def update_device(self, site_id: str, device_id: str, **changes):
        return self._request('PATCH', f'/api/admin/sites/{urllib.parse.quote(site_id)}/devices/{urllib.parse.quote(device_id)}', changes)

    def review_access_request(self, site_id: str, request_id: str, status: str):
        return self._request('PATCH', f'/api/admin/sites/{urllib.parse.quote(site_id)}/access-requests/{urllib.parse.quote(request_id)}', {'status': status})


    def event_guests(self, event_id: str):
        return self._request('GET', f'/api/admin/events/{urllib.parse.quote(event_id)}/guests')

    def register_event_guest(self, event_id: str, payload: dict):
        return self._request('POST', f'/api/admin/events/{urllib.parse.quote(event_id)}/guests', payload)

    def guest_checkins(self, event_id: str):
        return self._request('GET', f'/api/admin/events/{urllib.parse.quote(event_id)}/guest-checkins')

    def checkin_guest(self, event_id: str, payload: dict):
        return self._request('POST', f'/api/admin/events/{urllib.parse.quote(event_id)}/guest-checkins', payload)

    def device_guest_manifest(self, event_id: str, device_token: str):
        return self._request('GET', f'/api/device/events/{urllib.parse.quote(event_id)}/guest-manifest', headers={'X-PulseX-Device-Token': device_token})

    def device_validate_guest(self, event_id: str, guest_number: str, device_token: str, checkpoint: str = 'main'):
        path=f'/api/device/events/{urllib.parse.quote(event_id)}/guests/{urllib.parse.quote(guest_number)}/validate?checkpoint={urllib.parse.quote(checkpoint)}'
        return self._request('GET', path, headers={'X-PulseX-Device-Token': device_token})

    def device_guest_checkins(self, event_id: str, device_token: str, items: list[dict]):
        return self._request('POST', f'/api/device/events/{urllib.parse.quote(event_id)}/guest-checkins', {'items': items}, headers={'X-PulseX-Device-Token': device_token})

    def _request_bytes(self, method: str, path: str, data: bytes | None = None, content_type: str | None = None, headers=None) -> bytes:
        req_headers = {}
        if content_type:
            req_headers['Content-Type'] = content_type
        if self.csrf and method.upper() in {'POST', 'PUT', 'PATCH', 'DELETE'}:
            req_headers['X-CSRF'] = self.csrf
        if headers:
            req_headers.update(headers)
        req = urllib.request.Request(self.base_url + path, data=data, headers=req_headers, method=method.upper())
        try:
            with self.opener.open(req, timeout=self.timeout) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                detail = json.loads(raw.decode('utf-8')).get('detail')
            except Exception:
                detail = raw.decode('utf-8', errors='replace')
            raise PulseXError(exc.code, detail) from exc

    # ---- Tenant Spaces, Departments & Custom Business Roles ----

    def tenants(self):
        return self._request('GET', '/api/account/tenants')

    def create_tenant(self, name: str, request_key: str):
        return self._request('POST', '/api/account/tenants', {'name': name, 'request_key': request_key})

    def tenant_overview(self, tenant_id: str):
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/overview')

    def tenant_audit(self, tenant_id: str, **params):
        clean = {k: v for k, v in params.items() if v is not None}
        qs = f'?{urllib.parse.urlencode(clean)}' if clean else ''
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/audit{qs}')

    def tenant_departments(self, tenant_id: str):
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/departments')

    def create_department(self, tenant_id: str, payload: dict):
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/departments', payload)

    def update_department(self, tenant_id: str, department_id: str, payload: dict):
        return self._request('PATCH', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/departments/{urllib.parse.quote(department_id)}', payload)

    def delete_department(self, tenant_id: str, department_id: str):
        return self._request('DELETE', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/departments/{urllib.parse.quote(department_id)}')

    def tenant_business_roles(self, tenant_id: str):
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/business-roles')

    def my_business_roles(self, tenant_id: str):
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/business-roles/me')

    def create_business_role(self, tenant_id: str, payload: dict):
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/business-roles', payload)

    def update_business_role(self, tenant_id: str, role_id: str, payload: dict):
        return self._request('PATCH', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/business-roles/{urllib.parse.quote(role_id)}', payload)

    def delete_business_role(self, tenant_id: str, role_id: str):
        return self._request('DELETE', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/business-roles/{urllib.parse.quote(role_id)}')

    def assign_business_role(self, tenant_id: str, role_id: str, user_id: str, department_id: str | None = None):
        body = {'user_id': user_id}
        if department_id:
            body['department_id'] = department_id
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/business-roles/{urllib.parse.quote(role_id)}/assignments', body)

    def revoke_business_role(self, tenant_id: str, assignment_id: str):
        return self._request('DELETE', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/business-roles/assignments/{urllib.parse.quote(assignment_id)}')

    # ---- Metadata Definitions, Records & Bulk Import ----

    def metadata_definitions(self, tenant_id: str):
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/definitions')

    def metadata_records(self, tenant_id: str, definition_id: str, **params):
        qs = urllib.parse.urlencode({'definition_id': definition_id, **{k: v for k, v in params.items() if v is not None}})
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/records?{qs}')

    def create_metadata_record(self, tenant_id: str, payload: dict):
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/records', payload)

    def preview_metadata_import(self, tenant_id: str, payload: dict):
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/records/import/preview', payload)

    def commit_metadata_import(self, tenant_id: str, payload: dict):
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/records/import', payload)

    # ---- Private Record Attachments ----

    def list_record_attachments(self, tenant_id: str, record_id: str):
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/records/{urllib.parse.quote(record_id)}/attachments')

    def upload_record_attachment(self, tenant_id: str, record_id: str, filename: str, content_type: str, data: bytes, field_key: str = 'attachment'):
        qs = urllib.parse.urlencode({'filename': filename, 'content_type': content_type, 'field_key': field_key})
        raw = self._request_bytes(
            'POST',
            f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/records/{urllib.parse.quote(record_id)}/attachments?{qs}',
            data=data,
            content_type=content_type,
        )
        return json.loads(raw.decode('utf-8')) if raw else None

    def download_record_attachment(self, tenant_id: str, record_id: str, attachment_id: str) -> bytes:
        return self._request_bytes(
            'GET',
            f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/records/{urllib.parse.quote(record_id)}/attachments/{urllib.parse.quote(attachment_id)}/download',
        )

    def delete_record_attachment(self, tenant_id: str, record_id: str, attachment_id: str):
        return self._request('DELETE', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/records/{urllib.parse.quote(record_id)}/attachments/{urllib.parse.quote(attachment_id)}')

    # ---- Bulk Schema Version Migrations ----

    def list_schema_migrations(self, tenant_id: str, definition_id: str):
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/definitions/{urllib.parse.quote(definition_id)}/migrations')

    def preview_schema_migration(self, tenant_id: str, definition_id: str, payload: dict):
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/definitions/{urllib.parse.quote(definition_id)}/migrations/preview', payload)

    def commit_schema_migration(self, tenant_id: str, definition_id: str, payload: dict):
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/definitions/{urllib.parse.quote(definition_id)}/migrations', payload)

    def rollback_schema_migration(self, tenant_id: str, definition_id: str, migration_id: str, reason: str):
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/definitions/{urllib.parse.quote(definition_id)}/migrations/{urllib.parse.quote(migration_id)}/rollback', {'reason': reason})

    # ---- Computed Fields & Business Aggregates ----

    def list_computed_fields(self, tenant_id: str, definition_id: str):
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/definitions/{urllib.parse.quote(definition_id)}/computed-fields')

    def create_computed_field(self, tenant_id: str, definition_id: str, payload: dict):
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/definitions/{urllib.parse.quote(definition_id)}/computed-fields', payload)

    def update_computed_field(self, tenant_id: str, definition_id: str, field_id: str, payload: dict):
        return self._request('PATCH', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/definitions/{urllib.parse.quote(definition_id)}/computed-fields/{urllib.parse.quote(field_id)}', payload)

    def preview_computed_field(self, tenant_id: str, definition_id: str, payload: dict):
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/definitions/{urllib.parse.quote(definition_id)}/computed-fields/preview', payload)

    def delete_computed_field(self, tenant_id: str, definition_id: str, field_id: str):
        return self._request('DELETE', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/definitions/{urllib.parse.quote(definition_id)}/computed-fields/{urllib.parse.quote(field_id)}')

    def record_computed_values(self, tenant_id: str, record_id: str):
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/records/{urllib.parse.quote(record_id)}/computed')

    def records_aggregates(self, tenant_id: str, definition_id: str, metric_field: str, group_by: str | None = None, state: str | None = None, q: str = ''):
        params = {'definition_id': definition_id, 'metric_field': metric_field}
        if group_by:
            params['group_by'] = group_by
        if state:
            params['state'] = state
        if q:
            params['q'] = q
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/records-aggregates?{urllib.parse.urlencode(params)}')

    # ---- Parallel Timed Approval Workflows ----

    def list_workflow_policies(self, tenant_id: str, definition_id: str):
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/definitions/{urllib.parse.quote(definition_id)}/workflow-policies')

    def create_workflow_policy(self, tenant_id: str, definition_id: str, payload: dict):
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/definitions/{urllib.parse.quote(definition_id)}/workflow-policies', payload)

    def update_workflow_policy(self, tenant_id: str, definition_id: str, policy_id: str, payload: dict):
        return self._request('PATCH', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/definitions/{urllib.parse.quote(definition_id)}/workflow-policies/{urllib.parse.quote(policy_id)}', payload)

    def delete_workflow_policy(self, tenant_id: str, definition_id: str, policy_id: str):
        return self._request('DELETE', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/definitions/{urllib.parse.quote(definition_id)}/workflow-policies/{urllib.parse.quote(policy_id)}')

    def list_record_workflows(self, tenant_id: str, record_id: str):
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/records/{urllib.parse.quote(record_id)}/workflows')

    def start_workflow_run(self, tenant_id: str, record_id: str, policy_id: str, reason: str = ''):
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/records/{urllib.parse.quote(record_id)}/workflows', {'policy_id': policy_id, 'reason': reason})

    def vote_workflow_run(self, tenant_id: str, run_id: str, decision: str, branch_key: str | None = None, reason: str = ''):
        body = {'decision': decision, 'reason': reason}
        if branch_key:
            body['branch_key'] = branch_key
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/workflows/{urllib.parse.quote(run_id)}/vote', body)

    def cancel_workflow_run(self, tenant_id: str, run_id: str, reason: str):
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/workflows/{urllib.parse.quote(run_id)}/cancel', {'reason': reason})

    def workflow_inbox(self, tenant_id: str):
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/workflows/inbox')

    def process_workflow_escalations(self, tenant_id: str, run_id: str | None = None):
        qs = f'?{urllib.parse.urlencode({"run_id": run_id})}' if run_id else ''
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/metadata/workflows/process-escalations{qs}', {})

    # ---- Tenant Chat Rooms & Messages ----

    def chat_rooms(self, tenant_id: str):
        return self._request('GET', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/chat/rooms')

    def create_chat_room(self, tenant_id: str, payload: dict):
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/chat/rooms', payload)

    def send_chat_message(self, tenant_id: str, room_id: str, body: str):
        return self._request('POST', f'/api/account/tenants/{urllib.parse.quote(tenant_id)}/chat/rooms/{urllib.parse.quote(room_id)}/messages', {'body': body})
