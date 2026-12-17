import {api,button,field,h,msg} from './ui.mjs';
import {retentionPreviewButton} from './retention-preview.mjs';
export function closurePanel(id,data,refresh){
  if(data.tenant.role!=='owner')return null;
  const row=data.closure,base='/api/account/tenants/'+encodeURIComponent(id)+'/closure';
  const status=h('p',{role:'status'}),panel=h('section',{class:'access-form'},h('h2',{},'الإغلاق والاحتفاظ'));
  const act=async(path,body,method='POST')=>{try{await api(base+path,body,method);await refresh();}catch(e){status.textContent=msg(e);}};
  panel.append(h('p',{},row.closed_at?'المساحة مغلقة. تبقى البيانات محفوظة ولا تعمل العمليات.':'الإغلاق يحفظ البيانات ويعلق العمليات. إعادة الفتح لا تعيد التفعيل تلقائيًا.'),
    h('p',{},'انتهاء مدة الاحتفاظ لا يحذف البيانات تلقائيًا. الحجز القانوني يمنع اعتبارها جاهزة للمراجعة بغرض الحذف.'));
  const closed=Boolean(row.closed_at);
  if(closed){
    panel.append(h('p',{},'تاريخ الإغلاق الأصلي '+new Date(row.closed_at).toLocaleString('ar')),
      h('p',{},'الاحتفاظ حتى: '+new Date(row.retain_until).toLocaleString('ar')),
      button('إعادة فتح المساحة',()=>act('/reopen',{revision:row.revision})));
  }else{
    panel.append(h('a',{href:'/account/tenants/'+encodeURIComponent(id)+'/service-settings'},'إعداد مدة الاحتفاظ الافتراضية والخدمات'));
  }
  const form=h('fieldset',{class:'access-form',style:'min-width:0;max-width:100%'});
  const days=field(closed?'إجمالي أيام الاحتفاظ من تاريخ الإغلاق':'مدة الاحتفاظ بعد الإغلاق بالأيام',
    'number',closed?row.retention_days:data.service_settings?.default_retention_days??'',
    {min:1,max:36500,required:true,step:1});
  const report=h('div',{'aria-live':'polite'});
  const labels={minimum_days:'الحد العام',chat_days:'المحادثات',media_days:'الوسائط',support_days:'الدعم',extension_days:'أقرب تمديد متاح'};
  let plan=null;
  days.input.addEventListener('input',()=>{plan=null;report.replaceChildren();status.textContent='';});
  async function prepare(commit){
    if(form.disabled||!days.input.reportValidity())return;
    const total=Number(days.input.value);
    status.textContent='';
    form.disabled=true;
    try{
      if(!commit||!plan||plan.retention_days!==total){
        plan=null;
        report.textContent='جارٍ حساب المدة…';
        const data=await api(base+'?retention_days='+total);
        if(!form.isConnected)return;
        if(row.revision!==data.closure.revision){
          report.textContent='تغيرت حالة المساحة. حدّث الصفحة قبل المتابعة.';
          return;
        }
        plan=data.plan;
      }
      const date=new Date(plan.proposed_until).toLocaleString('ar');
      report.replaceChildren(
        h('p',{},'الحد الأدنى المطلوب '+plan.minimum_days+' يومًا'),
        h('ul',{},Object.entries(plan.floors).map(([key,n])=>h('li',{},labels[key]+' · '+n))),
        h('p',{},'لنسخ التصدير مدة مستقلة. التمديد لا يرفع الحجز القانوني.'),
        plan.eligible?h('p',{},(plan.estimated?'موعد تقريبي عند الإغلاق الآن ':'موعد الاحتفاظ الجديد ')+date):
          h('p',{role:'alert'},plan.minimum_days>36500?'لا يمكن التمديد ضمن سقف 36500 يوم.':'المدة أقل من الحد المطلوب. عدّل عدد الأيام وأعد المعاينة.'));
      if(!plan.eligible||!commit)return;
      const confirmation=closed?'تأكيد التمديد من تاريخ الإغلاق الأصلي حتى ':'تأكيد إغلاق المساحة وتعليق عملياتها مع حفظ البيانات حتى نحو ';
      if(!confirm(confirmation+date+'؟'))return;
      await api(base,{revision:row.revision,retention_days:total,plan_hash:plan.plan_hash},'POST');
      await refresh();
    }catch(e){
      plan=null;
      report.replaceChildren();
      status.textContent=e.status===409?'تغيرت الحالة أو السياسة. حدّث الصفحة وأعد المعاينة.':msg(e);
    }finally{form.disabled=false;}
  }
  form.append(h('legend',{},closed?'تمديد مدة الاحتفاظ':'مدة الإغلاق'),
    h('p',{},closed?'أدخل المدة الكلية بالأيام من تاريخ الإغلاق الأصلي. لا يمكن تقصير المهلة.':'تبدأ المدة عند تنفيذ الإغلاق.'),
    days.node,button('معاينة مدة الاحتفاظ',()=>prepare(false),'btn secondary'),report,
    button(closed?'تمديد الاحتفاظ دون إعادة الفتح':'إغلاق المساحة مع حفظ البيانات',()=>prepare(true)));
  panel.append(form);
  panel.append(h('p',{},row.legal_hold?'الحجز القانوني مفعل.':'الحجز القانوني غير مفعل.'),button(row.legal_hold?'رفع الحجز القانوني':'تفعيل الحجز القانوني',async()=>{
    if(!confirm('تأكيد تغيير حالة الحجز القانوني؟'))return;
    await act('/hold',{revision:row.revision,enabled:!row.legal_hold},'PUT');
  },'btn secondary'),status);
  panel.append(retentionPreviewButton(id));
  return panel;
}
