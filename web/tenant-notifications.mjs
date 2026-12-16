import {api,button,h,msg,selectField} from './ui.mjs';
const labels={billing_evidence_declined:'رُفض الإثبات المالي. راجع السبب في الفواتير',billing_evidence_approved:'قُبل الإثبات المالي. راجع سجل الفواتير',billing_access_transition:'سياسة الإتاحة ومهلة السماح',billing_renewal_reminder:'اقترب موعد تجديد الاشتراك',billing_period_ended:'انتهت فترة الاشتراك',billing_grace_reminder:'موعد انتهاء فترة السماح',billing_cancellation_scheduled:'إلغاء الاشتراك عند نهاية الفترة',billing_cancellation_withdrawn:'سحب الإلغاء المجدول للاشتراك',support_created:'طلب دعم جديد',support_replied:'رد على طلب الدعم',support_triaged:'تحديث حالة طلب الدعم',support_rated:'تقييم طلب الدعم',billing_enroll:'إنشاء اشتراك',billing_change:'تغيير الاشتراك',billing_renew:'تجديد الاشتراك',billing_cancel:'إلغاء الاشتراك',billing_reconciled:'تسوية فاتورة الاشتراك'};
export async function tenantNotificationsPage(main,id){
  const link='/account/tenants/'+encodeURIComponent(id),base='/api/account/tenants/'+encodeURIComponent(id)+'/notifications';
  const category=selectField('نوع الإشعار',[['all','الكل'],['support','الدعم'],['billing','الاشتراك']],'all'),filter=selectField('حالة القراءة',[['all','الكل'],['unread','غير المقروءة']],'all');
  const status=h('p',{role:'status'}),list=h('section',{'aria-label':'الإشعارات'}),preferences=h('section',{class:'access-form'});
  let cursor=0,snapshot=0,renderedCategory='all',busy=false;
  const more=button('تحميل الأقدم',()=>load(true)),refresh=button('تحديث',()=>load(false));
  async function run(action){if(busy)return;busy=true;category.input.disabled=true;filter.input.disabled=true;try{await action();}catch(e){status.textContent=msg(e);}finally{busy=false;category.input.disabled=false;filter.input.disabled=false;}}
  const batch=button('قراءة حتى 100 إشعار من النتائج الحالية',()=>run(async()=>{
    const result=await api(base+'/read',{through_sequence:snapshot,category:renderedCategory});
    await draw(false);status.textContent='عُلّم '+result.updated+' إشعارًا كمقروء. يمكنك تكرار العملية للبقية.';
  }));
  async function draw(append){
    const params=new URLSearchParams({before:append?cursor:0,limit:30,category:category.input.value,unread:filter.input.value==='unread'});
    const data=await api(base+'?'+params);if(!append)list.replaceChildren();cursor=data.next_cursor;snapshot=data.snapshot_sequence;renderedCategory=category.input.value;
    for(const item of data.notifications){
      const target=item.category==='support'?link+'/support?ticket='+encodeURIComponent(item.target_id):link+'/billing';
      list.append(h('article',{class:'card'},h('a',{href:target},labels[item.kind]||'تحديث'),h('p',{},item.read_at?'مقروء':'غير مقروء'),h('time',{datetime:item.created_at},new Date(item.created_at).toLocaleString('ar')),
        button(item.read_at?'تمييز كغير مقروء':'تمييز كمقروء',()=>run(async()=>{await api(base+'/'+encodeURIComponent(item.id),{read:!item.read_at},'PATCH');await draw(false);}),'text-btn')));
    }
    more.hidden=!data.has_more;batch.disabled=!data.unread_count;status.textContent='غير المقروءة في المساحة: '+data.unread_count;if(!list.children.length)list.append(h('p',{},'لا توجد إشعارات مطابقة.'));
  }
  async function load(append){await run(()=>draw(append));}
  async function prefs(){
    const data=await api(base+'/preferences');preferences.replaceChildren(h('h2',{},'تفضيلات الإشعارات الداخلية'),h('p',{},'تسري على الإشعارات الجديدة فقط. قنوات الإرسال الخارجية لها موافقات مستقلة.'));
    for(const pref of data.preferences){const choice=selectField(pref.category==='support'?'إشعارات الدعم':'إشعارات الاشتراك',[['true','مفعلة'],['false','متوقفة']],String(pref.enabled));
      preferences.append(h('div',{},choice.node,button('حفظ '+(pref.category==='support'?'الدعم':'الاشتراك'),()=>run(async()=>{
        try{await api(base+'/preferences/'+pref.category,{enabled:choice.input.value==='true',revision:pref.revision},'PUT');await prefs();status.textContent='حُفظ التفضيل.';}
        catch(e){await prefs();throw e;}
      }))));}
  }
  category.input.addEventListener('change',()=>load(false));filter.input.addEventListener('change',()=>load(false));
  main.replaceChildren(h('a',{href:link},'العودة إلى المساحة'),h('h1',{},'مركز الإشعارات'),h('p',{},'إشعارات شخصية عن الدعم والاشتراك؛ تظهر ما تسمح به صلاحياتك الحالية.'),category.node,filter.node,refresh,batch,status,list,more,preferences);
  await load(false);await prefs();
}
