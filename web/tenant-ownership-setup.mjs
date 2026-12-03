import {api,h,button,selectField,msg} from './ui.mjs';

const path='/api/admin/tenant-ownership-setup';
const buckets=[['event_ids','event','فعالية'],['agency_ids','agency','جهة'],['organization_ids','organization','مؤسسة']];
const reasons={MISSING_ASSIGNMENT:'اختر مساحة لكل مورد.',SPLIT_COMPONENT:'الموارد المترابطة يجب أن تتبع المساحة نفسها.',INVALID_REFERENCE:'توجد روابط غير صالحة؛ يلزم إصلاحها قبل المتابعة.',UNKNOWN_SITE_KIND:'يوجد نوع موقع غير معروف.',UNKNOWN_RESOURCE:'تغيرت الموارد؛ أعد تحميل الجرد.',UNKNOWN_TENANT:'المساحة غير موجودة.',INVALID_CURRENT_OWNER:'المساحة بلا مالك حالي صالح.',INACTIVE_CURRENT_OWNER:'حساب مالك المساحة غير نشط.',CURRENT_OWNER_NOT_MEMBER:'مالك المساحة ليس عضوًا فيها.',TENANT_NOT_ACTIVE:'المساحة غير نشطة.',EXISTING_RESOURCE_MAPPING_CONFLICT:'يوجد تعارض مع ملكية مسجلة.',DUPLICATE_ASSIGNMENT:'يوجد إسناد مكرر.',PREFLIGHT_CHANGED:'تغير الجرد أو المالك أو الخطة. أعد التحقق قبل التنزيل.',OWNERSHIP_SETUP_CLOSED:'تم التفعيل؛ أعد تحميل الحالة.',OWNERSHIP_PLAN_INVALID:'الخطة غير صالحة؛ أعد التحقق لمعرفة الأسباب.'};

export function makeOwnershipPlan(components, choices){
  return {schema:'plusx.tenant-ownership-plan/1',assignments:components.flatMap((group,index)=>
    choices[index]?buckets.flatMap(([bucket,kind])=>group[bucket].map(id=>({kind,id,tenant_id:choices[index]}))):[])};
}

function download(name,value){
  const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)+'\n'],{type:'application/json'}));
  const link=h('a',{href:url,download:name});document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}

export async function tenantOwnershipSetup(host){
  host.replaceChildren(h('p',{},'جارٍ تحميل جرد الملكية…'));
  let data;
  try{data=await api(path);}catch(error){host.replaceChildren(h('p',{role:'alert'},msg(error)));return;}
  const section=h('section',{dir:'rtl','aria-label':'إعداد ملكية الموارد'},h('h2',{},'إعداد ملكية الموارد الحالية'));
  host.replaceChildren(section);
  if(data.mode==='applied'){
    section.append(h('p',{class:'notice'},'تم تفعيل ملكية الموارد. هذه الصفحة تعرض إيصال التفعيل فقط.'),
      h('p',{},'وقت التفعيل: '+data.receipt.applied_at),h('code',{dir:'ltr'},data.receipt.snapshot_plan_sha256));
    return;
  }
  section.append(h('p',{class:'notice'},'هذه الخطوات لإعداد الخطة والتحقق منها وتنزيلها فقط. لا تغيّر الملكية ولا تفعّل العزل. يحتاج التفعيل إلى نافذة صيانة ينفذها مشغّل النظام بعد إيقاف الكتابات وأخذ نسخة احتياطية.'),
    h('h3',{},'١. مراجعة الجرد'),h('p',{},`فعاليات: ${data.counts.events} · جهات: ${data.counts.agencies} · مؤسسات: ${data.counts.organizations}`),
    h('p',{},'تُعرض المعرّفات فقط لحماية البيانات. لا يُختار مالك تلقائيًا. كل مجموعة مترابطة تحتاج اختيارًا صريحًا لمساحة واحدة.'),
    h('h3',{},'٢. اختيار المساحة المالكة لكل مجموعة'));
  const choices=[],selectors=[],status=h('div',{'aria-live':'polite'}),result=h('div',{});
  let verified=null,busy=false;
  const reset=()=>{verified=null;result.replaceChildren();};
  for(const [index,group] of data.components.entries()){
    const picker=selectField(`المساحة المالكة للمجموعة ${index+1}`,[['','اختر مساحة — مطلوب'],...data.tenants.filter(t=>t.eligible).map(t=>[t.id,`مساحة ${t.id}`])],'');
    selectors.push(picker.input);
    picker.input.addEventListener('change',()=>{choices[index]=picker.input.value;reset();status.textContent='تغير الاختيار؛ أعد التحقق.';});
    section.append(h('fieldset',{},h('legend',{},`المجموعة ${index+1}`),...buckets.map(([bucket,,label])=>h('p',{},label+': '+(group[bucket].join('، ')||'—'))),picker.node));
  }
  if(!data.tenants.some(t=>t.eligible))section.append(h('p',{role:'alert'},'لا توجد مساحة نشطة بمالك صالح. أكمل إعداد المساحات ومالكيها ثم أعد تحميل الجرد.'));
  async function run(action){
    if(busy)return;busy=true;selectors.forEach(el=>el.disabled=true);
    try{await action();}catch(error){reset();status.textContent=reasons[error.message]||msg(error);}
    finally{busy=false;selectors.forEach(el=>el.disabled=false);}
  }
  async function exportFile(reportOnly){
    if(!verified)return;
    await run(async()=>{
      const exported=await api(path+'/export',{plan:verified.plan,expected_fingerprint:verified.report.snapshot_plan_sha256});
      download(reportOnly?'tenant-ownership-preflight.json':'tenant-ownership-plan.json',reportOnly?exported.report:exported.plan);
      status.textContent='نُزّل الملف بعد إعادة التحقق. لم تُطبّق أي ملكية.';
    });
  }
  section.append(h('h3',{},'٣. التحقق والتنزيل'),status,button('التحقق من الخطة',()=>run(async()=>{
    reset();
    const response=await api(path+'/validate',{plan:makeOwnershipPlan(data.components,choices)});
    if(!response.report.valid){
      status.textContent='الخطة تحتاج تصحيحًا.';
      result.append(h('ul',{},response.report.blockers.map(issue=>h('li',{},reasons[issue.code]||issue.code,issue.id?' ('+issue.id+')':''))));
      return;
    }
    verified=response;status.textContent='الخطة صالحة للتنزيل، ولم تُطبّق بعد.';
    result.append(h('p',{},`عدد الإسنادات: ${response.report.assignment_count}`),
      h('p',{},'بصمة الجرد والخطة:'),h('code',{dir:'ltr',style:'overflow-wrap:anywhere'},response.report.snapshot_plan_sha256),
      button('تنزيل خطة الملكية',()=>exportFile(false)),button('تنزيل تقرير التحقق',()=>exportFile(true)),
      h('p',{class:'notice'},'سلّم الخطة والتقرير لمشغّل النظام لتنفيذ التفعيل في الصيانة. أي تغيير في الموارد أو المالك أو الخطة يستلزم إعادة التحقق.'));
  })),button('إعادة تحميل الجرد',()=>tenantOwnershipSetup(host)),result);
}
