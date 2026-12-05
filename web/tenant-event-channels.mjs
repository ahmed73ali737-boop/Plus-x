import {api,button,h,msg,selectField} from './ui.mjs';

const channels={email:'البريد الإلكتروني',sms:'الرسائل النصية',whatsapp:'واتساب'};
const categories={support:'الدعم',billing:'الاشتراكات'};
const states={delivered:'تسليم مؤكد بإيصال المزود',undeliverable:'تعذر التسليم وفق إيصال المزود',pending:'بانتظار الإرسال',claimed:'محاولة جارية',accepted:'قبله المزود — لا يثبت التسليم',rejected:'رفضه المزود',unknown:'نتيجة غير معروفة',dead_letter:'توقفت المحاولات',cancelled:'ملغى',unconfigured:'المزود غير مجهز',started:'بدأت المحاولة',lease_lost:'انتهت مهلة المحاولة'};

export async function tenantEventChannelsPanel(node,path){
 const status=h('p',{'aria-live':'polite'}),body=h('div',{});
 let busy=false,offset=0;
 node.replaceChildren(h('h2',{},'إرسال أحداث النظام'),h('p',{},'اختياري ومغلق افتراضيًا. اختر قالبًا مجهزًا لكل فئة وقناة. يلزم رضا المستلم عن القناة وتفعيل فئة الإشعارات. الحفظ وإنشاء الحدث لا يرسلان؛ كل تنفيذ مؤكد يعالج إشعارًا واحدًا. لا يُرسل نص التذكرة أو الرسائل. إيصال القبول لا يثبت التسليم.'),
  status,button('تحديث أحداث النظام',()=>act(load)),body);
 async function act(task){
  if(busy)return;busy=true;status.textContent='';
  const controls=[...node.querySelectorAll('button,input,select')];controls.forEach(x=>x.disabled=true);
  try{await task();}catch(error){
   if(error.message==='EVENT_CHANNEL_POLICY_CONFLICT'){
    try{await load();status.textContent='تغيّرت السياسة؛ حُمّلت القيم الحالية. راجعها ثم احفظ.';}
    catch(reload){body.replaceChildren();status.textContent=msg(reload);}
   }else status.textContent=msg(error);
  }finally{busy=false;controls.forEach(x=>x.disabled=false);}
 }
 async function load(){
  body.replaceChildren(h('p',{},'جارٍ تحميل سياسات الأحداث وسجلها…'));
  const data=await api(path+'?offset='+offset+'&limit=30');body.replaceChildren();
  for(const policy of data.policies){
   const label=categories[policy.category]+' · '+channels[policy.channel],options=[['','غير مجهز']];
   for(const [provider,templates] of Object.entries(data.templates[policy.channel]))for(const template of templates)options.push([provider+'|'+template,provider+' · '+template]);
   const current=policy.provider_ref+'|'+policy.template_ref;
   const choice=selectField('قالب '+label,options,options.some(([value])=>value===current)?current:'');
   const enabled=h('input',{type:'checkbox',checked:policy.enabled});
   const card=h('fieldset',{class:'access-form'},h('legend',{},label),choice.node,h('label',{},enabled,'تفعيل '+label),h('small',{},'إصدار السياسة: '+policy.revision));
   card.append(button('حفظ '+label,()=>act(async()=>{
    const [provider,template]=choice.input.value.split('|');
    await api(path+'/policies/'+policy.category+'/'+policy.channel,{revision:policy.revision,enabled:enabled.checked,
     provider_ref:enabled.checked?(provider||null):null,template_ref:enabled.checked?(template||null):null},'PUT');
    await load();status.textContent='حُفظت السياسة دون إرسال.';
   })));
   body.append(card);
  }
  const candidate=[...data.intents].filter(x=>['pending','unknown','claimed'].includes(x.state)).sort((a,b)=>a.created_at.localeCompare(b.created_at)||a.id.localeCompare(b.id))[0];
  const confirm=h('input',{type:'checkbox'});
  if(candidate)body.append(h('p',{},'الحدث المحدد للتنفيذ من هذه الصفحة: '+candidate.notification_id));
  body.append(h('label',{},confirm,'أوافق على إرسال حدث نظام واحد الآن'),button('إرسال حدث واحد',()=>act(async()=>{
   if(!confirm.checked){status.textContent='أكد إرسال الحدث أولًا.';return;}
   confirm.checked=false;
   if(!candidate){status.textContent='لا توجد أحداث متاحة للإرسال في هذه الصفحة.';return;}
   try{
    const result=await api(path+'/dispatch',{confirm_send:true,intent_id:candidate.id});await load();
    status.textContent=result.status==='empty'?'لم يعد هذا الحدث متاحًا للإرسال؛ راجع حالته.':'اكتملت المحاولة؛ راجع حالتها وإيصالها.';
   }catch(error){
    try{await load();}catch{body.replaceChildren();}
    status.textContent='تعذر تأكيد نتيجة المحاولة. راجع السجل؛ لن يُرسل حدث آخر دون تأكيد جديد.';
   }
  })));
  if(!data.intents.length)body.append(h('p',{},'لا توجد أحداث في هذه الصفحة.'));
  for(const item of data.intents){
   const history=h('div',{}),card=h('article',{class:'card'},h('strong',{},states[item.state]||'حالة غير معروفة'),
    h('p',{},categories[item.category]+' · '+channels[item.channel]),h('small',{},'معرّف الحدث: '+item.notification_id),
    h('p',{},'المستلم: '+item.user_id+' · المحاولات: '+item.attempts),history);
   card.append(button('محاولات الحدث',()=>act(async()=>{
    const data=await api(path+'/intents/'+item.id+'/attempts');history.replaceChildren();
    if(!data.attempts.length)history.append(h('p',{},'لا توجد محاولات بعد.'));
    for(const attempt of data.attempts){history.append(h('p',{},attempt.number+' · '+(states[attempt.outcome]||'حالة غير معروفة')+' · '+attempt.started_at));
     if(attempt.receipt_ref)history.append(h('p',{},'إيصال المزود: '+attempt.receipt_ref));}
    for(const receipt of data.receipts)history.append(h('p',{},'متابعة '+receipt.number+' · '+(receipt.outcome==='pending'?'بانتظار تأكيد التسليم من المزود':states[receipt.outcome]||receipt.outcome)+' · '+receipt.checked_at));
   })));
   if(item.state==='accepted')card.append(button('طلب إيصال التسليم من المزود',()=>act(async()=>{
    const result=await api(path+'/intents/'+item.id+'/receipt',{confirm_query:true});await load();
    status.textContent=result.status==='unknown'?'تعذر إثبات التسليم؛ بقيت الحالة دون ترقية.':result.status==='pending'?'المزود لم يثبت التسليم بعد.':'حُفظ إيصال المتابعة.';
   })));
   if(['pending','unknown','unconfigured','rejected','dead_letter'].includes(item.state)){
    card.append(button('إلغاء الحدث',()=>act(async()=>{await api(path+'/intents/'+item.id,{action:'cancel'});await load();})));
    if(item.attempts<5)card.append(button('إعادة محاولة الحدث بنفس المعرف',()=>act(async()=>{await api(path+'/intents/'+item.id,{action:'retry'});await load();})));
   }body.append(card);
  }
  if(offset)body.append(button('أحداث أحدث',()=>act(async()=>{offset-=30;await load();})));
  if(data.has_more)body.append(button('أحداث أقدم',()=>act(async()=>{offset+=30;await load();})));
 }
 await act(load);
}


