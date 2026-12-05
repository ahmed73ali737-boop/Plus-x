import {supportAutomationPanel} from './tenant-support-automation.mjs';
import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';

const clock=minute=>String(Math.floor((minute%1440)/60)).padStart(2,'0')+':'+String(minute%60).padStart(2,'0');
const minutesOf=value=>{const [hours,minutes]=value.split(':').map(Number);return hours*60+minutes;};
const days=['الاثنين','الثلاثاء','الأربعاء','الخميس','الجمعة','السبت','الأحد'];
const priorities={low:'منخفضة',normal:'عادية',high:'عالية',urgent:'عاجلة'};
const errors={SUPPORT_POLICY_REVISION_CONFLICT:'تغيرت سياسة الدعم. أعد تحميل الصفحة وراجع المعاينة.',
 SUPPORT_REVISION_CONFLICT:'تغيرت التذكرة. حدّث القائمة ثم أعد المعاينة.',
 SUPPORT_POLICY_NOT_OVERDUE:'التصعيد متاح فقط لتذكرة مفتوحة تجاوزت موعدها الحالي.',
 SUPPORT_TICKET_CLOSED:'التذكرة مغلقة؛ لا يمكن تطبيق السياسة عليها.',
 SUPPORT_POLICY_WEEK_INVALID:'اختر ساعة عمل واحدة على الأقل أسبوعيًا. حتى أربع فترات مرتبة دون تداخل لكل يوم؛ النهاية بعد البداية وفي اليوم نفسه.',
 SUPPORT_POLICY_EXCEPTIONS_INVALID:'راجع الاستثناءات: حتى ٦٠ تاريخًا وأربع فترات مرتبة دون تداخل لكل تاريخ.',
 SUPPORT_POLICY_EXCEPTION_DATE_INVALID:'أدخل تاريخًا صحيحًا لكل استثناء.',
 SUPPORT_POLICY_EXCEPTION_DUPLICATE:'تاريخ الاستثناء مكرر؛ اجمع فتراته في استثناء واحد.',
 SUPPORT_POLICY_CALENDAR_VERSION_REQUIRED:'تحتوي السياسة إعدادات أحدث. حدّث الصفحة قبل التعديل.',
 SUPPORT_POLICY_CALENDAR_VERSION_INVALID:'صيغة التقويم غير مدعومة. حدّث الصفحة.',
 SUPPORT_POLICY_CALENDAR_HORIZON:'لا تكفي أوقات العمل لإكمال المهلة خلال سنة. راجع التقويم والاستثناءات.',
 SUPPORT_POLICY_TIMEZONE_INVALID:'أدخل منطقة زمنية صحيحة مثل Asia/Riyadh.',
 SUPPORT_POLICY_MINUTES_INVALID:'المهلة لكل أولوية من دقيقة واحدة إلى ٢٤٠٠ دقيقة عمل.',
 SUPPORT_POLICY_PRIORITY_ORDER_INVALID:'مهلة الأولوية الأعلى يجب ألا تتجاوز مهلة الأولوية الأقل.'};

