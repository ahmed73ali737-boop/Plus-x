import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';

function endOfPeriod(start,interval){
  const date=new Date(start),day=date.getUTCDate();date.setUTCDate(1);
  if(interval==='year')date.setUTCFullYear(date.getUTCFullYear()+1);else date.setUTCMonth(date.getUTCMonth()+1);
  date.setUTCDate(Math.min(day,new Date(Date.UTC(date.getUTCFullYear(),date.getUTCMonth()+1,0)).getUTCDate()));
  return date.toISOString();
}
const errors={REACTIVATION_NOT_ELIGIBLE:'هذه الرحلة لعقد منتهٍ أو ملغى فقط.',REACTIVATION_PREVIOUS_PERIOD_NOT_ENDED:'لم تنته الفترة السابقة بعد؛ لا يمكن استعادتها تلقائيًا عبر هذه الرحلة.',REACTIVATION_PERIOD_NOT_CURRENT:'اختر فترة تبدأ بعد نهاية العقد السابق وتشمل الوقت الحالي.',REACTIVATION_OPEN_INVOICE:'توجد فاتورة مفتوحة تحتاج معالجة مستقلة قبل إعادة الاشتراك.',REACTIVATION_PREVIEW_STALE:'تغير العقد أو الاستخدام؛ اعرض معاينة محدثة.',REACTIVATION_PREVIEW_REQUIRED:'اعرض المعاينة قبل التأكيد.',BILLING_CANCELLATION_PENDING:'يلزم تثبيت الإلغاء المستحق بالعامل قبل إعادة الاشتراك.',BILLING_REVISION_CONFLICT:'تغير الاشتراك من جلسة أخرى؛ حدّث الصفحة.'};

export async function reactivationPanel(main,base,data,refresh){
  const current=data.subscription;
  if(!current||data.billing_permissions?.manage===false||!['cancelled','expired'].includes(data.effective_status))return;
  const section=h('section',{class:'access-form'},h('h2',{},'إعادة الاشتراك لفترة جديدة'));
  main.append(section);
  section.append(h('p',{},'طلب صريح بسعر الفترة الكامل، دون رد أو رصيد أو استعادة تلقائية لتفويض التجديد. لا تمحى الفواتير أو السجلات السابقة.'));
  if(current.cancellation){section.append(h('p',{},'دخل الإلغاء موعد النفاذ؛ يجب تثبيت حالته بواسطة عامل الإلغاء قبل إنشاء فترة جديدة.'));return;}
  const status=h('p',{role:'status'});section.append(status);
  let plans;
  try{plans=(await api('/api/public/commercial/plans?limit=100')).plans;}catch(e){status.textContent=msg(e);return;}
  if(!plans.length){section.append(h('p',{},'لا توجد باقة منشورة متاحة.'));return;}
  const selected=selectField('الباقة لفترة إعادة الاشتراك',plans.map(p=>[p.plan_code,p.definition.name]),plans[0].plan_code);
  const start=field('بداية الفترة الجديدة (UTC)','datetime-local',new Date().toISOString().slice(0,19),{required:true});
  start.input.min=current.period_end.slice(0,19);start.input.step='1';
  section.append(selected.node,start.node);
  const details=h('div',{});section.append(details);
  let key=newRequestKey(),quote=null,busy=false;
  const command=()=>{const plan=plans.find(p=>p.plan_code===selected.input.value),from=new Date(start.input.value+'Z').toISOString();return {request_key:key,revision:current.revision,plan_code:plan.plan_code,version:plan.version,period_start:from,period_end:endOfPeriod(from,plan.definition.price.interval)};};
  const clear=()=>{key=newRequestKey();quote=null;details.replaceChildren();status.textContent='';};
  selected.input.addEventListener('change',clear);start.input.addEventListener('input',clear);
  const lock=value=>{busy=value;for(const el of section.querySelectorAll('input,select,button'))el.disabled=value;};
  section.append(button('معاينة إعادة الاشتراك',async()=>{
    if(busy||!start.input.reportValidity())return;lock(true);
    try{
      quote=await api(base+'/reactivation/preview',command());
      const p=quote.price,d=p.minor_unit_exponent??2,n=String(p.amount_minor).padStart(d+1,'0'),amount=(d?n.slice(0,-d)+'.'+n.slice(-d):n)+' '+p.currency;
      details.replaceChildren(h('p',{},'المبلغ الكامل: '+amount),h('p',{},'الفترة: '+quote.request.period_start+' — '+quote.request.period_end),h('p',{},quote.activation==='zero_price'?'باقة مجانية؛ تفعيل عند اعتماد الطلب.':'يبقى الوصول معلقًا حتى مصالحة موثوقة من إدارة المنصة.'));
      status.textContent='راجع الفترة والمبلغ قبل التأكيد.';
    }catch(e){quote=null;details.replaceChildren();status.textContent=errors[e.message]||msg(e);}finally{lock(false);}
  }));
  section.append(button('تأكيد إعادة الاشتراك',async()=>{
    if(busy)return;if(!quote){status.textContent='اعرض معاينة حديثة أولًا.';return;}lock(true);
    try{await api(base+'/reactivation/apply',{...command(),preview_token:quote.preview_token});await refresh();}
    catch(e){status.textContent=errors[e.message]||msg(e);if(e.message==='REACTIVATION_PREVIEW_STALE'){quote=null;details.replaceChildren();}}
    finally{lock(false);}
  }));
}
