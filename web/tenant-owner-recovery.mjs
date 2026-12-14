import {h,api,button,field,selectField,check,msg,newRequestKey,localInputToISO} from './ui.mjs';

const states={collecting:'جمع الإقرارات والموافقة',notice_pending:'بانتظار إثبات الإخطار',objection_window:'مهلة الاعتراض',objected:'متوقف باعتراض المالك',cancelled:'مسحوب',rejected:'غير معتمد',expired:'منتهي',invalidated:'تغيّرت شروط الطلب',applied:'نُقلت الملكية',applied_disputed:'اعتراض بعد النقل'};
const actions={create:'إنشاء الطلب',accept:'قبول المرشح',evidence:'إقرار مراجع الأدلة',approve:'موافقة مستقلة',notice:'إفادة بإخطار المالك',acknowledge:'إقرار المالك باستلام الإخطار',open_window:'بدء مهلة الاعتراض',object:'اعتراض المالك',cancel:'سحب الطلب',reject:'عدم الاعتماد',expire:'تسجيل انتهاء الطلب',invalidate:'تسجيل تغير الشروط',apply:'تطبيق نقل الملكية'};
const explanations={
 OWNER_RECOVERY_INPUT_INVALID:'راجع الحقول المطلوبة وخيارات الطلب.',
 OWNER_RECOVERY_REFERENCE_INVALID:'استخدم مرجعًا داخليًا من 3 إلى 160 حرفًا إنجليزيًا أو رقمًا مع . أو _ أو : أو / أو -. لا تُدخل رابطًا أو سرًا.',
 OWNER_RECOVERY_REQUEST_KEY_INVALID:'تعذر تهيئة رقم العملية. أعد فتح الصفحة.',
 OWNER_RECOVERY_REVISION_INVALID:'تحتاج العملية إلى نسخة حالية من الطلب.',
 OWNER_RECOVERY_ATTESTATION_REQUIRED:'راجع الإقرارات وحدد ما تستطيع تأكيده قبل الإرسال.',
 OWNER_RECOVERY_NOT_FOUND:'الطلب غير متاح لحسابك ضمن هذه المساحة.',
 OWNER_RECOVERY_REVIEWER_CONFLICT:'هذا الطلب يتعارض مع صلتك بالمساحة. يلزم مراجع مستقل لا يرتبط بأطرافه أو مواردها.',
 OWNER_RECOVERY_CONFLICT:'تغير الطلب. احتفظ بمراجعك ثم حدّث الحالة قبل إصدار قرار جديد.',
 OWNER_RECOVERY_RELOAD_REQUIRED:'تغيرت أطراف الطلب أثناء فتحه؛ حدّث الحالة.',
 OWNER_RECOVERY_IDEMPOTENCY_CONFLICT:'سبق تسجيل رقم العملية بمحتوى مختلف؛ حدّث الحالة ولا تكرر القرار قبل قراءته.',
 OWNER_RECOVERY_POLICY_DURATION_REQUIRED:'أدخل مدة الاعتراض المعتمدة لهذه الحالة صراحة، من 24 إلى 720 ساعة. لا توجد مدة افتراضية.',
 OWNER_RECOVERY_ACCOUNT_ROUTE_REQUIRED:'وثّق نتيجة مسار استعادة الحساب أو مرجع سبب عدم انطباقه.',
 OWNER_RECOVERY_OWNER_CHANGED:'تغير المالك أو إصدار الملكية؛ الطلب السابق لا يمنح سلطة جديدة.',
 OWNER_RECOVERY_TENANT_STATE_CHANGED:'تغيرت حالة المساحة. يلزم طلب ومراجعة مناسبين للحالة الحالية.',
 OWNER_RECOVERY_CLOSURE_CHANGED:'تغير الإغلاق أو الاحتفاظ؛ استعادة الملكية لا تتجاوز إغلاق المساحة.',
 OWNER_RECOVERY_MEMBERSHIP_CHANGED:'تغيرت عضوية أحد الأطراف. لا تُستعاد موافقته القديمة بإعادة العضوية.',
 OWNER_RECOVERY_IDENTITY_CHANGED:'تغير حساب أحد الأطراف أو بيانات دخوله؛ يلزم إعادة مسار المراجعة.',
 OWNER_RECOVERY_REVIEW_AUTHORITY_CHANGED:'تغيرت أهلية أحد المسؤولين الذين أصدروا الإقرارات السابقة.',
 OWNER_RECOVERY_NORMAL_TRANSFER_STARTED:'يوجد مسار نقل ملكية عادي؛ راجعه قبل استعادة الملكية.',
 OWNER_RECOVERY_OBJECTION_HOLD:'اعترض المالك على الاستعادة؛ يبقى الاعتراض قائمًا ولا يُتجاوز بطلب جديد.',
 OWNER_RECOVERY_SUCCESSOR_ACCEPTANCE_REQUIRED:'بانتظار قبول العضو المرشح لمسؤولية الملكية.',
 OWNER_RECOVERY_EVIDENCE_REQUIRED:'بانتظار إقرار مسؤول بمراجع الهوية والأهلية والسياسة.',
 OWNER_RECOVERY_APPROVAL_REQUIRED:'بانتظار موافقة مستقلة على حزمة الأدلة والسياسة المحددة.',
 OWNER_RECOVERY_EVIDENCE_CHANGED:'تغيرت حزمة الأدلة؛ افتح النسخة الحالية قبل اعتمادها.',
 OWNER_RECOVERY_NOTICE_BASIS_REQUIRED:'يلزم إقرار المالك باستلام الإخطار أو إفادة مستقلة بإخطاره ثم مراجعتها.',
 OWNER_RECOVERY_WINDOW_CONFIRMATION_REQUIRED:'يلزم اعتماد أساس الإخطار وبدء مهلة الاعتراض صراحة.',
 OWNER_RECOVERY_WINDOW_OPEN:'مهلة الاعتراض لا تزال جارية. حدّث الحالة بعد الموعد المعروض.',
 OWNER_RECOVERY_INDEPENDENT_EXECUTION_REQUIRED:'انقضت المهلة؛ يلزم مسؤول ثالث مستقل يعاين التطبيق وينفذه.',
 OWNER_RECOVERY_INDEPENDENT_EXECUTOR_REQUIRED:'سبق لك المشاركة في مراجعة هذا الطلب؛ يلزم منفذ مستقل لم يشارك في إقراراته.',
 OWNER_RECOVERY_INDEPENDENT_APPROVAL_REQUIRED:'لا يجوز لمن أقر الأدلة أن يعتمدها أو يفتح مهلة الاعتراض عليها بنفسه.',
 OWNER_RECOVERY_INDEPENDENT_NOTICE_REQUIRED:'يجب أن يراجع إثبات الإخطار شخص مستقل عن صاحبه.',
 OWNER_RECOVERY_NOTICE_NOT_RECORDED:'لم تكتمل إيصالات الإخطار الداخلي المطلوبة.',
 OWNER_RECOVERY_NOTICE_TIME_INVALID:'أدخل وقت إخطار صحيحًا لا يقع في المستقبل.',
 OWNER_RECOVERY_NOTICE_PREDATES_APPROVAL:'إخطار الشروط المعتمدة يجب أن يكون بعد موافقتها.',
 OWNER_RECOVERY_WINDOW_OUTLASTS_CASE:'ستنتهي صلاحية الطلب قبل نهاية المهلة؛ راجع مدة السياسة وصلاحية الطلب.',
 OWNER_RECOVERY_STATE_CONFLICT:'حالة الطلب لا تسمح بهذا الإجراء. حدّث الحالة.',
 OWNER_RECOVERY_EXPIRED:'انتهت صلاحية الطلب؛ لا يتيح اعتمادًا أو نقلًا جديدًا.',
 OWNER_RECOVERY_NOT_EXPIRED:'لم تنتهِ صلاحية الطلب بعد.',
 OWNER_RECOVERY_AUTHORITY_STILL_CURRENT:'لم يثبت تغير شروط الطلب؛ لا يمكن تسجيل إبطاله لهذا السبب.',
 OWNER_RECOVERY_PREVIEW_CHANGED:'تغيرت معاينة النقل؛ افتح معاينة جديدة قبل التأكيد.',
 OWNER_RECOVERY_CURRENT_OWNER_REQUIRED:'هذه الحماية متاحة للمالك الحالي أو المالك المتأثر بالنقل بحسب حالة الطلب.',
 OWNER_RECOVERY_CLAIMANT_REQUIRED:'سحب الطلب متاح لمقدمه أو للعضو المرشح.',
 OWNER_RECOVERY_CASE_ALREADY_OPEN:'يوجد طلب استعادة قائم. تابعه قبل إنشاء طلب آخر.',
 OWNER_RECOVERY_USE_NORMAL_TRANSFER:'المالك الحالي يستخدم مسار نقل الملكية العادي داخل المساحة.',
 OWNER_RECOVERY_CURRENT_OWNER_ACCOUNT_UNAVAILABLE:'حساب المالك أو عضويته غير متاح؛ يحتاج إلى معالجة مستقلة قبل بدء هذا المسار.',
};
const explain=error=>explanations[error?.message||error]||msg(error);
const date=value=>value?new Date(value).toLocaleString('ar-YE'):'لم يُسجل';
const yes=value=>value?'نعم':'لا';
const code=value=>h('code',{dir:'ltr',style:'overflow-wrap:anywhere'},value||'—');
const section=(title,...parts)=>h('section',{class:'card form-card recovery-section'},h('h2',{},title),...parts);
const paragraph=text=>h('p',{class:'muted'},text);
const choice=(name,options)=>selectField(name,[['','اختر…'],...options],'');
function acknowledgement(label){const value=check(label,false);value.input.required=true;return value;}
function reference(name){return field(name,'text','',{required:true,maxlength:160,dir:'ltr',autocomplete:'off',spellcheck:false,pattern:'[A-Za-z0-9][A-Za-z0-9_.:/-]{2,159}',placeholder:'CASE-2026-001'});}
function facts(items){return h('dl',{class:'recovery-facts'},items.flatMap(([label,value])=>[h('dt',{},label),h('dd',{},value)]));}

