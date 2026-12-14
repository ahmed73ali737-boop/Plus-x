import {h,api,field,selectField,check,button,toast,newRequestKey} from './ui.mjs';

const operations=[['sites','إنشاء صفحات وفعاليات'],['users','إضافة أعضاء'],['devices','إضافة أجهزة'],['chat_messages','إرسال رسائل جديدة'],['storage_bytes','رفع ملفات جديدة'],['export_jobs','إنشاء أو إعادة تشغيل تصدير'],['publish','نشر نسخة محتوى جديدة'],['reports','إنشاء قواعد التقارير والتنبيهات وتقييمها'],['metadata_records','إنشاء سجلات أعمال مرنة جديدة'],['metadata_actions','بدء إجراءات السجلات المرنة واعتماد أثرها']];
const stateLabels={unmetered:'دون تقييد بهذه السياسة',grace:'مهلة السماح سارية',new_operations_blocked:'انتهت المهلة للعمليات المحددة',subscription_rules:'تسري شروط الاشتراك'};
const operationLabel=key=>operations.find(item=>item[0]===key)?.[1]||key;
function terms(value){return h('section',{class:'card mini'},h('h3',{},value.mode==='unmetered'?'إتاحة دون اشتراك':'مهلة ثم منع عمليات جديدة'),h('p',{style:'white-space:pre-line'},value.notice_ar),h('p',{},'المهلة: '+value.grace_days+' يومًا من تسجيل الإشعار الداخلي.'),h('ul',{},value.operations.map(item=>h('li',{},operationLabel(item)))),h('p',{class:'muted'},'تبقى البيانات السابقة والقراءة وعمليات الإلغاء والسحب متاحة وفق صلاحياتها.'))}

function transitionEditor(host,versions,endpoint,{chooseTenant=false,onDone=()=>{},isActive=()=>true}={}){
  if(!versions.length){host.append(h('p',{},'لا توجد سياسة منشورة يمكن الانتقال إليها.'));return;}
  const panel=h('section',{class:'card form-card'},h('h3',{},'معاينة الانتقال إلى سياسة منشورة'));
  const tenant=chooseTenant?field('معرّف مساحة العمل','text','',{maxlength:64,required:true}):null;
  const version=selectField('إصدار السياسة',versions.map(row=>[String(row.version),'الإصدار '+row.version+' · '+(row.definition.mode==='unmetered'?'إتاحة':'مهلة '+row.definition.grace_days+' يومًا')]),String(versions[0].version));
  const reason=field('سبب الانتقال','textarea','',{maxlength:1000,required:true});
  const notice=check('أوافق على تسجيل الإشعار داخل المساحة وبدء مهلة السياسة عند اعتماد الانتقال.',false);
  const result=h('div',{'aria-live':'polite'});let preview=null,requestKey=newRequestKey(),generation=0,previewGeneration=0;
  const url=()=>chooseTenant?endpoint+encodeURIComponent(tenant.input.value.trim()):endpoint;
  const confirm=button('اعتماد الانتقال وتسجيل الإشعار',async()=>{
    if(!preview||previewGeneration!==generation)throw new Error('اعرض معاينة حديثة أولًا.');
    if(!notice.input.checked||!reason.input.value.trim())throw new Error('أدخل السبب وأكّد تسجيل الإشعار قبل الاعتماد.');
    const body={version:Number(version.input.value),revision:preview.transition_revision,preview_hash:preview.preview_hash,request_key:requestKey,reason:reason.input.value.trim(),notify_in_app:true};
    const response=await api(url()+'/apply',body);if(!isActive())return;
    preview=null;confirm.disabled=true;requestKey=newRequestKey();
    result.replaceChildren(h('p',{class:'success'},'سُجل الانتقال. نهاية المهلة: '+new Date(response.grace_until).toLocaleString('ar-YE')),terms(response.definition));
    await onDone(response);
  });confirm.disabled=true;
  for(const input of [tenant?.input,version.input,reason.input].filter(Boolean))input.addEventListener('input',()=>{generation++;preview=null;requestKey=newRequestKey();confirm.disabled=true;result.replaceChildren();});
  panel.append(tenant?.node,version.node,reason.node,notice.node,button('معاينة أثر الانتقال',async()=>{
    if(tenant&&!tenant.input.reportValidity())return;
    const request=++generation,captured=url(),chosen=Number(version.input.value);preview=null;confirm.disabled=true;
    const data=await api(captured+'/preview',{version:chosen});if(!isActive()||request!==generation)return;
    preview=data;previewGeneration=generation;
    result.replaceChildren(terms(data.definition),h('p',{},'الموارد الحالية المرتبطة: '+data.existing_resource_counts.sites+' صفحات وفعاليات، '+data.existing_resource_counts.users+' عضويات، '+data.existing_resource_counts.devices+' أجهزة نشطة، '+(data.existing_resource_counts.metadata_records??0)+' سجلات أعمال مرنة، '+(data.existing_resource_counts.metadata_definitions??0)+' تعريفات أعمال.'),h('p',{class:'notice'},'هذه الموارد ستبقى محفوظة. يبدأ منع العمليات الجديدة المحددة بعد انتهاء المهلة؛ لا ينشئ الانتقال رسومًا أو تسوية مالية. يبدأ الإشعار داخل المساحة عند الاعتماد، ولا يتضمن إرسالًا خارجيًا.'));
    confirm.disabled=false;
  }),result,confirm);host.append(panel);
}

