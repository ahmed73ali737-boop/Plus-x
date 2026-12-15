/** Prepared DOM-like behavior cases. Not real-browser or production evidence. */
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';

function node(tag,attrs={},...children){
  const value={tag,attrs,children:children.flat(Infinity).filter(item=>item!==null&&item!==undefined&&item!==false),handlers:{},
    value:attrs.value??'',textContent:'',isConnected:true,hidden:false,disabled:false,open:!!attrs.open,
    append(...items){this.children.push(...items.flat(Infinity));},prepend(...items){this.children.unshift(...items);},
    replaceChildren(...items){for(const item of this.children)if(item&&typeof item==='object')item.isConnected=false;this.children=items.flat(Infinity);},
    addEventListener(name,handler){this.handlers[name]=handler;},querySelectorAll(selector){return flatten(this).filter(item=>item&&typeof item==='object'&&selector.split(',').includes(item.tag));}};
  Object.defineProperty(value,'selectedOptions',{get(){return this.children.filter(item=>item?.tag==='option'&&item.attrs.value===this.value);}});
  return value;
}
const h=node;
const field=(label,type='text',value='',attrs={})=>{const input=node('input',{'aria-label':label,type,value,...attrs});return{input,node:node('label',{},label,input)};};
const check=(label,checked=false)=>{const input=node('input',{'aria-label':label,type:'checkbox'});input.checked=checked;return{input,node:node('label',{},label,input)};};
const selectField=(label,options,value='')=>{const input=node('select',{'aria-label':label},...options.map(([key,name])=>node('option',{value:key},name)));input.value=value;return{input,node:node('label',{},label,input)};};
const button=(label,handler)=>{const value=node('button',{},label);value.handlers.click=handler;return value;};
const flatten=value=>[value,...(value?.children||[]).flatMap(item=>typeof item==='object'?flatten(item):[item])];
const text=value=>flatten(value).map(item=>typeof item==='object'?item.textContent||'':String(item)).filter(Boolean).join(' ');
const find=(root,predicate)=>flatten(root).find(item=>item&&typeof item==='object'&&predicate(item));
const tick=()=>new Promise(setImmediate);

const detailSource=readFileSync(new URL('../web/admin-metrics-details.mjs',import.meta.url),'utf8')
  .replace(/^import .*?;\s*$/gm,'').replace(/^export const /gm,'const ').replace('export function renderMetricsDetails','function renderMetricsDetails');
const detailContext={h};
runInNewContext(detailSource+'\nthis.renderMetricsDetails=renderMetricsDetails;this.BUCKET_LABELS=BUCKET_LABELS;this.GROUP_LABELS=GROUP_LABELS;this.METRICS_MESSAGES=METRICS_MESSAGES;',detailContext);

const requests=[],timers=new Map();let timerId=0;
const context={h,field,selectField,button,URLSearchParams,
  localInputToISO:value=>new Date(value).toISOString(),msg:error=>error.message,
  api:path=>new Promise((resolve,reject)=>requests.push({path,resolve,reject})),
  setInterval:handler=>{timers.set(++timerId,handler);return timerId;},clearInterval:id=>timers.delete(id),
  document:{visibilityState:'visible'},window:{print(){}},
  BUCKET_LABELS:detailContext.BUCKET_LABELS,GROUP_LABELS:detailContext.GROUP_LABELS,METRICS_MESSAGES:detailContext.METRICS_MESSAGES,
  renderMetricsHistory:()=>({updateReport(){},invalidate(){},block(){},dispose(){}}),
  renderMetricsDetails:report=>node('div',{},'DETAILS:'+report.marker)};
const dashboardSource=readFileSync(new URL('../web/admin-metrics.mjs',import.meta.url),'utf8')
  .replace(/^import .*?;\s*$/gm,'').replace('export function renderMetricsDashboard','function renderMetricsDashboard');
