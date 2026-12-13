import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';
const outcomes={generated:'إشعار داخلي محفوظ',skipped_late:'تجاوز نافذة التأخر',suppressed_preference:'لم يُنشأ إشعار بسبب التفضيل الشخصي'};
const kinds={renewal:'قرب التجديد',ended:'انتهاء الفترة',grace:'انتهاء السماح'};
const errors={REMINDER_SETTINGS_INVALID:'راجع حقول إعداد التذكيرات.',REMINDER_OFFSETS_INVALID:'أدخل حتى 8 أعداد صحيحة مختلفة بين 0 و365، مفصولة بفواصل.',REMINDER_LATE_POLICY_INVALID:'راجع سياسة التأخر ونافذتها.',REMINDER_REVISION_CONFLICT:'تغيرت الإعدادات في جلسة أخرى؛ حدّث العرض ثم راجعها.',REMINDER_IDEMPOTENCY_CONFLICT:'تغير محتوى الطلب السابق؛ حدّث العرض قبل الحفظ.',REMINDER_AUTHORITY_CHANGED:'تغيرت الملكية أو حالة المساحة؛ يلزم حفظ موافقة جديدة من المالك الحالي.',REMINDER_ACTOR_INACTIVE:'حساب صاحب الموافقة غير نشط؛ يلزم إعادة التهيئة من المالك الحالي.',REMINDER_GENERATION_FAILED:'تعذر إنشاء التذكيرات وتراجعت المعاملة؛ أعد المحاولة من العامل بعد المعالجة.'};
function offsets(value){const input=value.trim();if(!input)return [];const pieces=input.split(/[,،]/).map(x=>x.trim());if(pieces.length>8||pieces.some(x=>!/^\d{1,3}$/.test(x)))throw new Error('REMINDER_OFFSETS_INVALID');const values=pieces.map(Number);if(values.some(x=>x>365)||new Set(values).size!==values.length)throw new Error('REMINDER_OFFSETS_INVALID');return values;}
export async function subscriptionRemindersPanel(main,id){
  const base='/api/account/tenants/'+encodeURIComponent(id)+'/subscription-reminders';
  const panel=h('section',{class:'access-form',role:'region','aria-label':'تذكيرات الاشتراك الزمنية'}),status=h('p',{role:'status'}),content=h('div');
  panel.append(h('h2',{},'تذكيرات الاشتراك الزمنية'),h('p',{},'اختيارية ومتوقفة افتراضيًا. لا تجدد الاشتراك ولا تنشئ فاتورة أو تحصيلًا. يلزم تشغيل العامل المحدود من المشغل؛ حفظ الإعداد وحده لا يبدأ جدولة دائمة.'),status,content);main.append(panel);
  let current,cursor=null,busy=false,requestKey=newRequestKey();
  const list=h('div',{'aria-label':'سجل أحداث التذكير'}),attempts=h('div',{'aria-label':'محاولات عامل التذكير'});
  async function load(append=false){
    if(busy)return;busy=true;
    try{
      const data=await api(base+(append&&cursor?'?after='+encodeURIComponent(cursor):''));cursor=data.next_after;
      if(!append){current=data;render(data);list.replaceChildren();}
      for(const row of data.events)list.append(h('article',{class:'card'},h('strong',{},kinds[row.kind]||row.kind),h('p',{},outcomes[row.outcome]||row.outcome),h('p',{},'الموعد UTC: '+row.due_at),h('p',{},'الباقة: '+row.contract.plan_code+' · إصدار '+row.contract.version),h('p',{},'الفترة: '+row.contract.period_start+' — '+row.contract.period_end),h('p',{},'إصدار إعداد التذكير: '+row.settings_revision),h('p',{},'المرجع: '+row.event_key),h('p',{},'مرجع الإشعار الداخلي: '+(row.notification_id||'لم يُنشأ')),h('p',{},'حُفظ: '+row.created_at),h('p',{},'لا يُثبت هذا السجل إرسالًا أو تسليمًا خارجيًا.')));
      if(!list.children.length)list.append(h('p',{},'لا توجد أحداث تذكير محفوظة.'));
      more.hidden=!cursor;
      attempts.replaceChildren(h('h3',{},'آخر 20 محاولة تشغيل'));
      for(const row of data.attempts)attempts.append(h('p',{},row.created_at+' · '+(errors[row.code]||({applied:'تمت المعالجة',REMINDER_STORAGE_FAILED:'تعذر تثبيت المعاملة'})[row.code]||row.code)+' · إشعارات: '+row.generated+' · متأخرة: '+row.skipped_late+' · موقوفة بالتفضيل: '+row.suppressed_preference));
      if(!data.attempts.length)attempts.append(h('p',{},'لم تُسجل محاولة تنفيذ. المعاينة الجافة لا تحفظ محاولات.'));
    }catch(e){status.textContent=errors[e.message]||msg(e);}finally{busy=false;}
  }
  const more=button('تحميل المزيد من أحداث التذكير',()=>load(true));
  function render(data){
    const row=data.settings;requestKey=newRequestKey();
    const enabled=selectField('تفعيل التذكيرات الزمنية',[['false','متوقفة'],['true','مفعلة بموافقة المالك']],String(row.enabled));
    const renewal=field('أيام قبل التجديد — مفصولة بفواصل','text',row.renewal_days_before.join(','));
    const ended=field('أيام بعد انتهاء الفترة — مفصولة بفواصل','text',row.end_days_after.join(','));
    const grace=field('أيام قبل انتهاء السماح — مفصولة بفواصل','text',row.grace_days_before.join(','));
    const late=selectField('سياسة تأخر العامل',[['skip','تجاوز التذكير بعد مرور 24 ساعة على موعده'],['within_window','التنفيذ خلال نافذة التأخر المحددة']],row.late_policy);
    const hours=field('نافذة التأخر بالساعات','number',row.max_lateness_hours,{min:1,max:8760,required:true});
    const channels=selectField('إنشاء طلب قناة بعد الإشعار الداخلي',[['false','إشعار داخلي فقط'],['true','طلب إرسال وفق إعداد القناة وموافقة المستلم القائمة']],String(row.queue_channels));
    const form=h('form',{},enabled.node,renewal.node,ended.node,grace.node,late.node,hours.node,channels.node,h('p',{},'اترك قائمة الأيام فارغة لتعطيل نوع التذكير. جميع المواعيد UTC. تذكير السماح لا يسبق بدء السماح، ولا يصدر تذكير تجديد عند وجود إلغاء مجدول.'),h('p',{},'تغيير الإعداد أو إيقافه ثم تفعيله لا يعيد التذكير نفسه للفترة والفاتورة نفسيهما. التفضيل الشخصي لإشعارات الاشتراك يُحترم، ولا تستعاد الإشعارات الموقوفة بأثر رجعي.'));
    const save=h('button',{type:'submit',class:'btn'},'حفظ إعدادات التذكير');form.append(save);
    form.addEventListener('input',()=>{requestKey=newRequestKey();status.textContent='';});
    form.addEventListener('change',()=>{requestKey=newRequestKey();});
    form.addEventListener('submit',async e=>{
      e.preventDefault();if(busy||!form.reportValidity())return;busy=true;save.disabled=true;
      try{
        const result=await api(base,{revision:row.revision,request_key:requestKey,enabled:enabled.input.value==='true',renewal_days_before:offsets(renewal.input.value),end_days_after:offsets(ended.input.value),grace_days_before:offsets(grace.input.value),late_policy:late.input.value,max_lateness_hours:Number(hours.input.value),queue_channels:channels.input.value==='true'},'PUT');
        busy=false;await load(false);
        status.textContent=result.replayed&&result.applied_revision!==result.settings.revision?'حُفظ الطلب السابق ثم تغيرت الإعدادات؛ عُرضت القيم الحالية.':'حُفظت إعدادات التذكير. يلزم تشغيل العامل؛ لا إرسال خارجي من هذه الشاشة.';
      }catch(e){status.textContent=errors[e.message]||msg(e);}finally{busy=false;save.disabled=!current.writable;}
    });
    for(const input of form.querySelectorAll('input,select,button'))input.disabled=!data.writable;
    content.replaceChildren(h('p',{},'إصدار الإعداد: '+row.revision),form,button('تحديث إعدادات وسجل التذكير',()=>load(false)),h('h3',{},'أحداث المصدر المحفوظة'),h('p',{},'الترتيب حسب مرجع الحدث، وليس الزمن. حدّث السجل لرؤية أحداث جديدة قد تسبق المؤشر.'),list,more,attempts);
    status.textContent=data.reconfirmation_required?(errors[data.eligibility_reason]||'المساحة غير مؤهلة حاليًا؛ أعد تأكيد الإعداد بعد معالجة الحالة.'):(data.writable?'':'الإعدادات للقراءة فقط لأن المساحة معلقة أو مغلقة.');
  }
  await load(false);
}
