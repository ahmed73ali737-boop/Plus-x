import {api,button,field,h,msg,newRequestKey,selectField,check} from './ui.mjs';

const clock=minute=>String(Math.floor((minute%1440)/60)).padStart(2,'0')+':'+String(minute%60).padStart(2,'0');
const minutesOf=value=>{const [hours,minutes]=value.split(':').map(Number);return hours*60+minutes;};
const days=['الاثنين','الثلاثاء','الأربعاء','الخميس','الجمعة','السبت','الأحد'];
const priorities={low:'منخفضة',normal:'عادية',high:'عالية',urgent:'عاجلة'};
const errors={SUPPORT_POLICY_REVISION_CONFLICT:'تغيرت سياسة الدعم. أعد تحميل الصفحة وراجع المعاينة.',
 SUPPORT_REVISION_CONFLICT:'تغيرت التذكرة. حدّث القائمة ثم أعد المعاينة.',
 SUPPORT_POLICY_NOT_OVERDUE:'التصعيد متاح فقط لتذكرة مفتوحة تجاوزت موعدها الحالي.',
 SUPPORT_TICKET_CLOSED:'التذكرة مغلقة؛ لا يمكن تطبيق السياسة عليها.',
 SUPPORT_POLICY_WEEK_INVALID:'اختر ساعة عمل واحدة على الأقل أسبوعيًا. النهاية بعد البداية وفي اليوم نفسه.',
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
  const week=days.map((day,index)=>{
   const range=policy.week[index], enabled=check(day,!!range);
   const start=field('بداية '+day,'time',clock(range?.[0]??540),{required:true,step:60});
   const end=field('نهاية '+day,'time',clock(range?.[1]??1020),{required:true,step:60});
   const sync=()=>{start.input.disabled=end.input.disabled=!enabled.input.checked;};enabled.input.addEventListener('change',sync);sync();
   return {enabled,start,end};
  });
  const minutes=Object.entries(priorities).map(([key,label])=>[key,field('مهلة '+label+' (دقائق عمل)','number',policy.minutes[key],{min:1,max:2400,step:1,required:true})]);
  const save=h('button',{type:'submit',class:'btn'},'حفظ سياسة الدعم');
  settings.replaceChildren(h('h2',{},'أوقات العمل والمهل'),h('p',{},'أسبوع يبدأ الاثنين. اختر بداية العمل ونهايته بحسب المنطقة الزمنية المحددة؛ نهاية 00:00 تعني منتصف الليل في نهاية اليوم. فترة واحدة لكل يوم؛ الساعة المتكررة تُحسب مرتين والمتخطاة لا تُحسب. تُحسب المهلة من إنشاء التذكرة بدقائق العمل الفعلية. الحفظ لا يغير أي تذكرة.'),
   h('form',{class:'form',onsubmit:e=>{e.preventDefault();if(save.disabled)return;save.disabled=true;run(async()=>{
    const result=await mutate('',{revision:policy.revision,timezone:zone.input.value,
     week:week.map(w=>w.enabled.input.checked?[minutesOf(w.start.input.value),minutesOf(w.end.input.value)||1440]:null),
     minutes:Object.fromEntries(minutes.map(([key,f])=>[key,Number(f.input.value)]))},'PUT');
    policy=result.policy;renderSettings();await list();status.textContent='حُفظت السياسة دون تغيير التذاكر.';
   }).finally(()=>{save.disabled=false;});}},zone.node,...week.map(w=>h('fieldset',{},w.enabled.node,w.start.node,w.end.node)),...minutes.map(([,f])=>f.node),save));
 }
 async function list(offset=0){
  const result=await api(base+'/support?limit=20&offset='+offset);
  tickets.replaceChildren(h('h2',{},'معاينة المواعيد والتصعيد'),button('تحديث القائمة',()=>run(()=>list(offset))));
  for(const ticket of result.tickets){
   const output=h('p',{}), actions=h('div',{}), article=h('article',{},h('h3',{},ticket.subject),
    h('p',{},'الأولوية: '+priorities[ticket.priority]+' · الموعد الحالي: '+(ticket.due_at?new Date(ticket.due_at).toLocaleString('ar'):'غير محدد')),output,actions);
   tickets.append(article);
   if(ticket.state==='closed'){output.textContent='مغلقة';continue;}
   const payload={policy_revision:policy.revision,tickets:[{id:ticket.id,revision:ticket.revision}]};
   actions.append(button('معاينة الموعد',()=>run(async()=>{
    const preview=await api(endpoint+'/preview',payload);
    output.textContent='الموعد المقترح: '+new Date(preview.tickets[0].due_at).toLocaleString('ar')+' — لم تُحفظ أي تغييرات.';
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
 renderSettings();await list();
}
