import {api,button,h,msg,newRequestKey,selectField} from './ui.mjs';
import {policyTerms} from './subscription-access.mjs';
const errors={PLAN_CHANGE_PARTY_CHANGED:'تغير الطرف المشترك بعد الموافقة؛ ألغِ الطلب وأكد تغييرًا جديدًا بعد مراجعة بيانات الطرف.',PLAN_CHANGE_REQUEST_INVALID:'بيانات تغيير الباقة غير صالحة؛ حدّث الشاشة.',PLAN_CHANGE_REPLACEMENT_INVALID:'مرجع الطلب السابق غير صالح؛ حدّث الشاشة.',PLAN_CHANGE_PERIOD_INACTIVE:'الجدولة متاحة لعقد نشط داخل فترته الحالية فقط.',PLAN_CHANGE_TARGET_UNCHANGED:'اختر إصدارًا مختلفًا عن الباقة الحالية.',PLAN_CHANGE_INTERVAL_MISMATCH:'يلزم اختيار باقة بنفس دورة الفوترة لحفظ مرجع الدورة الأصلي.',PLAN_CHANGE_ANCHOR_INVALID:'حدود الفترة لا تطابق مرجع العقد؛ راجع المشغل.',PLAN_CHANGE_PENDING_CHANGED:'تغير طلب التجديد المنتظر؛ حدّث الشاشة قبل المعاينة.',PLAN_CHANGE_PREVIEW_REQUIRED:'اعرض معاينة تغيير الباقة أولًا.',PLAN_CHANGE_PREVIEW_STALE:'تغير الاشتراك أو الاستخدام أو الطلب السابق؛ اعرض معاينة محدثة.',BILLING_REVISION_CONFLICT:'تغير الاشتراك من جلسة أخرى؛ حدّث الشاشة.',BILLING_CANCELLATION_PENDING:'اسحب إلغاء الاشتراك المجدول قبل تغيير الباقة.',TENANT_QUOTA_EXCEEDED:'الاستخدام الحالي أعلى من حدود الباقة المطلوبة؛ لا تُحذف الموارد. اختر باقة مناسبة أو عالج الزيادة أولًا.',RENEWAL_CONSENT_REQUIRED:'وافق على المعاينة المعروضة قبل تأكيد الجدولة.'};
export const planChangeMessage=e=>errors[e.message]||msg(e);
function price(p){const digits=p.minor_unit_exponent??2,s=String(p.amount_minor).padStart(digits+1,'0');return (digits?s.slice(0,-digits)+'.'+s.slice(-digits):s)+' '+p.currency;}
export async function scheduledPlanChangePanel(main,base,billing,pending,refresh,observedAt){
 const s=billing.subscription;if(!s)return;
 const panel=h('section',{class:'access-form','aria-label':'تغيير الباقة عند نهاية الدورة'},h('h2',{},'تغيير الباقة عند نهاية الدورة'));
 main.append(panel);
 if(s.cancellation){panel.append(h('p',{},'يوجد إلغاء للاشتراك؛ اسحبه قبل جدولة تغيير الباقة.'));return;}
 const observed=new Date(observedAt);
 if(!Number.isFinite(observed.getTime())||s.status!=='active'||new Date(s.period_start)>observed||new Date(s.period_end)<=observed){panel.append(h('p',{},'تتطلب الجدولة عقدًا نشطًا داخل فترته الحالية. الطلب المستحق القائم يبقى ظاهرًا في السجل أعلاه.'));return;}
 panel.append(h('p',{},'الباقة الحالية: '+s.plan_code+' · إصدار '+s.version),h('p',{},'نفاذ الباقة المطلوبة عند '+s.period_end+' فقط، وبسعر كامل لفترة جديدة. لا رصيد أو فرق نسبي أو تحصيل تلقائي، ولا مزايا مبكرة.'),h('p',{},'تحفظ الجدولة مرجع الدورة الأصلي وتتطلب دورة فوترة مماثلة. يعاد فحص الصلاحية والاستخدام عند التطبيق؛ الزيادة عن حدود الباقة توقف التطبيق دون حذف الموارد.'));
 const status=h('p',{role:'status','aria-live':'polite'});panel.append(status);
 let plans=[];
 try{let after='';do{const page=await api('/api/public/commercial/plans?limit=100&after='+encodeURIComponent(after));plans.push(...page.plans);after=page.next_after;}while(after);}
 catch(e){status.textContent=planChangeMessage(e);panel.append(button('إعادة تحميل الباقات',refresh));return;}
 plans=plans.filter(p=>p.plan_code!==s.plan_code||p.version!==s.version);
 if(!plans.length){panel.append(h('p',{},'لا يوجد إصدار منشور بديل لاختياره حاليًا.'));return;}
 const choice=selectField('الباقة المطلوبة للدورة التالية',plans.map((p,i)=>[String(i),p.definition.name+' · إصدار '+p.version+' · '+price(p.definition.price)]),'0');
 const worker=h('input',{type:'checkbox'}),consent=h('input',{type:'checkbox'}),quoteBox=h('div');
 if(pending)panel.append(h('p',{},'التأكيد سيُلغي الطلب المنتظر '+pending.id+' وكل دوراته المتبقية، ويستبدله بأمر تغيير واحد. الإيصالات والفواتير السابقة تبقى محفوظة.'));
 panel.append(choice.node,h('label',{},worker,' أوافق على تنفيذ تغيير الباقة بعامل محدود عند الموعد؛ دون تحصيل تلقائي.'),quoteBox,h('label',{},consent,' أوافق على معاينة تغيير الباقة واستبدال الطلب السابق إن وجد.'));
 let key=newRequestKey(),quote=null,busy=false;
 const data=()=>{const p=plans[Number(choice.input.value)];return {plan_code:p.plan_code,version:p.version,revision:s.revision,request_key:key,worker_consent:worker.checked,replace_id:pending?.id||null};};
 const invalidate=()=>{key=newRequestKey();quote=null;consent.checked=false;quoteBox.replaceChildren();status.textContent='';};
 choice.input.addEventListener('change',invalidate);worker.addEventListener('change',invalidate);
 const lock=value=>{busy=value;for(const n of [choice.input,worker,consent,preview,confirm])n.disabled=value;};
 const preview=button('معاينة تغيير الباقة المجدول',async()=>{if(busy)return;lock(true);try{quote=await api(base+'/renewals/plan-change/preview',data());consent.checked=false;quoteBox.replaceChildren(h('h3',{},'معاينة تغيير الباقة'),h('p',{},'السعر الكامل: '+price(quote.price)),h('p',{},'الرصيد: صفر · احتساب نسبي: لا'),h('p',{},quote.subscriber_party?'الفاتورة مرتبطة بإصدار بيانات الطرف المشترك المعروض في إعدادات الفوترة؛ تغييرها يمنع تنفيذ الموافقة السابقة.':'لا يوجد ملف طرف مشترك؛ إضافة ملف قبل التنفيذ تتطلب موافقة جديدة.'),h('p',{dir:'ltr'},quote.service_start+' — '+quote.period_end),h('p',{},quote.activation==='zero_price_at_boundary'?'التفعيل المجاني عند الموعد بعد التطبيق.':'تصدر فاتورة عند الموعد؛ التفعيل بعد المصالحة اليدوية وبدء الفترة.'),policyTerms(quote.target_plan.definition),h('p',{},'حدود الباقة المطلوبة: الأعضاء '+(quote.target_plan.definition.limits.users??'غير محدود')+' · المواقع '+(quote.target_plan.definition.limits.sites??'غير محدود')+' · الأجهزة '+(quote.target_plan.definition.limits.devices??'غير محدود')));status.textContent='المعاينة محفوظة في الصفحة؛ لم يتغير الاشتراك.';}catch(e){quote=null;status.textContent=planChangeMessage(e);}finally{lock(false);}});
 const confirm=button('تأكيد تغيير الباقة عند نهاية الدورة',async()=>{if(busy)return;if(!quote||!consent.checked){status.textContent='اعرض المعاينة ثم وافق عليها قبل التأكيد.';return;}lock(true);try{await api(base+'/renewals/plan-change',{...data(),consent:true,preview_token:quote.preview_token});await refresh();}catch(e){status.textContent=planChangeMessage(e);if(e.message==='PLAN_CHANGE_PREVIEW_STALE'){quote=null;consent.checked=false;quoteBox.replaceChildren();}}finally{lock(false);}});
 panel.append(preview,confirm);
}