runInNewContext(dashboardSource+'\nthis.renderMetricsDashboard=renderMetricsDashboard;',context);
const report=marker=>({marker,scope:{kind:'agency',site_id:'a'},visibility:{aggregate_only:false,contact_details:true,raw_export_allowed:true},
  generated_at:'2026-12-14T12:00:00Z',latest_received_at:'2026-12-14T11:00:00Z',filters:{},
  filter_options:{kinds:['visit','survey'],sources:['web','qr']},counts:{visit:1},source_counts:{web:1},notes:[],
  questions:{},question_labels:{},question_statistics:{},text_answer_counts:{},nps:{},rating_versions:{},
  groups:{cohort_options:[{key:'a / v1 / segment',title:'Segment'}]},follow_requests:[{name:'PRIVATE_CURRENT',received_at:'2026-12-14T11:00:00Z'}]});

const host=node('main');const dispose=context.renderMetricsDashboard({host,site:{id:'a'},sites:[]});
assert.equal(requests.length,1);
const refresh=find(host,item=>item.tag==='button'&&text(item)==='تحديث الآن');
void refresh.handlers.click();assert.equal(requests.length,2);
requests[1].resolve(report('new'));await tick();
assert.match(text(host),/DETAILS:new/);assert.match(text(host),/PRIVATE_CURRENT/);
requests[0].resolve(report('old'));await tick();
assert.doesNotMatch(text(host),/DETAILS:old/,'an older response must not replace the current request generation');

const form=find(host,item=>item.tag==='form');
const comparison=find(host,item=>item.attrs?.['aria-label']==='المقارنة الزمنية');
comparison.value='previous_period';form.handlers.submit({preventDefault(){}});
assert.equal(requests.length,2,'comparison without explicit bounds must not issue a request');
assert.match(text(host),/بداية ونهاية/);
find(host,item=>item.attrs?.['aria-label']==='الاستلام من — توقيت جهازك').value='2026-12-14T00:00';
find(host,item=>item.attrs?.['aria-label']==='الاستلام قبل — توقيت جهازك').value='2026-12-15T00:00';
const grouping=find(host,item=>item.attrs?.['aria-label']==='تجميع السجلات');
grouping.value='question';grouping.handlers.change();
const cohort=find(host,item=>item.attrs?.['aria-label']==='السؤال الفئوي والنسخة');cohort.value='a / v1 / segment';
form.handlers.submit({preventDefault(){}});
assert.equal(requests.length,3);
const parameters=new URLSearchParams(requests[2].path.split('?')[1]);
assert.equal(parameters.get('comparison'),'previous_period');assert.equal(parameters.get('group_by'),'question');
assert.equal(parameters.get('cohort'),'a / v1 / segment');
assert.doesNotMatch(text(host),/PRIVATE_CURRENT/,'private rows disappear before a new query completes');
requests[2].reject(Object.assign(new Error('offline'),{status:503}));await tick();
assert.match(text(host),/قديمة/);assert.doesNotMatch(text(host),/PRIVATE_CURRENT/);

void refresh.handlers.click();requests[3].resolve(report('fresh'));await tick();
const link=find(host,item=>item.tag==='a'&&item.attrs.href.includes('/metrics.csv'));
assert.equal(new URLSearchParams(link.attrs.href.split('?')[1]).get('cohort'),'a / v1 / segment');
void refresh.handlers.click();requests[4].reject(Object.assign(new Error('FORBIDDEN_SCOPE'),{status:403}));await tick();
assert.equal(timers.size,0);assert.doesNotMatch(text(host),/DETAILS:fresh|PRIVATE_CURRENT/);
dispose();

const laterHost=node('main');const laterDispose=context.renderMetricsDashboard({host:laterHost,site:{id:'b'}});
const laterRequest=requests.at(-1);laterDispose();laterRequest.resolve(report('wrong-scope'));await tick();
assert.doesNotMatch(text(laterHost),/DETAILS:wrong-scope/,'disposing a workspace ignores its pending response');