function mount(host,{tenantId=null,platform=false,allowCreate=true,isActive=()=>true}={}){
 const endpoint=platform?'/api/admin/tenant-owner-recovery':'/api/account/tenants/'+encodeURIComponent(tenantId)+'/owner-recovery';
 const shell=h('div',{class:'owner-recovery'}),status=h('p',{role:'status','aria-live':'polite'}),list=h('section',{}),detail=h('section',{}),creation=h('section',{});
 let alive=true,generation=0,detailGeneration=0,offset=0,busy=false,policy=null;
 const active=()=>alive&&isActive()&&shell.isConnected;
 const requested=new URLSearchParams(location.search).get('case');
 const filter=selectField('حالة الطلب',[['','كل الحالات'],...Object.entries(states)],'');
 host.replaceChildren(shell);
 shell.append(platform?h('div',{class:'admin-heading'},h('h1',{},'استعادة ملكية المساحات')):h('h1',{},'طلب استعادة ملكية المساحة'),
   paragraph('استعادة كلمة المرور تعيد الدخول إلى الحساب. استعادة الملكية رحلة منفصلة لعضو قائم، تتطلب أدلة وإقرارات ومراجعة مستقلة وإخطارًا وفرصة للاعتراض.'),
   platform?null:h('a',{href:'/account/tenants/'+encodeURIComponent(tenantId),class:'text-btn'},'العودة إلى المساحة'),status,
   h('div',{class:'actions'},filter.node,button('تحديث قائمة الاستعادة',()=>loadList(false),'btn secondary')),list,creation,detail);
 filter.input.addEventListener('change',()=>{offset=0;loadList(false);});

 function actionForm(title,{fields=[],notes=[],payload,send,revision=null,ownerRevision=null,onDone=null,label=title}={}){
   const output=h('p',{role:'status','aria-live':'polite'}),submit=h('button',{type:'submit',class:'btn'},label);
   const form=h('form',{class:'recovery-action'},h('h3',{},title),notes.map(paragraph),fields.map(item=>item.node),output,submit);
   let key=newRequestKey();
   form.addEventListener('input',()=>{if(!busy)key=newRequestKey();});
   form.addEventListener('change',()=>{if(!busy)key=newRequestKey();});
   form.addEventListener('submit',async event=>{
     event.preventDefault();if(busy||!active()||!form.reportValidity())return;
     let body;
     try{body={request_key:key,...(revision===null?{}:{expected_revision:revision}),...(ownerRevision===null?{}:{owner_revision:ownerRevision}),...payload()};}
     catch(error){output.textContent=explain(error);return;}
     busy=true;output.textContent='جارٍ تسجيل العملية…';
     const controls=[...shell.querySelectorAll('input,select,textarea,button')].filter(item=>!item.disabled);
     controls.forEach(item=>{item.disabled=true;});
     try{
       const response=await api(send,body);if(!active())return;
       status.textContent='سُجلت العملية'+(response.receipt?' · '+(actions[response.receipt.action]||response.receipt.action)+' · المراجعة '+response.receipt.result_revision:'')+'.';
       if(onDone)await onDone(response);else if(response.case)showCase(response);
       await loadList(false);
     }catch(error){if(active()&&form.isConnected)output.textContent=explain(error)+' يمكن إعادة المحاولة بالبيانات نفسها؛ راجع الحالة إذا لم تتأكد من نتيجة الطلب.';}
     finally{busy=false;controls.forEach(item=>{if(item.isConnected)item.disabled=false;});}
   });
   return form;
 }

 function creationForm(viewer){
   if(!allowCreate){creation.replaceChildren(paragraph('للمالك الحالي: استخدم نقل الملكية العادي من صفحة المساحة، أو تابع الإخطار والاعتراض على الطلبات الموجودة هنا.'));return;}
   const policyVersion=policy.version;
   const successor=field('معرّف العضو المرشح','text',viewer,{required:true,maxlength:64,dir:'ltr',autocomplete:'off'});
   const reason=choice('سبب طلب الاستعادة',[['owner_unavailable','تعذر الوصول إلى المالك'],['account_access_unresolved','لم يُحل تعذر الدخول إلى الحساب'],['authority_continuity','الحاجة إلى استمرار إدارة المساحة']]);reason.input.required=true;
   const claim=reference('مرجع طلب الأهلية'),consent=acknowledgement('فهمت الفرق بين استعادة الحساب والملكية، وأن هذه مطالبة للمراجعة ولا تنقل الملكية فورًا.');
   creation.replaceChildren(section('إنشاء طلب مراجعة',paragraph(policy.notice),actionForm('إرسال طلب الاستعادة',{
     fields:[successor,reason,claim,consent],notes:['المرشح عضو قائم ونشط؛ يبدأ الحقل بمعرّف حسابك. لا يُنشئ الطلب عضوية جديدة. يستخدم المالك الحالي نقل الملكية العادي.','المراجع معرّفات داخلية فقط؛ لا تُدخل كلمات مرور أو روابط ملفات أو نصوص وثائق شخصية.'],send:endpoint,
     payload:()=>({successor_id:successor.input.value.trim(),reason_code:reason.input.value,claim_reference:claim.input.value.trim(),notice_acknowledged:consent.input.checked,policy_version:policyVersion}),
     onDone:response=>showCase(response),
   })));
 }

 async function loadList(initial=false){
   const epoch=++generation;
   try{
     const query=new URLSearchParams({offset:String(offset),limit:'20'});if(filter.input.value)query.set('status',filter.input.value);
     const response=await api(endpoint+'?'+query);if(!active()||epoch!==generation)return;
     policy=response.policy;
     list.replaceChildren(h('h2',{},'طلبات الاستعادة'),paragraph('القائمة موجزة. افتح الطلب لقراءة حالته الحالية وشروط القرار.'));
     for(const row of response.cases){
       list.append(h('article',{class:'card mini'},h('h3',{},states[row.state]||row.state),
         platform?paragraph(row.tenant_name||row.tenant_id):null,code(row.id),
         paragraph('الإنشاء: '+date(row.created_at)+' · آخر صلاحية: '+date(row.expires_at)),
         button('فتح الطلب ومتابعته',()=>loadDetail(row.id),'btn secondary')));
     }
     if(!response.cases.length)list.append(paragraph('لا توجد طلبات متاحة ضمن هذه الحالة والصلاحيات.'));
     const pages=h('div',{class:'actions'});
     if(offset>0)pages.append(button('الصفحة السابقة',()=>{offset=Math.max(0,offset-20);return loadList(false);},'btn secondary'));
     if(response.has_more)pages.append(button('الصفحة التالية',()=>{offset+=20;return loadList(false);},'btn secondary'));
     list.append(pages);
     if(initial&&!platform)creationForm(response.viewer_id);
     if(initial&&requested)await loadDetail(requested);
   }catch(error){if(active()&&epoch===generation){status.textContent=explain(error);list.replaceChildren(button('إعادة تحميل القائمة',()=>loadList(initial),'btn secondary'));}}
 }

 async function loadDetail(id){
   if(busy)return;
   const epoch=++detailGeneration;
   detail.replaceChildren(paragraph('جارٍ تحميل الحالة الحالية…'));
   try{const response=await api(endpoint+'/'+encodeURIComponent(id));if(active()&&epoch===detailGeneration)showCase(response);}
   catch(error){if(active()&&epoch===detailGeneration)detail.replaceChildren(h('p',{role:'alert'},explain(error)),button('إعادة فتح الطلب',()=>loadDetail(id),'btn secondary'));}
 }

 function showCase(response){
   if(!active())return;
   ++detailGeneration;policy=response.policy;
   const policyVersion=response.policy.version,row=response.case,permissions=row.permissions||{},url=endpoint+'/'+encodeURIComponent(row.id);
   detail.replaceChildren(section('حالة الطلب',h('h3',{},states[row.state]||row.state),code(row.id),
     facts([['مراجعة الطلب',row.revision],['المالك المسجل',code(row.owner_id)],['العضو المرشح',code(row.successor_id)],['مقدم الطلب',code(row.requester_id)],['مرجع المطالبة',code(row.claim_reference)],['قبول المرشح',date(row.accepted_at)],['مدة الاعتراض المعتمدة',row.objection_hours?row.objection_hours+' ساعة':'لم تُحدد'],['بداية المهلة',date(row.objection_started_at)],['نهاية المهلة',date(row.objection_until)],['آخر صلاحية للطلب',date(row.expires_at)]]),
     paragraph('الهوية والأهلية مستندتان إلى إقرارات ومراجع يراجعها المسؤولون؛ النظام لا يجلب الوثائق ولا يثبت صحتها استقلالًا.'),
     row.remaining?.length?h('ul',{class:'notice'},row.remaining.map(value=>h('li',{},explain(value)))):null,
     button('تحديث حالة هذا الطلب',()=>loadDetail(row.id),'btn secondary')));
   if(row.state==='applied_disputed')detail.append(h('p',{class:'notice'},'سُجل اعتراض بعد النقل. لا يعكس هذا الاعتراض الملكية تلقائيًا؛ يحتاج إلى مراجعة مستقلة مع حفظ التاريخ.'));
   const notice=row.owner_notice||{};
   detail.append(section('الإخطار وحق الاعتراض',facts([
     ['تسجيل إخطار الطلب في الحساب',yes(notice.request_recorded)],['تسجيل إخطار الشروط المعتمدة',yes(notice.approved_terms_recorded)],
     ['إقرار المالك باستلام الشروط',yes(notice.owner_acknowledged)],['إفادة مسؤول بإخطاره',yes(notice.operator_attestation_recorded)],
     ['اعتماد أساس بدء المهلة',yes(notice.window_basis_approved)],['تسجيل إخطار بدء المهلة',yes(notice.window_recorded)],
   ]),paragraph('تسجيل إشعار في الحساب لا يثبت قراءته أو وصول رسالة خارجية. إقرار استلام الإخطار لا يعني الموافقة على نقل الملكية.')));

   if(permissions.object){
     const reason=choice('سبب الاعتراض',[['ownership_disputed','أعترض على ادعاء الملكية'],['request_not_authorized','الطلب غير مأذون به'],['account_access_restored','استعدت الوصول إلى حسابي'],['other','سبب آخر يستدعي المراجعة']]);reason.input.required=true;
     const consent=acknowledgement('أعترض صراحة على استعادة الملكية بهذا الطلب.');
     detail.append(section('حماية المالك',actionForm('تسجيل اعتراض المالك',{fields:[reason,consent],ownerRevision:row.owner_revision,send:url+'/object',
       notes:[row.applied_at?'يحفظ الاعتراض اللاحق للنقل للمراجعة؛ لا يجري عكس الملكية تلقائيًا.':'الاعتراض يوقف الطلب ويبقى مانعًا لطلب جديد على إصدار الملكية نفسه.'],
       payload:()=>({reason_code:reason.input.value,object_to_recovery:consent.input.checked})})));
   }
   if(permissions.acknowledge){
     const receipt=acknowledgement('استلمت إخطار الشروط المعتمدة. هذا إقرار بالاستلام فقط، ولا أوافق به على نقل الملكية.');
     detail.append(actionForm('إقرار استلام الإخطار',{fields:[receipt],ownerRevision:row.owner_revision,send:url+'/acknowledge',payload:()=>({approval_id:row.approval_id,notice_received_not_transfer_consent:receipt.input.checked})}));
   }
   if(permissions.accept){
     const consent=acknowledgement('أقبل ترشيحي ومسؤولية ملكية المساحة بعد اكتمال المراجعة والإخطار والمهلة والتنفيذ المستقل.');
     detail.append(actionForm('قبول مسؤولية المرشح',{fields:[consent],revision:row.revision,send:url+'/accept',payload:()=>({accept_ownership_responsibility:consent.input.checked,policy_version:policyVersion})}));
   }
   if(permissions.cancel){
     const reason=choice('سبب سحب الطلب',[['withdrawn','سحب المطالبة'],['successor_declined','المرشح لا يرغب في الاستمرار'],['account_access_restored','استعيد الوصول إلى الحساب']]);reason.input.required=true;
     detail.append(actionForm('سحب طلب الاستعادة',{fields:[reason],revision:row.revision,send:url+'/cancel',payload:()=>({reason_code:reason.input.value})}));
   }
   if(platform)staffActions(row,url);
   for(const [operation,label] of [['expire','تسجيل انتهاء صلاحية الطلب'],['invalidate','تسجيل تغير شروط الطلب']])if(permissions[operation]){
     const confirm=acknowledgement('راجعت الحالة الحالية وأطلب حفظ هذه النتيجة مع بقاء السجل.');
     detail.append(actionForm(label,{fields:[confirm],revision:row.revision,send:url+'/'+operation,payload:()=>({})}));
   }
   detail.append(section('سجل القرارات',paragraph('آخر '+(row.history_limit||100)+' إيصال محفوظ؛ تبقى النتيجة التاريخية منفصلة عن حالة الطلب الحالية.'),
     (row.history||[]).map(item=>h('article',{class:'card mini'},h('strong',{},actions[item.action]||item.action),paragraph(date(item.created_at)+' · المراجعة '+item.result_revision+' · '+(states[item.result_state]||item.result_state)),code(item.id)))));
 }

 function staffActions(row,url){
   const permissions=row.permissions||{},protectedEvidence=row.protected_evidence||{};
   const independent=()=>acknowledgement('أقر بعدم وجود تعارض مصالح أو ارتباط بأطراف هذا الطلب.');
   const unverified=()=>acknowledgement('أفهم أن المراجع إقرارات بشرية وأن النظام لم يتحقق من الوثائق استقلالًا.');
   for(const [key,label] of [['evidence','حزمة الأدلة المقيدة بالمراجعين'],['notice','إفادة إخطار المالك']]){
     const record=protectedEvidence[key];if(!record)continue;
     const value=record.value||{},names={identity_reference:'مرجع التحقق البشري من الهوية',authority_reference:'مرجع أهلية الملكية',account_recovery_reference:'مرجع مسار استعادة الحساب',policy_reference:'مرجع السياسة المعتمدة',notice_reference:'مرجع إخطار الشروط',objection_hours:'عدد ساعات الاعتراض',notified_at:'وقت الإخطار المقر به'};
     detail.append(section(label,paragraph('مرجع محفوظ للمراجعة؛ لا تفتح الواجهة مصادر خارجية ولا تعرض أسرار الحساب.'),facts([['صاحب الإفادة',code(record.actor_id)],['وقت الحفظ',date(record.created_at)],...Object.entries(names).filter(([field])=>value[field]!==undefined).map(([field,label])=>[label,field==='notified_at'?date(value[field]):String(value[field])])]),code(record.digest)));
   }
   if(permissions.evidence){
     const identity=reference('مرجع الهوية'),authority=reference('مرجع أهلية الملكية'),accountRef=reference('مرجع نتيجة استعادة الحساب أو سبب عدم انطباقها'),policyRef=reference('مرجع سياسة الحالة');
     const accountStatus=choice('نتيجة مسار استعادة الحساب',[['attempted_unresolved','جُرب المسار ولم يحل تعذر الوصول'],['not_applicable_with_attested_basis','لا ينطبق وفق أساس موثق']]);accountStatus.input.required=true;
     const hours=field('مهلة الاعتراض المعتمدة بالساعات','number','',{required:true,min:24,max:720,step:1,placeholder:'حددها وفق مرجع السياسة'});
     const conflict=independent(),attested=acknowledgement('أقر بمراجع الهوية والأهلية بصفتي مسؤولًا عن هذه الإفادة.'),notVerified=unverified(),policyAuthority=acknowledgement('لدي مرجع وسلطة لإقرار سياسة هذه الحالة ومدتها المقترحة.');
     detail.append(actionForm('حفظ إقرار الأدلة والسياسة',{fields:[identity,authority,accountStatus,accountRef,policyRef,hours,conflict,attested,notVerified,policyAuthority],revision:row.revision,send:url+'/evidence',notes:['لا توجد مهلة افتراضية. المجال من 24 إلى 720 ساعة حد تقني، ويحتاج اختيار المدة إلى مرجع سياسة يراجعه مسؤول مستقل.'],payload:()=>({identity_reference:identity.input.value.trim(),authority_reference:authority.input.value.trim(),account_recovery_status:accountStatus.input.value,account_recovery_reference:accountRef.input.value.trim(),policy_reference:policyRef.input.value.trim(),objection_hours:Number(hours.input.value),no_conflict_attested:conflict.input.checked,operator_attested:attested.input.checked,references_not_verified_acknowledged:notVerified.input.checked,policy_authority_attested:policyAuthority.input.checked})}));
   }
   if(permissions.approve){
     const conflict=independent(),reviewed=acknowledgement('راجعت حزمة الأدلة المحددة وبصمتها ومراجعها.'),approved=acknowledgement('أعتمد سياسة هذه الحالة ومدتها المقترحة وفق المرجع المسجل.'),notVerified=unverified();
     detail.append(actionForm('اعتماد المراجعة المستقلة',{fields:[conflict,reviewed,approved,notVerified],revision:row.revision,send:url+'/approve',notes:['الاعتماد يجهز إخطار الشروط، ولا يبدأ المهلة أو ينقل الملكية تلقائيًا.'],payload:()=>({evidence_id:row.evidence_id,evidence_digest:row.evidence_digest,no_conflict_attested:conflict.input.checked,evidence_reviewed:reviewed.input.checked,policy_approved:approved.input.checked,references_not_verified_acknowledged:notVerified.input.checked})}));
   }
   if(permissions.notice){
     const ref=reference('مرجع إخطار المالك بالشروط المعتمدة'),time=field('وقت إخطار المالك بتوقيت هذا الجهاز','datetime-local','',{required:true}),conflict=independent(),terms=acknowledgement('أفيد بأن المالك أُخطر بالشروط المعتمدة ومدة الاعتراض.'),delivery=acknowledgement('هذه إفادتي بالإخطار؛ النظام لا يثبت التسليم الخارجي استقلالًا.');
     detail.append(actionForm('تسجيل إفادة إخطار المالك',{fields:[ref,time,conflict,terms,delivery],revision:row.revision,send:url+'/notice',payload:()=>({approval_id:row.approval_id,notice_reference:ref.input.value.trim(),notified_at:localInputToISO(time.input.value),no_conflict_attested:conflict.input.checked,approved_terms_provided_attested:terms.input.checked,delivery_not_verified_acknowledged:delivery.input.checked})}));
   }
   if(permissions.open_window){
     const options=[];if(row.owner_notice?.owner_acknowledged)options.push(['owner_acknowledged','إقرار المالك باستلام الشروط']);if(protectedEvidence.notice)options.push(['operator_attested','إفادة مسؤول بإخطار المالك']);
     const source=choice('أساس بدء مهلة الاعتراض',options);source.input.required=true;
     const conflict=independent(),basis=acknowledgement('راجعت أساس الإخطار المحدد وأقبله لهذه الحالة.'),duration=acknowledgement('أؤكد مدة السياسة المعتمدة؛ تبدأ المهلة كاملة من تسجيل هذه الخطوة.');
     detail.append(actionForm('بدء مهلة الاعتراض',{fields:[source,conflict,basis,duration],revision:row.revision,send:url+'/open-window',notes:['تبقى الملكية الحالية خلال المهلة. لا يجعل مرور الوقت التنفيذ تلقائيًا.'],payload:()=>({approval_id:row.approval_id,notice_source:source.input.value,...(source.input.value==='operator_attested'?{notice_id:protectedEvidence.notice.id,notice_digest:protectedEvidence.notice.digest}:{}),no_conflict_attested:conflict.input.checked,notice_basis_approved:basis.input.checked,duration_policy_confirmed:duration.input.checked})}));
   }
   if(permissions.reject){
     const reason=choice('سبب عدم الاعتماد',[['evidence_insufficient','الأدلة غير كافية'],['policy_not_approved','السياسة غير معتمدة'],['notice_not_substantiated','أساس الإخطار غير كافٍ'],['conflict_of_interest','تعارض مصالح يحتاج معالجة'],['other','سبب آخر يستدعي إعادة المعالجة']]);reason.input.required=true;const conflict=independent();
     detail.append(actionForm('عدم اعتماد الاستعادة',{fields:[reason,conflict],revision:row.revision,send:url+'/reject',payload:()=>({reason_code:reason.input.value,no_conflict_attested:conflict.input.checked})}));
   }
   if(permissions.apply_preview){
     const target=section('المعاينة قبل نقل الملكية',paragraph('التنفيذ لمسؤول مستقل لم يشارك في إقرارات هذا الطلب. يراجع الخادم المدة والأطراف والاعتراضات من جديد عند التأكيد.'));
     const previewHost=h('div',{});target.append(button('معاينة أثر نقل الملكية',async()=>{
       if(busy||!active())return;
       const epoch=detailGeneration;previewHost.replaceChildren(paragraph('جارٍ إعداد المعاينة…'));
       try{
         const preview=await api(url+'/apply-preview');if(!active()||epoch!==detailGeneration||!target.isConnected)return;
         previewHost.replaceChildren(facts([['المالك الحالي',code(preview.current_owner_id)],['المالك المقترح',code(preview.proposed_owner_id)],['نسخة الملكية الحالية',preview.expected_owner_revision],['نسخة الملكية التالية',preview.next_owner_revision],['نهاية مهلة الاعتراض',date(preview.objection_until)]]),paragraph('تبقى عضوية المالك السابق والعضويات القائمة والتاريخ والالتزامات المالية. لا تُضاف عضوية محادثة خاصة من هذه الخطوة.'));
         if(!preview.can_apply){previewHost.append(h('ul',{class:'notice'},preview.blocking_codes.map(value=>h('li',{},explain(value)))));return;}
         const conflict=independent(),change=acknowledgement('راجعت المالك الحالي والمقترح وأؤكد تطبيق نقل الملكية المحدد.'),preserve=acknowledgement('أؤكد حفظ العضويات والتاريخ والسجلات المالية كما تعرض المعاينة.');
         previewHost.append(actionForm('تطبيق نقل الملكية بعد المراجعة',{fields:[conflict,change,preserve],revision:preview.revision,send:url+'/apply',payload:()=>({preview_token:preview.preview_token,no_conflict_attested:conflict.input.checked,confirm_ownership_change:change.input.checked,preserve_memberships_and_history:preserve.input.checked})}));
       }catch(error){if(active()&&epoch===detailGeneration)previewHost.replaceChildren(h('p',{role:'alert'},explain(error)));}
     },'btn secondary'),previewHost);detail.append(target);
   }
 }
 const ready=loadList(true);
 const dispose=()=>{alive=false;++generation;++detailGeneration;detail.replaceChildren();creation.replaceChildren();};
 return {ready,dispose};
}

export async function tenantOwnerRecoveryPage(main,tenantId){
 const data=await api('/api/account/tenants/'+encodeURIComponent(tenantId));
 const view=mount(main,{tenantId,allowCreate:data.tenant.role!=='owner'});await view.ready;return view.dispose;
}
export function ownerRecoveryAdminPage(main,{isActive=()=>true}={}){
 const view=mount(main,{platform:true,isActive});return view.dispose;
}
