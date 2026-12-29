export class PulseXError extends Error {
  constructor(status, detail) {
    super(`PulseX API error ${status}: ${detail}`);
    this.status = status;
    this.detail = detail;
  }
}

export class PulseXClient {
  constructor({ baseUrl = '', fetchImpl = globalThis.fetch } = {}) {
    if (!fetchImpl) throw new Error('fetch implementation is required');
    this.baseUrl = baseUrl.replace(/\/$/, '');
    this.fetchImpl = fetchImpl;
    this.csrf = null;
  }

  async request(method, path, body, extraHeaders = {}) {
    const headers = { Accept: 'application/json', ...extraHeaders };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (this.csrf && ['POST','PUT','PATCH','DELETE'].includes(method)) headers['X-CSRF'] = this.csrf;
    const response = await this.fetchImpl(this.baseUrl + path, {
      method,
      headers,
      credentials: 'include',
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const data = response.status === 204 ? null : await response.json();
    if (!response.ok) throw new PulseXError(response.status, data?.detail ?? data);
    return data;
  }

  async requestBytes(method, path, body, extraHeaders = {}) {
    const headers = { ...extraHeaders };
    if (this.csrf && ['POST','PUT','PATCH','DELETE'].includes(method)) headers['X-CSRF'] = this.csrf;
    const response = await this.fetchImpl(this.baseUrl + path, {
      method,
      headers,
      credentials: 'include',
      body,
    });
    if (!response.ok) {
      let detail = 'REQUEST_FAILED';
      try { const data = await response.json(); detail = data?.detail ?? data; } catch {}
      throw new PulseXError(response.status, detail);
    }
    return new Uint8Array(await response.arrayBuffer());
  }

  health() { return this.request('GET', '/api/health'); }
  async login(email, password) {
    const data = await this.request('POST', '/api/auth/login', { email, password });
    this.csrf = data.csrf;
    return data.user;
  }
  async me() {
    const data = await this.request('GET', '/api/auth/me');
    this.csrf = data.csrf ?? this.csrf;
    return data;
  }
  async logout() {
    const data = await this.request('POST', '/api/auth/logout', {});
    this.csrf = null;
    return data;
  }
  publicSite(slug) { return this.request('GET', `/api/public/site/${encodeURIComponent(slug)}`); }
  publicResults(slug) { return this.request('GET', `/api/public/site/${encodeURIComponent(slug)}/results`); }
  collect(items) { return this.request('POST', '/api/collect', { items }); }
  guestConfig(eventSlug) { return this.request('GET', `/api/public/events/${encodeURIComponent(eventSlug)}/guest-config`); }
  registerGuest(eventSlug, phone, { countryCode = '+967', passToken, ...profile } = {}) { return this.request('POST', `/api/public/events/${encodeURIComponent(eventSlug)}/guests/register`, { phone, country_code: countryCode, consent: true, ...(passToken ? { pass_token: passToken } : {}), ...profile }); }
  syncGuests(eventSlug, items) { return this.request('POST', `/api/public/events/${encodeURIComponent(eventSlug)}/guests/sync`, { items }); }
  publicGuest(eventSlug, guestNumber) { return this.request('GET', `/api/public/events/${encodeURIComponent(eventSlug)}/guests/${encodeURIComponent(guestNumber)}`); }
  adminSites() { return this.request('GET', '/api/admin/sites'); }
  adminSite(id) { return this.request('GET', `/api/admin/sites/${encodeURIComponent(id)}`); }
  saveSite(id, draftRev, config) { return this.request('PUT', `/api/admin/sites/${encodeURIComponent(id)}`, { draft_rev: draftRev, config }); }
  publishSite(id, draftRev) { return this.request('POST', `/api/admin/sites/${encodeURIComponent(id)}/publish`, { draft_rev: draftRev }); }
  metrics(id) { return this.request('GET', `/api/admin/sites/${encodeURIComponent(id)}/metrics`); }
  organizations() { return this.request('GET', '/api/admin/organizations'); }
  devices(id) { return this.request('GET', `/api/admin/sites/${encodeURIComponent(id)}/devices`); }
  createDevice(id, name, deviceType, appVersion = '') { return this.request('POST', `/api/admin/sites/${encodeURIComponent(id)}/devices`, { name, device_type: deviceType, app_version: appVersion }); }
  updateDevice(id, deviceId, changes) { return this.request('PATCH', `/api/admin/sites/${encodeURIComponent(id)}/devices/${encodeURIComponent(deviceId)}`, changes); }
  reviewAccessRequest(id, requestId, status) { return this.request('PATCH', `/api/admin/sites/${encodeURIComponent(id)}/access-requests/${encodeURIComponent(requestId)}`, { status }); }
  eventGuests(eventId) { return this.request('GET', `/api/admin/events/${encodeURIComponent(eventId)}/guests`); }
  registerEventGuest(eventId, payload) { return this.request('POST', `/api/admin/events/${encodeURIComponent(eventId)}/guests`, payload); }
  guestCheckins(eventId) { return this.request('GET', `/api/admin/events/${encodeURIComponent(eventId)}/guest-checkins`); }
  checkinGuest(eventId, payload) { return this.request('POST', `/api/admin/events/${encodeURIComponent(eventId)}/guest-checkins`, payload); }
  deviceGuestManifest(eventId, deviceToken) { return this.request('GET', `/api/device/events/${encodeURIComponent(eventId)}/guest-manifest`, undefined, { 'X-PulseX-Device-Token': deviceToken }); }
  deviceValidateGuest(eventId, guestNumber, deviceToken, checkpoint = 'main') { return this.request('GET', `/api/device/events/${encodeURIComponent(eventId)}/guests/${encodeURIComponent(guestNumber)}/validate?checkpoint=${encodeURIComponent(checkpoint)}`, undefined, { 'X-PulseX-Device-Token': deviceToken }); }
  deviceGuestCheckins(eventId, deviceToken, items) { return this.request('POST', `/api/device/events/${encodeURIComponent(eventId)}/guest-checkins`, { items }, { 'X-PulseX-Device-Token': deviceToken }); }

  // ---- Tenant Spaces, Departments & Custom Business Roles ----
  tenants() { return this.request('GET', '/api/account/tenants'); }
  createTenant(name, requestKey) { return this.request('POST', '/api/account/tenants', { name, request_key: requestKey }); }
  tenantOverview(tenantId) { return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/overview`); }
  tenantAudit(tenantId, params = {}) {
    const qs = new URLSearchParams(params).toString();
    return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/audit${qs ? '?' + qs : ''}`);
  }
  tenantDepartments(tenantId) { return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/departments`); }
  createDepartment(tenantId, payload) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/departments`, payload); }
  updateDepartment(tenantId, departmentId, payload) { return this.request('PATCH', `/api/account/tenants/${encodeURIComponent(tenantId)}/departments/${encodeURIComponent(departmentId)}`, payload); }
  deleteDepartment(tenantId, departmentId) { return this.request('DELETE', `/api/account/tenants/${encodeURIComponent(tenantId)}/departments/${encodeURIComponent(departmentId)}`); }
  tenantBusinessRoles(tenantId) { return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/business-roles`); }
  myBusinessRoles(tenantId) { return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/business-roles/me`); }
  createBusinessRole(tenantId, payload) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/business-roles`, payload); }
  updateBusinessRole(tenantId, roleId, payload) { return this.request('PATCH', `/api/account/tenants/${encodeURIComponent(tenantId)}/business-roles/${encodeURIComponent(roleId)}`, payload); }
  deleteBusinessRole(tenantId, roleId) { return this.request('DELETE', `/api/account/tenants/${encodeURIComponent(tenantId)}/business-roles/${encodeURIComponent(roleId)}`); }
  assignBusinessRole(tenantId, roleId, userId, departmentId) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/business-roles/${encodeURIComponent(roleId)}/assignments`, { user_id: userId, ...(departmentId ? { department_id: departmentId } : {}) }); }
  revokeBusinessRole(tenantId, assignmentId) { return this.request('DELETE', `/api/account/tenants/${encodeURIComponent(tenantId)}/business-roles/assignments/${encodeURIComponent(assignmentId)}`); }

  // ---- Metadata Definitions, Records, Attachments, Migrations, Computed & Workflows ----
  metadataDefinitions(tenantId) { return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/definitions`); }
  metadataRecords(tenantId, definitionId, params = {}) {
    const qs = new URLSearchParams({ definition_id: definitionId, ...params }).toString();
    return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/records?${qs}`);
  }
  createMetadataRecord(tenantId, payload) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/records`, payload); }
  previewMetadataImport(tenantId, payload) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/records/import/preview`, payload); }
  commitMetadataImport(tenantId, payload) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/records/import`, payload); }
  listRecordAttachments(tenantId, recordId) { return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/records/${encodeURIComponent(recordId)}/attachments`); }
  async uploadRecordAttachment(tenantId, recordId, filename, contentType, data, fieldKey = 'attachment') {
    const qs = new URLSearchParams({ filename, content_type: contentType, field_key: fieldKey }).toString();
    const raw = await this.requestBytes(
      'POST',
      `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/records/${encodeURIComponent(recordId)}/attachments?${qs}`,
      data,
      { 'Content-Type': contentType, Accept: 'application/json' },
    );
    return raw.byteLength ? JSON.parse(new TextDecoder().decode(raw)) : null;
  }
  downloadRecordAttachment(tenantId, recordId, attachmentId) {
    return this.requestBytes('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/records/${encodeURIComponent(recordId)}/attachments/${encodeURIComponent(attachmentId)}/download`);
  }
  deleteRecordAttachment(tenantId, recordId, attachmentId) { return this.request('DELETE', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/records/${encodeURIComponent(recordId)}/attachments/${encodeURIComponent(attachmentId)}`); }
  listSchemaMigrations(tenantId, definitionId) { return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/definitions/${encodeURIComponent(definitionId)}/migrations`); }
  previewSchemaMigration(tenantId, definitionId, payload) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/definitions/${encodeURIComponent(definitionId)}/migrations/preview`, payload); }
  commitSchemaMigration(tenantId, definitionId, payload) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/definitions/${encodeURIComponent(definitionId)}/migrations`, payload); }
  rollbackSchemaMigration(tenantId, definitionId, migrationId, reason) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/definitions/${encodeURIComponent(definitionId)}/migrations/${encodeURIComponent(migrationId)}/rollback`, { reason }); }
  listComputedFields(tenantId, definitionId) { return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/definitions/${encodeURIComponent(definitionId)}/computed-fields`); }
  createComputedField(tenantId, definitionId, payload) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/definitions/${encodeURIComponent(definitionId)}/computed-fields`, payload); }
  updateComputedField(tenantId, definitionId, fieldId, payload) { return this.request('PATCH', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/definitions/${encodeURIComponent(definitionId)}/computed-fields/${encodeURIComponent(fieldId)}`, payload); }
  previewComputedField(tenantId, definitionId, payload) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/definitions/${encodeURIComponent(definitionId)}/computed-fields/preview`, payload); }
  deleteComputedField(tenantId, definitionId, fieldId) { return this.request('DELETE', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/definitions/${encodeURIComponent(definitionId)}/computed-fields/${encodeURIComponent(fieldId)}`); }
  recordComputedValues(tenantId, recordId) { return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/records/${encodeURIComponent(recordId)}/computed`); }
  recordsAggregates(tenantId, definitionId, metricField, params = {}) {
    const qs = new URLSearchParams({ definition_id: definitionId, metric_field: metricField, ...params }).toString();
    return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/records-aggregates?${qs}`);
  }
  listWorkflowPolicies(tenantId, definitionId) { return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/definitions/${encodeURIComponent(definitionId)}/workflow-policies`); }
  createWorkflowPolicy(tenantId, definitionId, payload) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/definitions/${encodeURIComponent(definitionId)}/workflow-policies`, payload); }
  updateWorkflowPolicy(tenantId, definitionId, policyId, payload) { return this.request('PATCH', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/definitions/${encodeURIComponent(definitionId)}/workflow-policies/${encodeURIComponent(policyId)}`, payload); }
  deleteWorkflowPolicy(tenantId, definitionId, policyId) { return this.request('DELETE', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/definitions/${encodeURIComponent(definitionId)}/workflow-policies/${encodeURIComponent(policyId)}`); }
  listRecordWorkflows(tenantId, recordId) { return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/records/${encodeURIComponent(recordId)}/workflows`); }
  startWorkflowRun(tenantId, recordId, policyId, reason = '') { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/records/${encodeURIComponent(recordId)}/workflows`, { policy_id: policyId, reason }); }
  voteWorkflowRun(tenantId, runId, decision, { branchKey, reason = '' } = {}) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/workflows/${encodeURIComponent(runId)}/vote`, { decision, reason, ...(branchKey ? { branch_key: branchKey } : {}) }); }
  cancelWorkflowRun(tenantId, runId, reason) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/workflows/${encodeURIComponent(runId)}/cancel`, { reason }); }
  workflowInbox(tenantId) { return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/workflows/inbox`); }
  processWorkflowEscalations(tenantId, runId) {
    const qs = runId ? `?${new URLSearchParams({ run_id: runId }).toString()}` : '';
    return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/metadata/workflows/process-escalations${qs}`, {});
  }
  chatRooms(tenantId) { return this.request('GET', `/api/account/tenants/${encodeURIComponent(tenantId)}/chat/rooms`); }
  createChatRoom(tenantId, payload) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/chat/rooms`, payload); }
  sendChatMessage(tenantId, roomId, body) { return this.request('POST', `/api/account/tenants/${encodeURIComponent(tenantId)}/chat/rooms/${encodeURIComponent(roomId)}/messages`, { body }); }
}

