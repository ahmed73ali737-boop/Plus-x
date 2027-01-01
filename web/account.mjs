import {api,h,field,button,modal,msg,setCSRF} from './ui.mjs';

export function revokeOtherSessionsButton(sessionStatus,refresh){
  return button('إنهاء جلساتي الأخرى',async()=>{
    if(!confirm('هل تريد إنهاء جلسات حسابك الأخرى والاحتفاظ بالجلسة الحالية؟'))return;
    sessionStatus.textContent='';
    const result=await api('/api/auth/sessions/revoke-others',{});
    sessionStatus.textContent=result.revoked_sessions
      ? 'عدد الجلسات التي أُغلقت: '+result.revoked_sessions
      : 'لا توجد جلسات أخرى نشطة.';
    await refresh?.();
  },'btn secondary');
}

export function revokeAllSessionsButton(){
  return button('إنهاء جميع جلساتي على كل الأجهزة', async()=>{
    if(!confirm('سيتم تسجيل خروجك من جميع الجلسات على كل الأجهزة، بما فيها هذا الجهاز. هل تريد المتابعة؟'))return;
    await api('/api/auth/sessions/revoke-all',{});
    setCSRF('');
    location.href='/admin';
  },'btn secondary');
}

export function sessionPanel({className='card preference-card',autoLoad=true}={}){
  const result=h('p',{role:'status'});
  const summary=h('div',{'aria-live':'polite'});
  const others=revokeOtherSessionsButton(result,refresh);
  let revision=0;
  async function refresh(){
    const requested=++revision;
    summary.replaceChildren(h('p',{},'جارٍ التحقق من الجلسات…'));
    try{
      const data=await api('/api/auth/sessions');
      if(requested!==revision)return;
      others.hidden=data.active_count<=1;
      const expiry=data.current_expires_at?new Date(data.current_expires_at).toLocaleString('ar-YE'):'غير متاح';
      summary.replaceChildren(
        h('p',{},'الجلسات النشطة لهذا الحساب: ',h('strong',{},data.active_count)),
        h('p',{},'الجلسات الأخرى المفتوحة: ',h('strong',{},Math.max(0,data.active_count-1))),
        h('p',{class:'muted'},'انتهاء صلاحية الجلسة الحالية: '+expiry),
        h('small',{},'قد يفتح الجهاز نفسه أكثر من جلسة. لا يحدد العدد الأجهزة المستخدمة.'));
    }catch(error){
      if(requested===revision)summary.replaceChildren(h('p',{role:'alert'},'تعذر تحميل حالة الجلسات. '+msg(error)));
    }
  }
  if(autoLoad)void refresh();
  return h('section',{class:className+' session-panel','aria-label':'أمان الجلسات'},
    h('h2',{},'أمان الجلسات'),summary,
    h('div',{class:'actions'},button('عرض وتحديث الجلسات',refresh,'text-btn'),securityHistoryButton(),
      others,revokeAllSessionsButton()),result);
}

export function passwordPair(){
  const password=field('كلمة المرور الجديدة — 12 إلى 256 حرفًا','password','',{required:true,minlength:12,maxlength:256,autocomplete:'new-password',dir:'ltr'});
  const confirmation=field('تأكيد كلمة المرور الجديدة','password','',{required:true,minlength:12,maxlength:256,autocomplete:'new-password',dir:'ltr'});
  const reveal=button('إظهار / إخفاء كلمة المرور',()=>{const type=password.input.type==='password'?'text':'password';password.input.type=type;confirmation.input.type=type;},'text-btn');
  return {password,confirmation,node:h('div',{},password.node,confirmation.node,reveal)};
}

export function validatePasswords(pair,current){
  if(pair.password.input.value!==pair.confirmation.input.value)throw new Error('PASSWORD_CONFIRMATION_MISMATCH');
  if(current!==undefined&&pair.password.input.value===current)throw new Error('PASSWORD_MUST_DIFFER');
}

