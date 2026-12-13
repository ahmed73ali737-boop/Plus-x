import {api,button,h,msg} from './ui.mjs';
export const usageLabels={chat_messages:'رسائل الشات',export_jobs:'مهام التصدير',storage_bytes:'تخزين ملفات الشات بالبايت'};
export function usagePolicyTerms(definition){
  const p=definition.usage_policy;
  return h('section',{},h('h3',{},'حصص الاستخدام'),h('p',{},p?.enabled?Object.entries(usageLabels).map(([key,label])=>label+': '+(p.limits[key]??'غير محدود')).join(' · '):'حصص الاستخدام الاختيارية غير مفعلة.'),p?.enabled?h('p',{},'الرسائل والتصدير لكل فترة. التخزين المحتفظ به لا يُصفّر عند التجديد. لا رسوم إضافية ولا حذف عند خفض الحد.'):null);
}
export function tenantUsagePanel(tenantId){
  const host=h('section',{class:'access-form',dir:'rtl','aria-label':'حصص الاستخدام'}),summary=h('div',{}),history=h('div',{}),feedback=h('p',{role:'status'}),actions=h('div',{});
  host.append(h('h2',{},'حصص الاستخدام'),summary,feedback,history,actions);
  async function load(after=''){
    host.setAttribute('aria-busy','true');feedback.textContent='جارٍ تحميل الاستخدام…';actions.replaceChildren();
    try{
      const data=await api('/api/account/tenants/'+encodeURIComponent(tenantId)+'/usage?limit=20&after='+encodeURIComponent(after));
      summary.replaceChildren(h('p',{},!data.service_available?'الخدمة غير متاحة حاليًا؛ الأرقام سجل للفترة السابقة وليست استحقاقًا جديدًا.':data.enabled?'الحدود من إصدار العقد النافذ. تشمل مهام التصدير المحجوزة.':'لا توجد حصص استخدام مفعلة على عقد نافذ.'),
        ...Object.entries(data.metrics).map(([key,value])=>h('p',{},usageLabels[key]+': '+value.used+' / '+(value.limit??(data.allowance_available?'غير محدود':'غير محدد في السجل'))+' · المتبقي: '+(data.allowance_available?(value.remaining??'غير محدود'):'لا يوجد استحقاق استخدام نافذ')+(value.over_limit?' · تجاوز الاستخدام الحد؛ البيانات الحالية محفوظة.':'')+(value.reset_at?' · الفترة حتى '+new Date(value.reset_at).toLocaleString('ar'):key==='storage_bytes'?' · لا إعادة ضبط للتخزين':' · لا موعد إعادة ضبط نشط'))),
        h('p',{},'يبدأ عد الرسائل والتصدير من تفعيل سياسة الاستخدام فقط. التخزين يشمل الملفات السابقة. لا يثبت هذا السجل دفعًا ولا يغير الصلاحيات.'));
      if(!after)history.replaceChildren(h('h3',{},'سجل احتساب الاستخدام'));
      for(const row of data.history)history.append(h('details',{class:'card mini'},h('summary',{},usageLabels[row.metric]+' · '+row.amount+' · '+({reserved:'محجوز',consumed:'محتسب',released:'محرر'}[row.state])),h('p',{},row.snapshot.plan_code+' · الإصدار '+row.snapshot.plan_version),h('p',{},row.snapshot.period_start+' — '+row.snapshot.period_end),...(row.snapshot.reservation_history||[]).map((item,index)=>h('p',{},'حجز '+(index+1)+': '+item.plan_code+' · الإصدار '+item.plan_version+' · الحد '+(item.limit??'غير محدود')+' · '+new Date(item.at).toLocaleString('ar'))),h('p',{},'آخر تحديث: '+new Date(row.updated_at).toLocaleString('ar'))));
      feedback.textContent=data.history.length?'':'لا توجد عمليات محتسبة في هذه الصفحة.';
      if(data.next_after)actions.append(button('المزيد من الاستخدام',()=>load(data.next_after)));
      actions.append(button('تحديث الاستخدام',()=>load()));
    }catch(error){feedback.textContent=msg(error);actions.append(button('إعادة تحميل الاستخدام',()=>load(after)));}
    finally{host.setAttribute('aria-busy','false');}
  }
  load();return host;
}
