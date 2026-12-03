import {api,button,h,msg} from './ui.mjs';

export function lifecyclePanel(tenantId,tenant,refresh){
  const suspended=tenant.state==='suspended';
  const panel=h('section',{class:'access-form'},h('h2',{},'حالة المساحة'),
    h('p',{},suspended?'المساحة معلقة مؤقتًا.':'المساحة نشطة.'));
  if(tenant.role!=='owner')return panel;
  panel.append(h('p',{},'التعليق يحفظ البيانات ويتيح قراءتها للمخولين، ويوقف الدعوات والانضمام ونقل الملكية وكتابة الدعم. تظل إزالة العضويات وإبطال الدعوات وإلغاء طلب النقل متاحة. لا يوقف التعليق مدد صلاحية الطلبات.'));
  const feedback=h('p',{role:'status','aria-live':'polite','data-lifecycle-status':''});
  let busy=false;
  const reload=button('تحديث حالة المساحة',async()=>{
    if(busy)return;
    busy=true;action.disabled=true;
    try{await refresh();}catch(error){feedback.textContent=msg(error);}
    finally{busy=false;action.disabled=false;}
  },'text-btn');
  const action=button(suspended?'إعادة تفعيل المساحة':'تعليق المساحة',async()=>{
    if(busy)return;
    if(!confirm(suspended?'هل تريد إعادة تفعيل العمليات في هذه المساحة؟':'هل تريد تعليق العمليات في هذه المساحة مع حفظ البيانات وإتاحة قراءتها؟'))return;
    busy=true;reload.disabled=true;feedback.textContent='';
    try{
      await api('/api/account/tenants/'+encodeURIComponent(tenantId)+'/lifecycle',{
        state:suspended?'active':'suspended',revision:tenant.state_revision});
      await refresh();
    }catch(error){feedback.textContent=msg(error);}
    finally{busy=false;reload.disabled=false;}
  });
  panel.append(action,feedback,reload);
  return panel;
}