export function openRecovery(){
  modal('نسيت كلمة المرور',h('div',{},h('p',{class:'notice'},'راجع مسؤول المنصة أو جهتك لاستعادة الحساب. بعد التحقق من هويتك، يسلّمك المسؤول رابطًا خاصًا لتعيين كلمة مرور جديدة.'),h('p',{class:'muted'},'لا ترسل كلمة مرورك الحالية لأي شخص. إدخال رقم الهاتف وحده لا يغيّر كلمة المرور.'),h('a',{href:'/',class:'btn secondary'},'بيانات التواصل في الموقع')));
}

export async function resetManagedPassword(userId){
  if(!confirm('هل تحققت من هوية صاحب الحساب عبر قناة موثوقة؟ بالموافقة تصدر رابط استعادة وتبطل كلمة المرور والجلسات الحالية.'))return;
  let result;
  try{
    result=await api('/api/admin/users/'+encodeURIComponent(userId)+'/password/reset',{identity_checked:true});
  }catch(error){
    if(!(error instanceof TypeError || error.name==='AbortError' || error.status>=500))throw error;
    const body=h('div',{},h('p',{role:'alert'},'تعذر تأكيد إصدار الرابط. ربما أُبطلت كلمة المرور والجلسات السابقة. عند عودة الاتصال يمكنك إصدار رابط بديل لنفس الحساب. إصدار البديل يبطل الرابط السابق.'));
    const dialog=modal('لم يصل رابط الاستعادة',body);
    body.append(button('إصدار رابط بديل',async()=>{dialog.close();await resetManagedPassword(userId);}));
    return;
  }
  const link=new URL('/account/recover',location.origin);
  link.hash=result.recovery_token;
  const secret=field('رابط الاستعادة الخاص','text',link.href,{readonly:true,dir:'ltr',autocomplete:'off'});
  modal('استعادة الحساب من الإدارة',h('div',{},h('p',{class:'notice'},'سلّم الرابط لصاحب الحساب عبر القناة الموثوقة. يظهر هنا مرة واحدة ويُستخدم مرة واحدة.'),
    h('p',{},'ينتهي في '+new Date(result.expires_at).toLocaleString('ar-YE')),secret.node));
}

export function securityHistoryButton(){
  return button('عرض سجل أمان حسابي',async()=>{
    let events=[];
    const labels={login:'تسجيل الدخول',logout:'تسجيل الخروج',password_changed:'تغيير كلمة المرور',
      phone_login_added:'إضافة رقم للدخول',account_recovery_completed:'اكتمال استعادة الحساب',sessions_revoked_all:'إنهاء جميع الجلسات',
      sessions_revoked_others:'إنهاء الجلسات الأخرى'};
    const filter=field('بحث في آخر 50 عملية','search');
    const rows=h('ul',{'aria-live':'polite'});
    const normalize=value=>value.replace(/[٠-٩۰-۹]/g,digit=>String(digit.charCodeAt(0)%16)).replace(/[\u200e\u200f\u061c]/g,'').trim();
    function render(){
      const query=normalize(filter.input.value);
      const matches=events.map(event=>{
        const at=new Date(event.at);
        const label=labels[event.action];
        return {label,stamp:event.at,date:Number.isNaN(at.getTime())?event.at:at.toLocaleString('ar')};
      }).filter(event=>event.label&&normalize(event.label+' '+event.date+' '+event.stamp.slice(0,10)).includes(query));
      rows.replaceChildren(...matches.map(event=>h('li',{},event.label+' · ',h('time',{datetime:event.stamp},event.date))));
      if(!matches.length)rows.append(h('li',{},'لا توجد عمليات مطابقة.'));
    }
    filter.input.addEventListener('input',render);
    const content=h('div');
    const dialog=modal('سجل أمان حسابي',content);
    async function load(){
      content.replaceChildren(h('p',{role:'status'},'جارٍ تحميل سجل الأمان…'));
      try{
        const response=await api('/api/account/security-history');
        if(!dialog.open)return;
        events=response.events;
        render();
        content.replaceChildren(filter.node,rows);
        filter.input.focus();
      }catch(error){
        if(!dialog.open)return;
        const recover=error.status===401?h('a',{href:'/admin',class:'btn'},'تسجيل الدخول'):button('إعادة المحاولة',load);
        content.replaceChildren(h('p',{role:'alert'},msg(error)),recover);
        recover.focus();
      }
    }
    await load();
  },'btn secondary');
}