export async function tenantEventConsentPanel(node,path){
 const status=h('p',{'aria-live':'polite'}),body=h('div',{});let busy=false;
 node.replaceChildren(h('h2',{},'موافقتي على أحداث الدعم والاشتراك'),h('p',{},'موافقة مستقلة عن الشات، ومغلقة افتراضيًا حتى لو وافقت سابقًا على إشعارات المحادثات. عند موافقتك تُرسل معرفات أحداث الدعم والاشتراك وتصنيفها ومرجع قالبها إلى عنوانك الموثق دون النص الخاص. يمكنك إلغاء هذه الموافقة دون تغيير موافقة الشات.'),status,body);
 async function load(){
  body.replaceChildren();const data=await api(path+'/preferences');
  for(const [channel,label] of Object.entries(channels)){
   const enabled=h('input',{type:'checkbox',checked:!!data.preferences.find(x=>x.channel===channel)?.enabled});
   body.append(h('div',{},h('label',{},enabled,'أحداث الدعم والاشتراك عبر '+label),button('حفظ موافقة الأحداث · '+label,async()=>{
    if(busy)return;busy=true;status.textContent='';const controls=[...body.querySelectorAll('input,button')];controls.forEach(x=>x.disabled=true);
    try{await api(path+'/preferences/'+channel,{enabled:enabled.checked},'PUT');await load();status.textContent='حُفظت موافقة الأحداث دون إرسال.';}
    catch(error){status.textContent=msg(error);}finally{busy=false;controls.forEach(x=>x.disabled=false);}
   })));
  }
 }
 try{await load();}catch(error){status.textContent=msg(error);}
}
