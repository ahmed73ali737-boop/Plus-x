import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';
const errors={PRORATION_TARGET_STALE:'نُشر إصدار جديد للباقة. أعد تحميل الصفحة وراجع السعر والسياسة قبل حفظ المحاكاة.',PRORATION_POLICY_INVALID:'سياسة المحاكاة غير مكتملة؛ راجع إصدار الباقة مع الإدارة.',PRORATION_AMOUNT_INVALID:'قيمة السعر غير صالحة للمحاكاة.',PRORATION_TIME_INVALID:'وقت المحاكاة غير صالح؛ أدخل وقتًا صحيحًا وفق UTC.',PRORATION_DAYS_REQUIRE_UTC_MIDNIGHT:'سياسة الأيام تتطلب بداية ونهاية الفترة ووقت المحاكاة عند منتصف الليل UTC.',PRORATION_TIME_OUTSIDE_PERIOD:'اختر وقتًا داخل فترة الاشتراك.',PRORATION_CURRENCY_MISMATCH:'المحاكاة متاحة بين أسعار بالعملة نفسها فقط.',PRORATION_INTERVAL_MISMATCH:'المحاكاة تتطلب دورة سعر مماثلة لدورة الاشتراك.',PRORATION_SETTLED_CONTRACT_REQUIRED:'المحاكاة تتطلب عقدًا مفعّلًا وفاتورة مسوّاة.',PRORATION_PREVIEW_DISABLED:'محاكاة الاحتساب النسبي معطلة لهذا الإصدار.',BILLING_REVISION_CONFLICT:'تغير الاشتراك؛ أعد تحميل الصفحة قبل محاكاة جديدة.'};
export function prorationPreviewPanel(base,subscription,plans,trial){
  const panel=h('section',{class:'access-form','aria-label':'محاكاة الاحتساب النسبي'},h('h2',{},'محاكاة الاحتساب النسبي'),h('p',{},'دليل حساب محفوظ فقط؛ لا رصيد ولا تحصيل ولا تغيير للاشتراك. تغيير الباقة الفعلي يبقى بالسعر الكامل.'));
  const enabled=plans.filter(p=>p.definition.proration_preview?.enabled);
  if(subscription?.status!=='active'||!enabled.length){panel.append(h('p',{},'المحاكاة غير متاحة؛ تحتاج عقدًا مسوّى وسياسة محاكاة منشورة في الباقة المطلوبة.'));return panel;}
  const plan=selectField('باقة المحاكاة',enabled.map(p=>[p.plan_code,p.definition.name+' · إصدار '+p.version]),enabled[0].plan_code);
  const start=new Date(subscription.period_start),end=new Date(subscription.period_end);
  const now=new Date(),initial=now>=start&&now<end?now:start;
  let boundary=initial===start?subscription.period_start:null;
  const at=field('وقت المحاكاة — UTC','datetime-local',initial.toISOString().slice(0,-1),{required:true,step:'any'});
  panel.append(h('p',{},'حدود الفترة: '+subscription.period_start+' — '+subscription.period_end));
  const terms=h('p',{}),status=h('p',{role:'status'}),result=h('div',{});let key=newRequestKey(),busy=false;
  function describe(){const {price,proration_preview:p}=enabled.find(x=>x.plan_code===plan.input.value).definition;if(p.basis==='days'&&!boundary&&at.input.value)at.input.value=at.input.value.slice(0,10)+'T00:00';
    terms.textContent='سعر الباقة المستهدفة: '+price.amount_minor+' '+price.currency+' بأصغر وحدة للعملة. '+(p.basis==='days'?'أيام كاملة؛ يجب اختيار منتصف الليل UTC.':'حساب الزمن الدقيق المتبقي.')+' التقريب: '+(p.rounding==='down'?'لأسفل':'النصف لأعلى')+' لكل قيمة قبل حساب الفرق.';}
  describe();plan.input.addEventListener('change',describe);
  function invalidate(){
    key=newRequestKey();result.replaceChildren();status.textContent='';
  }
  plan.input.addEventListener('change',invalidate);
  at.input.addEventListener('input',()=>{boundary=null;invalidate();});
  // Native datetime-local controls can lose microseconds. Send the original
  // contract timestamp for explicit boundaries until the user edits the field.
  function pick(instant){
    if(busy)return;
    invalidate();boundary=instant;
    at.input.value=new Date(instant).toISOString().slice(0,-1);
    status.textContent='الوقت المحدد بدقة العقد: '+instant;
  }
  const first=button('استخدام بداية الفترة',()=>pick(subscription.period_start));
  const last=button('استخدام نهاية الفترة',()=>pick(subscription.period_end));
  const run=button('حفظ محاكاة حسابية',async()=>{
    if(busy||!at.input.reportValidity())return;busy=true;for(const e of [plan.input,at.input,first,last,run])e.disabled=true;
    try{const selected=enabled.find(x=>x.plan_code===plan.input.value);const saved=await api(base+'/preview/proration',{request_key:key,require_latest_target:true,revision:subscription.revision,plan_code:selected.plan_code,version:selected.version,effective_at:boundary||new Date(at.input.value+'Z').toISOString()});const s=saved.simulation;
      result.replaceChildren(h('p',{},'سعر المصدر: '+s.old_price.amount_minor+' · سعر البديل: '+s.new_price.amount_minor+' · الخصم: '+s.discount_minor+' بأصغر وحدة للعملة '+s.currency),
        h('p',{},'قيمة الفترة غير المستخدمة: '+s.unused_value_minor+' '+s.currency+' بالوحدات الصغرى'),h('p',{},'قيمة البديل: '+s.replacement_value_minor+' · الفرق: '+s.difference_minor),h('p',{},'المتبقي: '+s.remaining_units+' / '+s.total_units+' '+(s.unit==='days'?'يوم':'ميكروثانية')),h('p',{},'المبلغ الإضافي المقترح: '+s.proposed_charge_minor+' · الرصيد المقترح: '+s.proposed_credit_minor),h('p',{},'تاريخ المحاكاة: '+s.effective_at+' · لا أثر مالي'));if(trial)result.append(trial(saved));status.textContent='حُفظت المحاكاة فقط.';
    }catch(e){status.textContent=errors[e.message]||msg(e);}finally{busy=false;for(const e of [plan.input,at.input,first,last,run])e.disabled=false;}
  });panel.append(plan.node,at.node,first,last,terms,run,status,result);return panel;
}
