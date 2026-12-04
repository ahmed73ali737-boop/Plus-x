import {api,button,field,h,msg,selectField} from './ui.mjs';

const states={disabled:'التصعيد الآلي معطل.',ready:'جاهز للتنفيذ عند تشغيل الفحص.',
 authority_changed:'تغيرت صلاحية المالك؛ راجع الإعدادات واحفظ موافقة جديدة.',
 assignee_changed:'تغيرت عضوية المسند إليه؛ اختر عضوًا حاليًا واحفظ من جديد.',
 tenant_inactive:'المساحة معلقة أو مغلقة؛ التنفيذ متوقف.'};

export async function supportAutomationPanel(node,endpoint,mutate,refreshTickets){
 const status=h('p',{role:'status','aria-live':'polite'}),body=h('div',{});
 let busy=false;
 const refresh=button('تحديث إعدادات التصعيد',()=>act(load));
 node.replaceChildren(h('h2',{},'التصعيد الآلي المحدود'),h('p',{},
  'موافقة المالك تخص الملكية والعضوية الحاليتين. كل فحص يعالج حتى ٢٠ تذكرة ذات موعد متجاوز، مرة واحدة لكل موعد. لا ينشئ مواعيد ولا يرسل رسائل خارجية. التفعيل لا يثبت وجود تشغيل دوري؛ يلزم إعداد التشغيل من مسؤول النظام.'),status,refresh,body);
 async function act(task){
  if(busy)return;busy=true;status.textContent='';
  const controls=[...node.querySelectorAll('input,select,button')];controls.forEach(e=>e.disabled=true);
  try{await task();}catch(error){
   body.replaceChildren();
   status.textContent=error.message==='SUPPORT_AUTOMATION_CONSENT_CHANGED'?
    'تغيرت الملكية أو العضوية؛ حدّث الإعدادات وراجع الموافقة قبل الحفظ.':error.message==='SUPPORT_AUTOMATION_RUN_FAILED'?
    'فشل الفحص دون اعتماد تغييرات؛ حدّث الإعدادات وراجع حالة التشغيل.':error.message==='SUPPORT_AUTOMATION_REVISION_CONFLICT'?
    'تغيرت الإعدادات؛ حدّثها وراجع القيم قبل الحفظ.':msg(error);
  }finally{busy=false;controls.forEach(e=>e.disabled=false);}
 }
 async function load(){
  body.replaceChildren();
  const [result,space]=await Promise.all([api(endpoint+'/automation'),api(endpoint.replace(/\/support-policy$/,''))]);
  const config=result.automation;
  const enabled=field('تفعيل التصعيد الآلي','checkbox','',{checked:config.enabled});
  const delay=field('تأخير التصعيد بالدقائق','number',config.delay_minutes,{min:0,max:10080,step:1,required:true});
  const members=space.members.map(m=>[m.user_id,m.name||m.user_id]);
  if(config.assignee_id&&!members.some(([id])=>id===config.assignee_id))members.push([config.assignee_id,'عضو غير متاح — اختر عضوًا حاليًا']);
  const target=selectField('إسناد التصعيد الآلي',[['','الاحتفاظ بالإسناد الحالي'],...members],config.assignee_id||'');
  const form=h('form',{onsubmit:event=>{event.preventDefault();act(async()=>{
   await mutate('/automation',{enabled:enabled.input.checked,delay_minutes:Number(delay.input.value),
    assignee_id:target.input.value||null,revision:config.revision,consent_token:config.consent_token},'PUT');
   await load();status.textContent='حُفظت إعدادات التصعيد.';
  });}},enabled.node,delay.node,target.node,h('button',{type:'submit',class:'btn'},'حفظ إعدادات التصعيد'));
  body.replaceChildren(...(config.last_error?[h('p',{role:'alert'},'فشلت آخر محاولة تشغيل؛ لم تُعتمد تغييراتها. راجع سجل التشغيل قبل إعادة المحاولة.')]:[]),h('p',{},states[config.state]||'الحالة غير متاحة.'),h('p',{},config.last_checked_at?
   'آخر فحص مكتمل: '+new Date(config.last_checked_at).toLocaleString('ar')+' · التذاكر المصعدة: '+config.last_processed:
   'لم يُسجل فحص منذ آخر حفظ للإعدادات.'),form,
   button('معاينة التصعيد الآلي',()=>act(async()=>{
    const r=await api(endpoint+'/automation/preview',{});
    status.textContent='تذاكر مؤهلة في هذه الدفعة: '+r.tickets.length+' — دون تغيير.';
   })),button('تنفيذ فحص واحد الآن',()=>act(async()=>{
    const r=await mutate('/automation/run',{revision:config.revision});await load();await refreshTickets();
    status.textContent='صُعدت '+r.processed+' تذكرة في هذا الفحص.';
   })));
 }
 await act(load);
}