export async function tenantSupportPolicyPage(main,id){
 const base='/api/account/tenants/'+encodeURIComponent(id), endpoint=base+'/support-policy';
 const [space,view,account]=await Promise.all([api(base),api(endpoint),api('/api/auth/me')]);
 let policy=view.policy;
 const status=h('p',{role:'status','aria-live':'polite'}), settings=h('section',{class:'card'}), tickets=h('section',{class:'card'});
 main.replaceChildren(h('a',{href:'/account/tenants/'+encodeURIComponent(id)},'العودة إلى المساحة'),
  h('h1',{},'سياسة الدعم · '+space.tenant.name),status,settings,tickets);
 async function run(task){try{status.textContent='';await task();}catch(error){status.textContent=errors[error.message]||msg(error);}}
 // A lost acknowledgement retains the same operation key across reloads.
 async function mutate(suffix,payload,method='POST'){
  const slot=JSON.stringify(['support-policy',account.user.id,id,suffix]);
  const signature=JSON.stringify(payload);let pending;
  try{pending=JSON.parse(sessionStorage.getItem(slot));}catch{}
  if(pending?.signature!==signature){pending={signature,key:newRequestKey()};try{sessionStorage.setItem(slot,JSON.stringify(pending));}catch{}}
  const result=await api(endpoint+suffix,{...payload,request_key:pending.key},method);
  try{sessionStorage.removeItem(slot);}catch{}
  return result;
 }
 function renderSettings(){
  const zone=field('المنطقة الزمنية','text',policy.timezone,{required:true,maxlength:64});
  function rangesEditor(label,initial){
   const node=h('fieldset',{},h('legend',{},label)), rows=h('div',{});let entries=[];
   const add=h('button',{type:'button',class:'btn',onclick:()=>append([540,1020])},'إضافة فترة · '+label);
   function sync(){
    rows.replaceChildren(...entries.map(entry=>entry.node));add.disabled=entries.length>=4;
    entries.forEach((entry,index)=>{
     const suffix=index?' · الفترة '+(index+1):'';
     entry.start.node.querySelector('span').textContent='بداية '+label+suffix;
     entry.start.input.setAttribute('aria-label','بداية '+label+suffix);
     entry.end.node.querySelector('span').textContent='نهاية '+label+suffix;
     entry.end.input.setAttribute('aria-label','نهاية '+label+suffix);
    });
   }
   function append(range){
    if(entries.length>=4)return;
    const start=field('بداية '+label,'time',clock(range[0]),{required:true,step:60});
    const end=field('نهاية '+label,'time',clock(range[1]),{required:true,step:60});
    const entry={start,end};
    entry.node=h('div',{},start.node,end.node,button('حذف الفترة · '+label,()=>{entries=entries.filter(x=>x!==entry);sync();}));
    entries.push(entry);sync();
   }
   node.append(rows,add,h('p',{},'دون فترات = عطلة. رتّب الفترات دون تداخل؛ الحد أربع فترات.'));
   initial.forEach(append);
   return {node,value:()=>entries.map(e=>[minutesOf(e.start.input.value),minutesOf(e.end.input.value)||1440])};
  }
  const week=days.map((day,index)=>rangesEditor(day,policy.calendar_version===2?policy.week[index]:(policy.week[index]?[policy.week[index]]:[])));
  const exceptionsNode=h('section',{},h('h3',{},'استثناءات التواريخ')), exceptionRows=h('div',{});let exceptions=[];
  let nextException=0;
  const addException=h('button',{type:'button',class:'btn',onclick:()=>appendException('',[])},'إضافة استثناء بتاريخ');
  function appendException(date,ranges){
   if(exceptions.length>=60)return;
   const number=++nextException;
   const day=field('تاريخ الاستثناء '+number,'date',date,{required:true});
   const editor=rangesEditor('استثناء '+number,ranges), entry={day,editor};
   entry.node=h('fieldset',{},day.node,editor.node,button('حذف الاستثناء '+number,()=>{
    exceptions=exceptions.filter(x=>x!==entry);entry.node.remove();addException.disabled=false;
   }));
   exceptions.push(entry);exceptionRows.append(entry.node);addException.disabled=exceptions.length>=60;
  }
  exceptionsNode.append(h('p',{},'التاريخ بحسب المنطقة الزمنية للسياسة. يستبدل الاستثناء جميع فترات ذلك اليوم؛ اتركه دون فترات للعطلة أو أضف فترات عمل خاصة. الحد ٦٠ تاريخًا.'),exceptionRows,addException);
  Object.entries(policy.exceptions||{}).forEach(([date,ranges])=>appendException(date,ranges));
  const minutes=Object.entries(priorities).map(([key,label])=>[key,field('مهلة '+label+' (دقائق عمل)','number',policy.minutes[key],{min:1,max:2400,step:1,required:true})]);
  const save=h('button',{type:'submit',class:'btn'},'حفظ سياسة الدعم');
  const form=h('form',{class:'form',onsubmit:e=>{
   e.preventDefault();if(save.disabled)return;
   const controls=[...form.querySelectorAll('input,select,button')].map(input=>[input,input.disabled]);
   controls.forEach(([input])=>{input.disabled=true;});
   run(async()=>{
    const dates=exceptions.map(e=>e.day.input.value);
    if(new Set(dates).size!==dates.length)throw new Error('SUPPORT_POLICY_EXCEPTION_DUPLICATE');
    const result=await mutate('',{revision:policy.revision,calendar_version:2,timezone:zone.input.value,
     week:week.map(w=>w.value()),exceptions:Object.fromEntries(exceptions.map(e=>[e.day.input.value,e.editor.value()])),
     minutes:Object.fromEntries(minutes.map(([key,f])=>[key,Number(f.input.value)]))},'PUT');
    policy=result.policy;renderSettings();await list();status.textContent='حُفظت السياسة دون تغيير التذاكر.';
   }).finally(()=>controls.forEach(([input,disabled])=>{input.disabled=disabled;}));
  }},zone.node,...week.map(w=>w.node),exceptionsNode,...minutes.map(([,f])=>f.node),save);
  settings.replaceChildren(h('h2',{},'أوقات العمل والمهل'),h('p',{},'أسبوع يبدأ الاثنين. الأوقات بحسب المنطقة الزمنية المحددة؛ نهاية 00:00 تعني منتصف الليل في نهاية اليوم. الساعة المتكررة تُحسب مرتين والمتخطاة لا تُحسب. تُحسب المهلة من إنشاء التذكرة بدقائق العمل الفعلية. الحفظ لا يغير أي تذكرة.'),form);
 }
 async function list(offset=0){
  const result=await api(base+'/support?limit=20&offset='+offset);
  tickets.replaceChildren(h('h2',{},'معاينة المواعيد والتصعيد'),button('تحديث القائمة',()=>run(()=>list(offset))));
  for(const ticket of result.tickets){
   const output=h('p',{}), actions=h('div',{}), article=h('article',{},h('h3',{},ticket.subject),
    h('p',{},'الأولوية: '+priorities[ticket.priority]+' · الموعد الحالي: '+(ticket.due_at?new Date(ticket.due_at).toLocaleString('ar',{timeZone:policy.timezone})+' ('+policy.timezone+')':'غير محدد')),output,actions);
   tickets.append(article);
   if(ticket.state==='closed'){output.textContent='مغلقة';continue;}
   const payload={policy_revision:policy.revision,tickets:[{id:ticket.id,revision:ticket.revision}]};
   actions.append(button('معاينة الموعد',()=>run(async()=>{
    const preview=await api(endpoint+'/preview',payload);
    output.textContent='الموعد المقترح: '+new Date(preview.tickets[0].due_at).toLocaleString('ar',{timeZone:policy.timezone})+' ('+policy.timezone+')'+' — لم تُحفظ أي تغييرات.';
    apply.hidden=false;
   })));
   const apply=button('تطبيق الموعد المعروض',()=>run(async()=>{await mutate('/apply',payload);await list(offset);status.textContent='طُبق الموعد.';}));
   apply.hidden=true;actions.append(apply);
   if(ticket.overdue){
    const assignee=selectField('إسناد التصعيد',[['','الاحتفاظ بالإسناد الحالي'],...space.members.map(m=>[m.user_id,m.name||m.user_id])],'');
    actions.append(assignee.node,button('تصعيد هذه التذكرة إلى عاجلة',()=>run(async()=>{
     await mutate('/escalate',{...payload,...(assignee.input.value?{assignee_id:assignee.input.value}:{})});
     await list(offset);status.textContent='صُعدت التذكرة داخل المساحة دون إرسال خارجي.';
    })));
   }
  }
  if(offset)tickets.append(button('السابق',()=>run(()=>list(Math.max(0,offset-20)))));
  if(result.has_more)tickets.append(button('التالي',()=>run(()=>list(offset+20))));
 }
 const automation=h('section',{class:'card'});main.append(automation);
 renderSettings();await list();await supportAutomationPanel(automation,endpoint,mutate,()=>list());
}
