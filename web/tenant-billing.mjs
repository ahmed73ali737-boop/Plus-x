import {policyTerms,accessSummary} from './subscription-access.mjs';
import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';
function price(p){const digits=p.minor_unit_exponent??2,v=String(p.amount_minor).padStart(digits+1,'0');return (digits?v.slice(0,-digits)+'.'+v.slice(-digits):v)+' '+p.currency;}
function periodEnd(start,interval){const d=new Date(start),day=d.getUTCDate();d.setUTCDate(1);if(interval==='year')d.setUTCFullYear(d.getUTCFullYear()+1);else d.setUTCMonth(d.getUTCMonth()+1);const last=new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+1,0)).getUTCDate();d.setUTCDate(Math.min(day,last));return d.toISOString();}
export async function tenantBillingPage(main,id){
  const base='/api/account/tenants/'+encodeURIComponent(id)+'/billing',data=await api(base),s=data.subscription,status=h('p',{role:'status'});
  const refresh=()=>tenantBillingPage(main,id),summary=h('section',{class:'access-form'},h('h1',{},'الاشتراك والفواتير'));
  const states={grace:'ضمن فترة السماح',pending_with_access:'بانتظار المصالحة مع وصول سابق',scheduled_with_access:'عقد قادم مع وصول سابق',active:'نشط',pending:'بانتظار المصالحة',cancelled:'ملغى',expired:'منتهي',not_started:'لم تبدأ الفترة'};
  summary.append(h('p',{},s?(states[data.effective_status||s.status]||s.status)+' · '+s.plan_code+' · إصدار '+s.version:'لا يوجد عقد اشتراك؛ الاستخدام الحالي غير مقيد بحصة باقة.'),h('p',{},'التحصيل الآلي غير مفعّل. تسوية الفواتير المدفوعة تحتاج مراجعة مالية من إدارة المنصة؛ لا تُعد الفاتورة إثبات دفع.'),status);
  if(s)summary.append(h('p',{},new Date(s.period_start).toLocaleString('ar')+' — '+new Date(s.period_end).toLocaleString('ar')));
  if(s)summary.append(policyTerms(s),accessSummary(data.access));
  for(const [key,label] of [['users','الأعضاء'],['sites','المواقع'],['devices','الأجهزة']])summary.append(h('p',{},label+': '+(data.usage[key]||0)+' / '+((data.access?.limits||s?.limits)?.[key]??'غير محدد')));
  main.replaceChildren(h('a',{href:'/account/tenants/'+encodeURIComponent(id)},'العودة إلى المساحة'),summary);
  main.append(h('a',{href:'/account/tenants/'+encodeURIComponent(id)+'/renewal',class:'btn secondary'},'تأكيد باقة أو جدولة تجديد واحد'));
  const catalog=await api('/api/public/commercial/plans?limit=100');
  if(catalog.plans.length){
    const plan=selectField('الباقة المنشورة',catalog.plans.map(p=>[p.plan_code,p.definition.name+' · '+price(p.definition.price)]),catalog.plans[0].plan_code),mode=selectField('نوع الطلب',s?[['change','تغيير الباقة ضمن الفترة الحالية'],['renew','تجديد بعد نهاية الفترة']]:[['enroll','اشتراك جديد']],s?'change':'enroll');
    const start=field('تاريخ بداية الاشتراك — UTC','date',new Date().toISOString().slice(0,10),{required:true}),form=h('section',{class:'access-form'},h('h2',{},'طلب الاشتراك'),plan.node,mode.node,start.node,h('p',{},'تُحسب النهاية بحسب الشهر أو السنة في إصدار الباقة. تغيير الباقة بسعر كامل دون احتساب رصيد نسبي. التجديد متاح بعد انتهاء الفترة الحالية.'));
    const policy=h('div',{});form.append(policy);
    const showPolicy=()=>policy.replaceChildren(policyTerms(catalog.plans.find(p=>p.plan_code===plan.input.value).definition),h('p',{},'استمرار الوصول أثناء الانتظار تحدده سياسة العقد السابق، وليس سياسة الباقة المطلوبة.'));
    plan.input.addEventListener('change',showPolicy);showPolicy();
    let key=newRequestKey();form.addEventListener('input',()=>{key=newRequestKey();});
    form.append(button('تأكيد طلب الاشتراك',async()=>{
      if(!start.input.reportValidity())return;
      const selected=catalog.plans.find(p=>p.plan_code===plan.input.value),action=mode.input.value;
      const from=action==='change'?s.period_start:action==='renew'?s.period_end:new Date(start.input.value+'T00:00:00Z').toISOString();
      const until=action==='change'?s.period_end:periodEnd(from,selected.definition.price.interval);
      try{await api(base+'/'+action,{plan_code:selected.plan_code,version:selected.version,revision:s?.revision||0,request_key:key,period_start:from,period_end:until});await refresh();}catch(e){status.textContent=msg(e);}
    }));main.append(form);
  }else main.append(h('p',{},'لا توجد باقة منشورة للاشتراك.'));
  if(s&&s.status!=='cancelled'){const key=newRequestKey();main.append(button('إلغاء الاشتراك',async()=>{if(!confirm('إلغاء الاشتراك يوقف إنشاء موارد جديدة فورًا، دون حذف بياناتك أو رد تلقائي للمبلغ. متابعة؟'))return;try{await api(base+'/cancel',{revision:s.revision,request_key:key});await refresh();}catch(e){status.textContent=msg(e);}},'btn secondary'));}
  const invoices=h('section',{class:'access-form'},h('h2',{},'الفواتير'));
  for(const invoice of data.invoices)invoices.append(h('article',{class:'card'},h('strong',{},price(invoice)),h('p',{},invoice.id),h('p',{},({open:'مفتوحة',settled:'مسواة',void:'ملغاة'})[invoice.status]||invoice.status),h('p',{},invoice.status==='void'?'أُلغيت هذه الفاتورة ولا يلزم تسويتها.':invoice.settlement==='manual_platform_attestation'?'مصالحة يدوية من إدارة المنصة':invoice.settlement==='zero_price'?'باقة مجانية':'بانتظار التسوية')));
  main.append(invoices);
}
