import {api,button,field,h,msg} from './ui.mjs';
import {retentionPreviewButton} from './retention-preview.mjs';
export function closurePanel(id,data,refresh){
  if(data.tenant.role!=='owner')return null;
  const row=data.closure,base='/api/account/tenants/'+encodeURIComponent(id)+'/closure';
  const status=h('p',{role:'status'}),panel=h('section',{class:'access-form'},h('h2',{},'الإغلاق والاحتفاظ'));
  const act=async(path,body,method='POST')=>{try{await api(base+path,body,method);await refresh();}catch(e){status.textContent=msg(e);}};
  panel.append(h('p',{},row.closed_at?'المساحة مغلقة. تبقى البيانات محفوظة ولا تعمل العمليات.':'الإغلاق يحفظ البيانات ويعلق العمليات. إعادة الفتح لا تعيد التفعيل تلقائيًا.'),
    h('p',{},'انتهاء مدة الاحتفاظ لا يحذف البيانات تلقائيًا. الحجز القانوني يمنع اعتبارها جاهزة للمراجعة بغرض الحذف.'));
  if(row.closed_at){
    panel.append(h('p',{},'الاحتفاظ حتى: '+new Date(row.retain_until).toLocaleString('ar')),
      button('إعادة فتح المساحة',()=>act('/reopen',{revision:row.revision})));
  }else{
    const days=field('مدة الاحتفاظ بعد الإغلاق بالأيام','number',data.service_settings?.default_retention_days??'',{min:1,max:36500,required:true});
    panel.append(h('a',{href:'/account/tenants/'+encodeURIComponent(id)+'/service-settings'},'إعداد مدة الاحتفاظ الافتراضية والخدمات'),days.node,button('إغلاق المساحة مع حفظ البيانات',async()=>{
      if(!days.input.reportValidity()||!confirm('تأكيد إغلاق المساحة وتعليق عملياتها مع حفظ البيانات؟'))return;
      await act('',{revision:row.revision,retention_days:Number(days.input.value)});
    }));
  }
  panel.append(h('p',{},row.legal_hold?'الحجز القانوني مفعل.':'الحجز القانوني غير مفعل.'),button(row.legal_hold?'رفع الحجز القانوني':'تفعيل الحجز القانوني',async()=>{
    if(!confirm('تأكيد تغيير حالة الحجز القانوني؟'))return;
    await act('/hold',{revision:row.revision,enabled:!row.legal_hold},'PUT');
  },'btn secondary'),status);
  panel.append(retentionPreviewButton(id));
  return panel;
}
