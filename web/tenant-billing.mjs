import {evidencePanel} from './payment-evidence.mjs';
import {prorationTrials} from './proration-trials.mjs';
import {paymentTrials} from './payment-trials.mjs';
import {tenantAccessPolicyPanel} from './access-policy.mjs';
import {tenantUsagePanel} from './tenant-usage.mjs';
import {reactivationPanel} from './subscription-reactivation.mjs';
import {billingHistory} from './tenant-billing-history.mjs';

import {prorationPreviewPanel} from './proration-preview.mjs';
import {policyTerms,accessSummary} from './subscription-access.mjs';
import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';
function billingMessage(e){return e.message==='BILLING_CANCELLATION_PENDING'?'يوجد إلغاء مجدول؛ اسحبه أولًا لتغيير الباقة أو تجديدها.':msg(e);}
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
  main.append(h('a',{href:'/account/tenants/'+encodeURIComponent(id)+'/billing-party',class:'btn secondary'},'الطرف المشترك وتفويض الفوترة'));
  if(data.billing_permissions&&!data.billing_permissions.manage){
    main.append(h('p',{},'قراءة فوترة مفوضة فقط؛ تعديل الاشتراك والتسوية والتجديد متاحة لأصحاب الصلاحية.'));
    const invoices=h('section',{class:'access-form'},h('h2',{},'الفواتير'));
    for(const invoice of data.invoices)invoices.append(h('article',{class:'card'},h('strong',{},price(invoice)),h('p',{},invoice.id),h('p',{},({open:'مفتوحة',settled:'مسواة',void:'ملغاة'})[invoice.status]||invoice.status),h('p',{},invoice.subscriber_party?.data.legal_name||'لا توجد بيانات طرف محفوظة لهذه الفاتورة')));
    main.append(invoices);await billingHistory(main,base);return;
  }
  main.append(tenantUsagePanel(id));
  await tenantAccessPolicyPanel(main,id);
  await reactivationPanel(main,base,data,refresh);
  main.append(h('a',{href:'/account/tenants/'+encodeURIComponent(id)+'/renewal',class:'btn secondary'},'تأكيد باقة أو جدولة تجديد واحد'));
  const catalog=await api('/api/public/commercial/plans?limit=100');
  const trials=prorationTrials(base);
  main.append(prorationPreviewPanel(base,s,catalog.plans,trials.action),trials.panel);
  if(catalog.plans.length){
    const plan=selectField('الباقة المنشورة',catalog.plans.map(p=>[p.plan_code,p.definition.name+' · '+price(p.definition.price)]),catalog.plans[0].plan_code),mode=selectField('نوع الطلب',s?[['change','تغيير الباقة ضمن الفترة الحالية'],['renew','تجديد بعد نهاية الفترة']]:[['enroll','اشتراك جديد']],s?'change':'enroll');
    const start=field('تاريخ بداية الاشتراك — UTC','date',new Date().toISOString().slice(0,10),{required:true}),form=h('section',{class:'access-form'},h('h2',{},'طلب الاشتراك'),plan.node,mode.node,start.node,h('p',{},'تُحسب النهاية بحسب الشهر أو السنة في إصدار الباقة. تغيير الباقة بسعر كامل دون احتساب رصيد نسبي. التجديد متاح بعد انتهاء الفترة الحالية.'));
    const policy=h('div',{});form.append(policy);
    const showPolicy=()=>policy.replaceChildren(policyTerms(catalog.plans.find(p=>p.plan_code===plan.input.value).definition),h('p',{},'استمرار الوصول أثناء الانتظار تحدده سياسة العقد السابق، وليس سياسة الباقة المطلوبة.'));
    plan.input.addEventListener('change',showPolicy);showPolicy();
    let key=newRequestKey(),quote=null,busy=false;
    const previewBox=h('div',{});form.append(previewBox);
    const command=()=>{const selected=catalog.plans.find(p=>p.plan_code===plan.input.value),action=mode.input.value;
      const from=action==='change'?s.period_start:action==='renew'?s.period_end:new Date(start.input.value+'T00:00:00Z').toISOString();
      return {plan_code:selected.plan_code,version:selected.version,revision:s?.revision||0,request_key:key,period_start:from,period_end:action==='change'?s.period_end:periodEnd(from,selected.definition.price.interval)};};
    form.addEventListener('input',()=>{key=newRequestKey();quote=null;previewBox.replaceChildren();});
    const lock=(value)=>{busy=value;for(const el of form.querySelectorAll('input,select,button'))el.disabled=value;};
    form.append(button('معاينة تغيير الباقة',async()=>{
      if(busy)return;
      if(mode.input.value!=='change'){status.textContent='المعاينة مخصصة لتغيير الباقة الحالية.';return;}
      lock(true);quote=null;previewBox.replaceChildren();
      try{const body=command(),result=await api(base+'/preview/change',body);
        if(JSON.stringify(body)!==JSON.stringify(command()))return;
        quote=result;previewBox.append(h('h3',{},'معاينة تغيير الباقة'),h('p',{},'الباقة الحالية: '+s.plan_code+' · المطلوبة: '+result.target_plan.definition.name),
          h('p',{},'الطرف في الفاتورة الجديدة: '+(result.subscriber_party?.data.legal_name||'غير محدد')) ,
          h('p',{},'السعر الكامل: '+price(result.price)+' · الرصيد المحتسب: صفر · لا احتساب نسبي.'),
          h('p',{},result.activation==='zero_price'?'الباقة مجانية؛ إتاحة الخدمة تتبع الفترة والحالة المعروضتين.':'تحتاج الباقة مصالحة يدوية؛ إتاحة الخدمة تتبع الفترة والسياسة. المعاينة لا تثبت الدفع.'),
          h('p',{},'الحالة المتوقعة الآن: '+(states[result.effective_status]||result.effective_status)),accessSummary(result.access),
          h('p',{},'بداية الخدمة بحسب العقد: '+result.service_start),
          h('p',{},'الفترة: '+result.request.period_start+' — '+result.request.period_end),
          h('p',{},'فواتير معلقة ستُلغى: '+result.void_invoice_ids.length));
      }catch(e){status.textContent=billingMessage(e);}finally{lock(false);}
    }));
    form.append(button('تأكيد طلب الاشتراك',async()=>{
      if(busy||!start.input.reportValidity())return;
      const action=mode.input.value,body=command();
      if(action==='change'&&(!quote||Object.keys(body).some(k=>String(quote.request[k])!==String(body[k]).replace('Z','+00:00')))){
        status.textContent='اعرض معاينة حديثة قبل تأكيد تغيير الباقة.';return;
      }
      lock(true);
      try{await api(base+'/'+action,{...body,...(action==='change'?{preview_token:quote.preview_token}:{})});await refresh();}
      catch(e){status.textContent=e.message==='BILLING_PREVIEW_STALE'?'تغيرت بيانات الاشتراك أو الاستخدام؛ اعرض معاينة محدثة.':billingMessage(e);if(e.message==='BILLING_PREVIEW_STALE'){quote=null;previewBox.replaceChildren();}}
      finally{lock(false);}
    }));main.append(form);
  }else main.append(h('p',{},'لا توجد باقة منشورة للاشتراك.'));
  if(s&&s.status!=='cancelled'){
    const errors={BILLING_CANCELLATION_PENDING:'يوجد إلغاء مجدول؛ اسحبه أولًا لتغيير الباقة أو تجديدها.',BILLING_CANCELLATION_ALREADY_EFFECTIVE:'دخل الإلغاء حيز التنفيذ ولا يمكن سحبه. حدّث الشاشة.',BILLING_CANCELLATION_PERIOD_INACTIVE:'الإلغاء بنهاية الفترة متاح لعقد نشط داخل فترته الحالية فقط.',BILLING_CANCELLATION_NOT_SCHEDULED:'لا يوجد إلغاء قابل للسحب؛ حدّث الشاشة.',BILLING_REVISION_CONFLICT:'تغير الاشتراك من جلسة أخرى؛ حدّث الشاشة قبل إعادة الطلب.'};
    const panel=h('section',{class:'access-form'},h('h2',{},'إلغاء الاشتراك'));
    if(s.cancellation){
      panel.append(h('p',{},'الإلغاء المجدول عند: '+s.cancellation.effective_at+' — يتوقف الوصول عند هذا الوقت دون فترة سماح أو حذف للبيانات أو رد للمبلغ.'),h('p',{},'أُلغيت أوامر التجديد السابقة. سحب الإلغاء لا يعيدها؛ يلزم تفويض جديد صريح من شاشة التجديد.'));
      if(new Date(s.cancellation.effective_at)>new Date()){
        const withdrawKey=newRequestKey();let withdrawing=false;
        panel.append(button('سحب الإلغاء المجدول',async()=>{if(withdrawing)return;withdrawing=true;try{await api(base+'/withdraw_cancel',{revision:s.revision,request_key:withdrawKey});await refresh();}catch(e){status.textContent=errors[e.message]||billingMessage(e);}finally{withdrawing=false;}}));
      }
    }
    const timing=selectField('توقيت الإلغاء',[['immediate','فورًا'],['period_end','عند نهاية الفترة الحالية']],'immediate');
    panel.append(h('p',{},'موعد الإلغاء شرط محفوظ في العقد ويستمر عند نقل الملكية أو تعطيل حساب طالبه؛ يستطيع المالك الحالي سحبه قبل الموعد.'),timing.node,h('p',{},'الإلغاء بنهاية الفترة يحتفظ بالخدمة حتى نهاية الفترة الأصلية، ويلغي أوامر التجديد السابقة فورًا. يمكن سحبه قبل الموعد فقط، دون إعادة تفويض التجديد تلقائيًا.'));
    let cancelKey=newRequestKey(),cancelling=false;timing.input.addEventListener('change',()=>{cancelKey=newRequestKey();});
    panel.append(button('إلغاء الاشتراك',async()=>{if(cancelling)return;const selected=timing.input.value;if(!confirm(selected==='immediate'?'إلغاء الاشتراك يوقف الوصول فورًا، دون حذف البيانات أو رد تلقائي للمبلغ. متابعة؟':'تأكيد الإلغاء عند '+s.period_end+' وإلغاء تفويضات التجديد السابقة؟ دون رد تلقائي للمبلغ.'))return;cancelling=true;timing.input.disabled=true;try{await api(base+'/cancel',{revision:s.revision,request_key:cancelKey,timing:selected});await refresh();}catch(e){status.textContent=errors[e.message]||billingMessage(e);}finally{cancelling=false;timing.input.disabled=false;}},'btn secondary'));
    main.append(panel);
  }
  const invoices=h('section',{class:'access-form'},h('h2',{},'الفواتير'));
  for(const invoice of data.invoices)invoices.append(h('article',{class:'card'},h('strong',{},price(invoice)),h('p',{},invoice.id),h('p',{},({open:'مفتوحة',settled:'مسواة',void:'ملغاة'})[invoice.status]||invoice.status),h('p',{},invoice.status==='void'?'أُلغيت هذه الفاتورة ولا يلزم تسويتها.':invoice.settlement==='manual_platform_attestation'?'مصالحة يدوية من إدارة المنصة':invoice.settlement==='zero_price'?'باقة مجانية':'بانتظار التسوية')));
  main.append(invoices);
  if(data.billing_permissions?.manage)main.append(evidencePanel(base,data.invoices,refresh));
  if(data.billing_permissions?.manage)paymentTrials(main,base,data.invoices,price);
  await billingHistory(main,base,trials.action);
}