// Long distributions stay lazy and retain expansion state between report generations.
const opened=new Set();
const detailReport={time_series:{available:true,bucket:'day',included_record_count:0,invalid_received_at_count:0,rows:[{
  start:'2026-12-14T00:00:00Z',until:'2026-12-15T00:00:00Z',window_from:'2026-12-14T00:00:00Z',window_until:'2026-12-15T00:00:00Z',
  partial_boundary:false,window_complete:false,submission_count:0,counts:{}}]},question_labels:{}};
const first=detailContext.renderMetricsDetails(detailReport,id=>id,opened);
const expandable=find(first,item=>item.tag==='details');
assert.equal(expandable.children.length,1,'collapsed tables are not built yet');
expandable.open=true;expandable.handlers.toggle();assert.equal(expandable.children.length,2);assert(opened.has('time_series'));
const next=detailContext.renderMetricsDetails(detailReport,id=>id,opened);
assert.equal(find(next,item=>item.tag==='details').open,true);assert.match(text(next),/لم تنتهِ بعد/);
assert.doesNotMatch(text(next),/NaN|Infinity|undefined/);

// History uses independent generation guards and preserves read/delete controls
// when a new-use policy blocks creating an additional artifact.
const scheduleSource=readFileSync(new URL('../web/admin-metrics-schedule.mjs',import.meta.url),'utf8')
  .replace(/^import .*?;\s*$/gm,'').replace(/^export const /gm,'const ').replace(/^export function /gm,'function ');
const scheduleContext={h,field,check};
runInNewContext(scheduleSource+'\nthis.renderAnalyticsSchedule=renderAnalyticsSchedule;this.SCHEDULE_ERRORS=SCHEDULE_ERRORS;',scheduleContext);
const scheduleChanges=[];
const manualSchedule=scheduleContext.renderAnalyticsSchedule({rule:{enabled:true,revision:3},onChange:body=>scheduleChanges.push(body)});
const intervalInput=find(manualSchedule,item=>item.tag==='input'&&item.attrs.type==='number');
const consentInput=find(manualSchedule,item=>item.tag==='input'&&item.attrs.type==='checkbox');
assert.equal(intervalInput.value,'');assert.equal(consentInput.checked,false);
find(manualSchedule,item=>item.tag==='form').handlers.submit({preventDefault(){}});
assert.equal(scheduleChanges.length,0,'existing rules never enable periodic evaluation implicitly');
intervalInput.value='30';consentInput.checked=true;
find(manualSchedule,item=>item.tag==='form').handlers.submit({preventDefault(){}});
assert.deepEqual(JSON.parse(JSON.stringify(scheduleChanges[0])),{mode:'enable',revision:0,rule_revision:3,interval_minutes:30,consent:true,consent_version:1});
assert.match(text(manualSchedule),/التنفيذ يحتاج أمر دفعة/);
const activeSchedule=scheduleContext.renderAnalyticsSchedule({rule:{enabled:true,revision:4,schedule:{revision:2,state:'active',status:'due',interval_minutes:30}},onChange:body=>scheduleChanges.push(body)});
assert.match(text(activeSchedule),/بانتظار دفعة يشغّلها المشغّل/);
find(activeSchedule,item=>item.tag==='button'&&text(item)==='إيقاف الجدولة').attrs.onclick();
assert.equal(scheduleChanges.at(-1).mode,'pause');assert.equal(scheduleChanges.at(-1).revision,2);
const disabledSchedule=scheduleContext.renderAnalyticsSchedule({rule:{enabled:false,revision:5,schedule:{revision:3,state:'paused',status:'paused'}},onChange:()=>assert.fail('a stopped rule cannot opt in through rendering')});
assert.equal(find(disabledSchedule,item=>item.tag==='form'),undefined);
assert.match(text(disabledSchedule),/لا يعيد تشغيل جدولتها السابقة تلقائيًا/);
const historySource=readFileSync(new URL('../web/admin-metrics-history.mjs',import.meta.url),'utf8')
  .replace(/^import .*?;\s*$/gm,'').replace('export function renderMetricsHistory','function renderMetricsHistory');
