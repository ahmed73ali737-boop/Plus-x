import assert from 'node:assert/strict';
import { PulseXClient, PulseXError } from '../sdk/javascript/index.mjs';

const calls=[];
const fakeFetch=async (url,opts={})=>{
  calls.push({url,opts});
  if(url.endsWith('/api/auth/login')) return {ok:true,status:200,json:async()=>({user:{id:'u1'},csrf:'csrf-js'})};
  if(url.endsWith('/api/admin/sites')) return {ok:true,status:200,json:async()=>({sites:[]})};
  if(url.endsWith('/api/admin/sites/agency-01/devices') && opts.method==='GET') return {ok:true,status:200,json:async()=>({devices:[]})};
  if(url.endsWith('/api/public/events/demo/guests/register')) return {ok:true,status:200,json:async()=>({guest_number:'G-1111-2222-3333-4444',created:true,pass_token:'pass-token-0123456789abcdef0123456789abcdef'})};
  if(url.endsWith('/api/public/events/demo/guests/G-1111-2222-3333-4444')) return {ok:true,status:200,json:async()=>({guest_number:'G-1111-2222-3333-4444',status:'registered'})};
  if(url.endsWith('/api/device/events/event-demo/guest-manifest')) return {ok:true,status:200,json:async()=>({guests:[{guest_number:'G-1111-2222-3333-4444'}]})};
  if(url.includes('/api/device/events/event-demo/guests/G-1111-2222-3333-4444/validate?checkpoint=')) return {ok:true,status:200,json:async()=>({status:'valid',presence:'outside',guest:{guest_number:'G-1111-2222-3333-4444'}})};
  if(url.includes('/api/account/tenants/t1/metadata/records/rec1/attachments?') && opts.method==='POST') {
    const bodyText = JSON.stringify({attachment:{id:'att1',filename:'spec.pdf',size_bytes:opts.body.byteLength}});
    return {ok:true,status:200,arrayBuffer:async()=>new TextEncoder().encode(bodyText).buffer};
  }
  if(url.endsWith('/api/account/tenants/t1/metadata/records/rec1/attachments/att1/download') && opts.method==='GET') {
    return {ok:true,status:200,arrayBuffer:async()=>new Uint8Array([37,80,68,70]).buffer};
  }
  if(url.endsWith('/api/account/tenants/t1/metadata/records/rec1/attachments/missing/download')) {
    return {ok:false,status:404,json:async()=>({detail:'METADATA_ATTACHMENT_NOT_FOUND'})};
  }
  return {ok:true,status:200,json:async()=>({status:'ok'})};
};
const c=new PulseXClient({baseUrl:'http://localhost:4310',fetchImpl:fakeFetch});
const u=await c.login('a@example.test','password-long-enough');
assert.equal(u.id,'u1');
assert.equal(c.csrf,'csrf-js');
assert.deepEqual(await c.adminSites(),{sites:[]});
assert.equal(calls[0].opts.method,'POST');
assert.deepEqual(await c.devices('agency-01'),{devices:[]});
const guest=await c.registerGuest('demo','0777000000',{name:'Guest',passToken:'pass-token-0123456789abcdef0123456789abcdef'});
assert.equal(guest.guest_number,'G-1111-2222-3333-4444');
assert.equal((await c.publicGuest('demo',guest.guest_number)).status,'registered');
const manifest=await c.deviceGuestManifest('event-demo','device-secret-token');
assert.equal(manifest.guests.length,1);
const validated=await c.deviceValidateGuest('event-demo','G-1111-2222-3333-4444','device-secret-token','main');
assert.equal(validated.status,'valid');
const manifestCall=calls.find(x=>x.url.endsWith('/api/device/events/event-demo/guest-manifest'));
assert.equal(manifestCall.opts.headers['X-PulseX-Device-Token'],'device-secret-token');
await c.tenantDepartments('t1');
await c.myBusinessRoles('t1');
await c.assignBusinessRole('t1','r1','u2','d1');
await c.recordsAggregates('t1','def1','amount',{group_by:'state'});
await c.workflowInbox('t1');
await c.voteWorkflowRun('t1','run1','approve',{branchKey:'finance',reason:'ok'});
await c.processWorkflowEscalations('t1','run1');
await c.sendChatMessage('t1','room1','مرحبا');
assert.ok(calls.some(x=>x.url.endsWith('/api/account/tenants/t1/departments') && x.opts.method==='GET'));
assert.ok(calls.some(x=>x.url.endsWith('/api/account/tenants/t1/business-roles/me') && x.opts.method==='GET'));
assert.ok(calls.some(x=>x.url.endsWith('/api/account/tenants/t1/business-roles/r1/assignments') && x.opts.method==='POST'));
assert.ok(calls.some(x=>x.url.includes('/api/account/tenants/t1/metadata/records-aggregates?definition_id=def1&metric_field=amount&group_by=state')));
assert.ok(calls.some(x=>x.url.endsWith('/api/account/tenants/t1/metadata/workflows/inbox') && x.opts.method==='GET'));
assert.ok(calls.some(x=>x.url.endsWith('/api/account/tenants/t1/metadata/workflows/run1/vote') && x.opts.method==='POST'));
assert.ok(calls.some(x=>x.url.endsWith('/api/account/tenants/t1/metadata/workflows/process-escalations?run_id=run1') && x.opts.method==='POST'));
assert.ok(calls.some(x=>x.url.endsWith('/api/account/tenants/t1/chat/rooms/room1/messages') && x.opts.method==='POST'));
await c.tenantOverview('t1');
await c.tenantAudit('t1',{action:'tenant_department_created'});
await c.updateComputedField('t1','def1','cf1',{precision:3});
await c.updateWorkflowPolicy('t1','def1','pol1',{sla_hours:12});
assert.ok(calls.some(x=>x.url.endsWith('/api/account/tenants/t1/overview') && x.opts.method==='GET'));
assert.ok(calls.some(x=>x.url.endsWith('/api/account/tenants/t1/audit?action=tenant_department_created') && x.opts.method==='GET'));
assert.ok(calls.some(x=>x.url.endsWith('/api/account/tenants/t1/metadata/definitions/def1/computed-fields/cf1') && x.opts.method==='PATCH'));
assert.ok(calls.some(x=>x.url.endsWith('/api/account/tenants/t1/metadata/definitions/def1/workflow-policies/pol1') && x.opts.method==='PATCH'));
const uploaded=await c.uploadRecordAttachment('t1','rec1','spec.pdf','application/pdf',new Uint8Array([37,80,68,70]),'contract_pdf');
assert.equal(uploaded.attachment.id,'att1');
assert.equal(uploaded.attachment.size_bytes,4);
const uploadCall=calls.find(x=>x.url.includes('/records/rec1/attachments?'));
assert.equal(uploadCall.opts.headers['X-CSRF'],'csrf-js');
assert.equal(uploadCall.opts.headers['Content-Type'],'application/pdf');
assert.ok(uploadCall.url.includes('field_key=contract_pdf'));
const downloaded=await c.downloadRecordAttachment('t1','rec1','att1');
assert.deepEqual([...downloaded],[37,80,68,70]);
await c.listRecordAttachments('t1','rec1');
await c.deleteRecordAttachment('t1','rec1','att1');
await assert.rejects(()=>c.downloadRecordAttachment('t1','rec1','missing'),err=>err instanceof PulseXError && err.status===404 && err.detail==='METADATA_ATTACHMENT_NOT_FOUND');
console.log(JSON.stringify({status:'passed',checks:27}));