export async function renderAccessPolicies({host,user,isActive=()=>true}){
  const base='/api/admin/unsubscribed-policy';let generation=0;
  async function load(){
    const epoch=++generation,data=await api(base);if(!isActive()||epoch!==generation)return;
    host.replaceChildren(h('div',{class:'admin-heading'},h('h1',{},'سياسة غير المشتركين')),h('p',{class:'lead'},'تُراجع السياسة قبل نشرها. نشرها يتيح استخدامها في انتقال صريح لكل مساحة بعد معاينة الأثر.'));
    const draft=data.draft,value=draft?.definition||{mode:'unmetered',grace_days:30,operations:operations.map(x=>x[0]),notice_ar:''};
    const mode=selectField('المعاملة',[['unmetered','إتاحة دون اشتراك'],['grace_then_block_new','مهلة ثم منع عمليات جديدة']],value.mode),days=field('أيام السماح','number',value.grace_days,{min:1,max:365,required:true}),notice=field('نص إشعار السياسة','textarea',value.notice_ar,{maxlength:2000,required:true});
    const selected=operations.map(([key,label])=>({key,field:check(label,value.operations.includes(key))}));
    const form=h('section',{class:'card form-card'},h('h2',{},'مسودة السياسة'),h('p',{},'المراجعة: '+(draft?.revision||0)+' · '+({draft:'مسودة',submitted:'بانتظار مراجعة مستقلة',approved:'معتمدة',rejected:'أُعيدت للتعديل'})[draft?.state||'draft']),mode.node,days.node,notice.node,h('fieldset',{},h('legend',{},'العمليات المشمولة'),selected.map(item=>item.field.node)));
    if(draft?.review_reason)form.append(h('p',{},'سبب المراجعة: '+draft.review_reason));
    if(draft?.state!=='submitted'){
      form.append(button('حفظ مسودة السياسة',async()=>{await api(base,{revision:draft?.revision||0,definition:{mode:mode.input.value,grace_days:Number(days.input.value),operations:selected.filter(x=>x.field.input.checked).map(x=>x.key),notice_ar:notice.input.value.trim()}},'PUT');await load();}));
      if(draft&&['draft','rejected'].includes(draft.state))form.append(button('إرسال النسخة المحفوظة للمراجعة',async()=>{await api(base+'/submit',{revision:draft.revision});await load();},'btn secondary'));
    }else{
      for(const input of form.querySelectorAll('input,select,textarea'))input.disabled=true;
      if([draft.author_id,draft.submitted_by].includes(user?.id))form.append(h('p',{class:'notice'},'يحتاج اعتماد هذه المسودة إلى مسؤول منصة مستقل عن مؤلفها ومرسلها.'));
      else{const reviewReason=field('سبب قرار المراجعة','textarea','',{maxlength:1000,required:true}),reviewKey=newRequestKey();form.append(reviewReason.node,...[['approve','اعتماد السياسة ونشر إصدار'],['reject','إعادة السياسة للتعديل']].map(([action,label])=>button(label,async()=>{await api(base+'/review',{revision:draft.revision,action,reason:reviewReason.input.value.trim(),request_key:reviewKey});await load();},action==='approve'?'btn':'btn secondary')));}
    }
    host.append(form);
    const published=h('section',{},h('h2',{},'الإصدارات المنشورة'));
    for(const row of data.versions)published.append(h('article',{class:'card mini'},h('h3',{},'الإصدار '+row.version),h('p',{},new Date(row.published_at).toLocaleString('ar-YE')),terms(row.definition)));
    host.append(published);
    transitionEditor(host,data.versions,base+'/tenants/',{chooseTenant:true,isActive});
  }
  await load();
}

export async function tenantAccessPolicyPanel(host,tid){
  const section=h('section',{class:'card form-card','data-access-transition':tid});host.append(section);
  const endpoint='/api/account/tenants/'+encodeURIComponent(tid)+'/access-transition';let epoch=0;
  async function load(){const request=++epoch,data=await api(endpoint);if(request!==epoch||!section.isConnected)return;
    section.replaceChildren(h('h2',{},'سياسة الإتاحة ومهلة السماح'),h('p',{},stateLabels[data.state]||data.state));
    if(data.transition)section.append(terms(data.transition.definition),h('p',{},'سُجل الإشعار: '+new Date(data.transition.noticed_at).toLocaleString('ar-YE')),h('p',{},'نهاية المهلة: '+new Date(data.transition.grace_until).toLocaleString('ar-YE')));
    else section.append(h('p',{},'لم يُعتمد انتقال لهذه المساحة. تظل قواعد الإتاحة القائمة سارية.'));
    if(data.can_choose)transitionEditor(section,data.versions,endpoint,{onDone:load,isActive:()=>section.isConnected});
    if(data.history.length)section.append(h('details',{},h('summary',{},'سجل الانتقالات السابقة'),data.history.map(row=>h('p',{},'السياسة '+row.response.version+' · '+new Date(row.created_at).toLocaleString('ar-YE')+' · '+row.response.reason))));
  }
  try{await load();}catch{if(section.isConnected)section.replaceChildren(h('p',{role:'alert'},'تعذر تحميل سياسة الإتاحة.'),button('إعادة المحاولة',load));}
}