const historyRequests=[];let historyActive=true;
const historyContext={h,field,selectField,msg:error=>error.message,window:{confirm:()=>true},
  renderAnalyticsSchedule:scheduleContext.renderAnalyticsSchedule,SCHEDULE_ERRORS:scheduleContext.SCHEDULE_ERRORS,
  api:(path,body,method)=>new Promise((resolve,reject)=>historyRequests.push({path,body,method,resolve,reject})),
  renderMetricsDetails:()=>node('div',{},'Saved aggregate details')};
runInNewContext(historySource+'\nthis.renderMetricsHistory=renderMetricsHistory;',historyContext);
const historyHost=node('main');
const controller=historyContext.renderMetricsHistory({host:historyHost,site:{id:'a'},isActive:()=>historyActive});
const emptyHistory={snapshots:[],rules:[],unavailable_rules:[],events:[],limits:{event_count:100,event_days:30}};
controller.updateReport({...report('live'),local_alert_options:[]});
historyRequests[0].resolve(emptyHistory);await tick();
assert.match(text(historyHost),/30 يومًا/);assert.match(text(historyHost),/20 لقطة/);assert.match(text(historyHost),/يحذف الأقدم/);
const saveForm=find(historyHost,item=>item.tag==='form');
find(historyHost,item=>item.attrs?.['aria-label']==='اسم اللقطة').value='Report A';
saveForm.handlers.submit({preventDefault(){}});assert.equal(historyRequests.length,2);
assert.equal(historyRequests[1].body.filters.received_until,'2026-12-14T12:00:00Z');
const retryKey=historyRequests[1].body.request_key;
historyRequests[1].reject(Object.assign(new Error('offline'),{status:503}));await tick();
saveForm.handlers.submit({preventDefault(){}});
assert.equal(historyRequests[2].body.request_key,retryKey,'ambiguous create retries retain their request key');
historyRequests[2].reject(Object.assign(new Error('UNSUBSCRIBED_GRACE_ENDED'),{status:403}));await tick();
assert.match(text(historyHost),/يبقى عرض السجل/);
assert(find(historyHost,item=>item.tag==='form'),'a new-use denial must not remove the history workspace');
saveForm.handlers.submit({preventDefault(){}});
const lateHistory=historyRequests.at(-1);controller.dispose();historyActive=false;
lateHistory.resolve({snapshot:{id:'hidden',expires_at:'2027-01-13T00:00:00Z'}});await tick();
assert.doesNotMatch(text(historyHost),/hidden|Report A/,'a disposed history generation cannot render an acknowledged write');
assert(historyRequests.every(item=>!item.path.endsWith('/evaluate')),'loading or refreshing reports never evaluates a local alert automatically');
historyActive=true;
const heldHost=node('main'),heldController=historyContext.renderMetricsHistory({host:heldHost,site:{id:'a'},isActive:()=>historyActive});
heldController.updateReport({...report('held'),local_alert_options:[]});
historyRequests.at(-1).resolve({...emptyHistory,visible_storage:{bytes:100,unmapped_count:0,unmapped_bytes:0},snapshot_retention:{legal_hold:true,held_count:20,retained_count:20,creation_blocked:true},
  snapshots:[{id:'held-snapshot',title:'Held report',created_at:'2026-12-14T11:00:00Z',expires_at:'2027-01-13T11:00:00Z',size_bytes:100,legal_hold:true}]});
await tick();
assert.match(text(heldHost),/تحفظ قانوني/);
assert.match(text(heldHost),/المعروضة فقط 100 بايت/);
assert.match(text(heldHost),/0 بايت خارج الحصص/);
assert.equal(find(heldHost,item=>item.tag==='button'&&text(item).includes('حفظ لقطة جديدة')).disabled,true);
assert.equal(find(heldHost,item=>item.tag==='button'&&text(item)==='حذف اللقطة'),undefined);
assert(find(heldHost,item=>item.tag==='button'&&text(item)==='عرض اللقطة'),'an active legal hold preserves unexpired read controls');
heldController.dispose();
console.log('METRICS_DASHBOARD_CONTRACT_PASS');
