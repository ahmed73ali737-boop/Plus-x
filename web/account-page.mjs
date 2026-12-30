import {newRequestKey,api,brand,button,field,h,msg,root,setCSRF} from './ui.mjs';
import {openRecovery,passwordPair,validatePasswords,revokeAllSessionsButton,revokeOtherSessionsButton,securityHistoryButton} from './account.mjs';

export async function accountPage(){
  document.documentElement.dir='rtl';document.documentElement.lang='ar';
  document.title='حسابي | إيفنتنا';
  if(!document.querySelector('link[data-access-style]'))document.head.append(h('link',{rel:'stylesheet',href:'/assets/access.css','data-access-style':'true'}));
  const main=h('main',{class:'access-shell account-shell',id:'main-content'});
  root.replaceChildren(h('header',{class:'access-header'},brand(),h('a',{href:'/',class:'text-btn'},'تصفح الفعاليات')),main);
  if(location.pathname==='/account/tenants' || location.pathname.startsWith('/account/tenants/')){
    const {tenantPage}=await import('./tenants.mjs');
    return tenantPage(main);
  }
  if(location.pathname==='/account/plan-selection'){const {planSelectionPage}=await import('./tenant-renewal.mjs');return planSelectionPage(main);}
  if(location.pathname==='/account/recover')return recoveryPage(main);
  if(location.pathname==='/account/invite')return platformInvitePage(main);
  if(location.pathname==='/account/request')return requestPage(main);
  if(location.pathname==='/account/signup')return signup(main);
  if(location.pathname==='/account/login'){location.replace('/admin');return;}
  try{
    const state=await api('/api/auth/me');setCSRF(state.csrf,state.idle_timeout_seconds);
    if(state.user.must_change_password){location.replace('/admin');return;}
    try{const certificates=await api("/api/self-certificates/access");if(certificates.can_manage||certificates.has_history)document.querySelector(".access-header").append(h("a",{href:"/certificates",class:"text-btn"},"خدمة الشهادات"));}catch{}
    return profile(main,state.user);
  }catch(error){
    if(error.status===401){location.replace('/admin');return;}
    main.append(h('p',{role:'alert',class:'notice'},msg(error)),button('إعادة المحاولة',()=>location.reload()));
  }
}

function signup(main){
  const name=field('الاسم','text','',{required:true,maxlength:160,autocomplete:'name'});
  const phone=field('رقم الهاتف','tel','',{required:true,maxlength:40,autocomplete:'tel',inputmode:'tel',dir:'ltr',placeholder:'777 123 456'}),pair=passwordPair();
  const status=h('p',{role:'status','aria-live':'polite'}),submit=h('button',{type:'submit',class:'btn'},'إرسال طلب حسابي');
  const form=h('form',{class:'access-form signup-form'},h('span',{class:'eyebrow'},'حسابك في إيفنتنا'),h('h1',{},'ابدأ برقم هاتفك'),h('p',{class:'muted'},'أدخل بياناتك لتقديم الطلب. يمكنك تسجيل الدخول بعد موافقة المشرف، ولا تحتاج إلى رمز تحقق.'),name.node,phone.node,pair.node,status,submit,h('div',{class:'actions'},h('a',{href:'/admin',class:'text-btn'},'لدي حساب · تسجيل الدخول'),h('a',{href:'/',class:'text-btn'},'الاستمرار كضيف')));
  let busy=false,requestKey=newRequestKey();
  form.addEventListener('input',()=>{requestKey=newRequestKey();if(!busy)status.textContent='';});
  form.addEventListener('submit',async event=>{
    event.preventDefault();if(busy||!form.reportValidity())return;
    busy=true;submit.disabled=true;status.textContent='جارٍ إرسال الطلب…';
    try{
      validatePasswords(pair);
      const state=await api('/api/auth/register',{request_key:requestKey,name:name.input.value.trim(),phone:phone.input.value,password:pair.password.input.value,confirmation:pair.confirmation.input.value});
      pair.password.input.value='';pair.confirmation.input.value='';location.href='/account/request#'+encodeURIComponent(state.tracking_token);
    }catch(error){status.textContent=msg(error);}
    finally{busy=false;submit.disabled=false;}
  });
  main.append(form);name.input.focus({preventScroll:true});
}

function profile(main,user){
  main.append(h('section',{class:'access-hero'},h('span',{class:'access-kicker'},'مرحبًا بك'),h('h1',{},user.name),h('p',{dir:'ltr'},user.phone||user.email||''),h('div',{class:'access-hero-actions'},h('a',{href:'/',class:'btn'},'استكشف الفعاليات'),user.management_access?h('a',{href:'/admin',class:'btn secondary'},'مساحة الإدارة'):h('a',{href:'/start#account',class:'btn secondary'},'طلب مساحة لجهتي'),button('تسجيل الخروج',async()=>{await api('/api/auth/logout',{});setCSRF('');location.href='/admin';},'text-btn'))));
  main.append(h('a',{href:'/account/tenants',class:'btn secondary'},'مساحات العمل'));
  const current=field('كلمة المرور الحالية','password','',{required:true,autocomplete:'current-password',maxlength:256}),pair=passwordPair(),status=h('p',{role:'status','aria-live':'polite'}),submit=h('button',{type:'submit',class:'btn'},'حفظ كلمة المرور');
  const form=h('form',{class:'access-form'},h('h2',{},'أمان حسابي'),h('p',{class:'muted'},'تغيير كلمة المرور ينهي الجلسات على جميع الأجهزة. بعدها تدخل بالكلمة الجديدة.'),current.node,pair.node,status,submit,button('نسيت كلمة المرور',openRecovery,'text-btn'));
  let busy=false;
  form.addEventListener('submit',async event=>{
    event.preventDefault();if(busy||!form.reportValidity())return;busy=true;submit.disabled=true;
    try{validatePasswords(pair,current.input.value);await api('/api/auth/password',{current:current.input.value,password:pair.password.input.value,confirmation:pair.confirmation.input.value});setCSRF('');location.href='/admin';}
    catch(error){status.textContent=msg(error);}finally{busy=false;submit.disabled=false;}
  });
  const sessionStatus=h('p',{role:'status'});
  main.append(form,h('section',{class:'access-form'},h('h2',{},'أمان الجلسات'),
    revokeOtherSessionsButton(sessionStatus),revokeAllSessionsButton(),securityHistoryButton(),sessionStatus));
  if(user.phone)phoneVerification(main,user);
  if(!user.phone){
    const phone=field('رقم الهاتف للدخول','tel','',{required:true,maxlength:40,inputmode:'tel',autocomplete:'tel',dir:'ltr'}),password=field('كلمة مرور الحساب الحالية','password','',{required:true,maxlength:256,autocomplete:'current-password'}),output=h('p',{role:'status','aria-live':'polite'});
    const submit=h('button',{type:'submit',class:'btn'},'ربط الهاتف بحسابي');
    const resume=h('div',{class:'actions',hidden:true},h('a',{href:'/account/login',target:'_blank',rel:'noopener',class:'btn secondary'},'تسجيل الدخول في تبويب آخر'));
    const link=h('form',{class:'access-form',id:'phone-login',method:'post'},h('h2',{},'الدخول برقم الهاتف'),h('p',{class:'muted'},'أضف رقمك لحسابك الحالي. تنتهي جلسات الحساب بعد الربط؛ سجّل الدخول مجددًا، ثم تابع هنا للتحقق الاختياري من ملكية الرقم.'),phone.node,password.node,output,submit,resume);
    let linking=false,linked=false;
    resume.append(button('متابعة بعد تسجيل الدخول',async()=>{
      try{
        const currentUser=await ownAccountState(user);
        if(!currentUser.phone){output.textContent='لم يظهر رقم مرتبط بالحساب بعد. يمكنك مراجعة الرقم وكلمة المرور ثم إعادة الربط.';return;}
        main.replaceChildren();profile(main,currentUser);
      }catch(error){output.textContent=phoneError(error);}
    },'btn secondary'));
    link.addEventListener('submit',async event=>{
      event.preventDefault();if(linking||linked||!link.reportValidity())return;linking=true;submit.disabled=true;output.textContent='جارٍ ربط رقم الدخول…';
      try{
        const result=await api('/api/auth/phone',{phone:phone.input.value,current:password.input.value});
        if(result.ok!==true||result.login_required!==true||typeof result.phone!=='string'||!result.phone)throw new Error('PHONE_RESPONSE_UNCONFIRMED');
        linked=true;phone.input.value=result.phone;password.input.value='';phone.input.disabled=true;password.input.disabled=true;setCSRF('');
        output.textContent='تم ربط رقم الدخول وإنهاء الجلسات السابقة. سجّل الدخول برقمك وكلمة مرورك، ثم تابع هنا. إثبات ملكية الرقم خطوة اختيارية بعد الدخول.';
        resume.hidden=false;
      }catch(error){
        if(phoneOperationUncertain(error)){
          output.textContent='تعذر تأكيد نتيجة الربط. قد يكون الرقم رُبط وانتهت الجلسة. سجّل الدخول في تبويب آخر ثم تحقق من حالة الحساب قبل إعادة الطلب.';
          resume.hidden=false;
        }else{
          output.textContent=phoneError(error);
          if((error.status===401||error.status===403)&&error.message!=='INVALID_CREDENTIALS')resume.hidden=false;
        }
      }finally{linking=false;submit.disabled=linked;}
    });
    main.append(link);
  }
}

function phoneOperationUncertain(error){
  if(['PHONE_VERIFICATION_UNAVAILABLE','PHONE_VERIFICATION_REFUSED'].includes(error.message))return false;
  return error instanceof TypeError||error.name==='AbortError'||error.status>=500||['SERVER_RESPONSE_INVALID','PHONE_RESPONSE_UNCONFIRMED'].includes(error.message);
}

function phoneError(error){
  const messages={
    CODE_INVALID:'أدخل رمز الرسالة المكوّن من 4 إلى 8 أرقام.',
    INVALID_CODE:'الرمز غير صحيح. راجع آخر رسالة وحاول مجددًا؛ المحاولات محدودة.',
    VERIFICATION_EXPIRED:'انتهت صلاحية الرمز. اطلب رمزًا جديدًا ثم أدخل آخر رمز يصلك.',
    NO_PENDING_VERIFICATION:'لا يوجد طلب تحقق صالح لهذا الرقم. حدّث الحالة للتحقق من اكتماله، أو اطلب رمزًا جديدًا.',
    VERIFICATION_ATTEMPTS_EXHAUSTED:'نفدت محاولات هذا الرمز. اطلب رمزًا جديدًا عندما يسمح حد الإرسال.',
    VERIFICATION_RATE_LIMITED:'بلغت طلبات الرموز الحد المسموح حاليًا. انتظر ثم أعد المحاولة؛ إعادة تحميل الصفحة لا تتجاوز هذا الحد.',
    PHONE_VERIFICATION_UNAVAILABLE:'خدمة التحقق غير متاحة الآن. يمكنك تحديث الحالة وإعادة المحاولة لاحقًا.',
    PHONE_VERIFICATION_REFUSED:'تعذر إتمام الطلب لدى خدمة التحقق. أعد المحاولة لاحقًا، أو تواصل مع مسؤول المنصة إذا استمرت المشكلة.',
    PHONE_RESPONSE_UNCONFIRMED:'لم يصل تأكيد صالح من الخادم. حدّث الحالة قبل إعادة المحاولة.',
    PHONE_REQUIRED:'لا يوجد رقم هاتف مرتبط بالحساب حاليًا. حدّث الحالة ثم افتح صفحة الحساب لربط رقمك.',
    INVALID_CREDENTIALS:'كلمة مرور الحساب الحالية غير صحيحة. راجعها ثم أعد المحاولة.',
    ACCOUNT_CHANGED:'الحساب المفتوح تغيّر في تبويب آخر. أعد فتح صفحة حسابك قبل متابعة التحقق.',
  };
  if(messages[error.message])return messages[error.message];
  if(error.status===401||error.status===403)return 'يلزم تسجيل الدخول مجددًا. افتح تسجيل الدخول في تبويب آخر، ثم حدّث الحالة هنا.';
  return msg(error);
}

async function ownAccountState(user){
  const state=await api('/api/auth/me');
  if(!state.user||state.user.id!==user.id)throw new Error('ACCOUNT_CHANGED');
  setCSRF(state.csrf,state.idle_timeout_seconds);
  return state.user;
}

function phoneVerification(main,user){
  const phone=h('p',{dir:'ltr'},user.phone),proof=h('p',{role:'status','aria-live':'polite'});
  const capability=h('p',{class:'muted'}),feedback=h('p',{role:'status','aria-live':'polite'}),expiry=h('p',{class:'small'}),attempts=h('p',{class:'small'});
  const refresh=h('button',{type:'button',class:'btn secondary'},'خيارات التحقق من الهاتف');
  const send=h('button',{type:'button',class:'btn'},'طلب رمز SMS');
  const resume=h('button',{type:'button',class:'text-btn'},'لدي رمز تحقق');
  const code=field('رمز التحقق من الهاتف','text','',{required:true,minlength:4,maxlength:8,inputmode:'numeric',autocomplete:'one-time-code',pattern:'[0-9٠-٩۰-۹]{4,8}',dir:'ltr'});
  const confirm=h('button',{type:'submit',class:'btn'},'تأكيد رمز التحقق');
  const entry=h('form',{method:'post',hidden:true},code.node,expiry,attempts,confirm);
  const signIn=h('a',{href:'/account/login',target:'_blank',rel:'noopener',class:'text-btn',hidden:true},'تسجيل الدخول في تبويب آخر');
  const panel=h('section',{class:'access-form',id:'phone-verification'},h('h2',{},'التحقق من رقم الهاتف'),phone,proof,
    h('p',{class:'muted'},'تحقق اختياري لإثبات ملكية رقم حسابك. يبقى تسجيل الدخول بكلمة المرور متاحًا، وتختار موافقات الرسائل من إعداداتها.'),
    capability,h('div',{class:'actions'},refresh,send,resume,signIn),entry,feedback);
  main.append(panel);
  let opened=false,configured=null,busy=false,sessionBlocked=false,stage='idle',requested=false,expiresAt=null,expiryTimer=null,initialAttempts=null;

  function render(){
    const verified=user.phone_verified===true;
    proof.textContent=verified?'تم التحقق من ملكية رقم الهاتف.':'رقم الدخول غير موثّق بعد.';
    phone.textContent=user.phone||'';
    refresh.textContent=opened?'تحديث حالة التحقق':'خيارات التحقق من الهاتف';
    refresh.disabled=busy;
    send.hidden=!opened||verified||configured!==true;
    send.disabled=busy||sessionBlocked||configured!==true;
    send.textContent=requested?'إعادة إرسال رمز SMS':'طلب رمز SMS';
    resume.hidden=!opened||verified||configured!==true||['entry','pending'].includes(stage);
    resume.disabled=busy||sessionBlocked;
    entry.hidden=verified||!['entry','pending','expired','exhausted'].includes(stage);
    code.input.readOnly=busy;
    confirm.disabled=busy||sessionBlocked||configured!==true||!['entry','pending'].includes(stage);
    signIn.hidden=!sessionBlocked;
    if(verified)capability.textContent='حالة التحقق مؤكدة من الخادم لهذا الرقم.';
    else if(!opened)capability.textContent='افتح الخيارات لمعرفة توفر خدمة التحقق. فتح الخيارات لا يرسل رسالة.';
    else if(configured===true)capability.textContent='خدمة التحقق مهيأة. إرسال الرسالة يبدأ بطلبك؛ توفر الإعدادات لا يؤكد وصول رسالة.';
    else if(configured===false)capability.textContent='التحقق الاختياري غير متاح في إعدادات المنصة الحالية. يمكنك الاستمرار بحسابك وتحديث الحالة لاحقًا.';
    else capability.textContent=busy?'جارٍ قراءة حالة التحقق وإعداداتها…':'تعذر معرفة توفر خدمة التحقق. حدّث الحالة لإعادة المحاولة.';
    expiry.textContent=expiresAt?('الموعد المعلن لانتهاء الرمز: '+new Date(expiresAt).toLocaleString('ar-YE')):entry.hidden?'':'تحدد خدمة الرسائل صلاحية الرمز؛ إذا انتهى فاطلب رمزًا جديدًا.';
    attempts.textContent=initialAttempts===null?'':'المحاولات المتاحة عند الإرسال: '+initialAttempts;
  }

  function stopExpiry(){if(expiryTimer!==null)clearTimeout(expiryTimer);expiryTimer=null;}
  function watchExpiry(){
    stopExpiry();
    if(!expiresAt||stage!=='pending'||user.phone_verified===true)return;
    const remaining=expiresAt-Date.now();
    if(remaining<=0){stage='expired';if(!busy&&!sessionBlocked)feedback.textContent='وصل الموعد المعلن لانتهاء الرمز. اطلب رمزًا جديدًا للمتابعة.';render();return;}
    expiryTimer=setTimeout(watchExpiry,Math.min(remaining,2147483647));
  }
  function verified(result){
    if(result.verified!==true||result.phone!==user.phone)throw new Error('PHONE_RESPONSE_UNCONFIRMED');
    user.phone_verified=true;stage='verified';code.input.value='';expiresAt=null;initialAttempts=null;stopExpiry();
    feedback.textContent='أكد الخادم اكتمال التحقق من ملكية رقمك.';
  }
  async function refreshState(){
    if(busy)return;busy=true;opened=true;feedback.textContent='';render();
    try{
      const currentUser=await ownAccountState(user);
      if(currentUser.phone!==user.phone){code.input.value='';stage='idle';expiresAt=null;initialAttempts=null;requested=false;stopExpiry();}
      Object.assign(user,currentUser);sessionBlocked=false;
      if(!user.phone){sessionBlocked=true;configured=false;feedback.textContent='لم يعد هناك رقم مرتبط بالحساب. أعد فتح صفحة الحساب لربط رقمك.';return;}
      if(user.phone_verified===true){verified({verified:true,phone:user.phone});return;}
      if(stage==='verified')stage='idle';
      const options=await api('/api/auth/options');
      if(typeof options.phone_verification_available!=='boolean')throw new Error('PHONE_RESPONSE_UNCONFIRMED');
      configured=options.phone_verification_available;
      if(configured)feedback.textContent='يمكنك طلب رمز جديد أو إدخال رمز وصل سابقًا. استخدم آخر رمز يصلك.';
    }catch(error){
      configured=null;
      if(error.status===401||error.status===403||error.message==='ACCOUNT_CHANGED')sessionBlocked=true;
      feedback.textContent=phoneError(error);
    }finally{busy=false;watchExpiry();render();}
  }
  refresh.addEventListener('click',refreshState);
  resume.addEventListener('click',()=>{
    if(busy||sessionBlocked||configured!==true)return;
    stage='entry';expiresAt=null;initialAttempts=null;stopExpiry();feedback.textContent='أدخل آخر رمز وصل إلى رقم حسابك. يتحقق الخادم من صلاحيته ومن المحاولات المتبقية.';render();code.input.focus();
  });
  send.addEventListener('click',async()=>{
    if(busy||sessionBlocked||configured!==true||user.phone_verified===true)return;
    busy=true;feedback.textContent='جارٍ طلب إرسال الرمز…';render();
    try{
      const result=await api('/api/auth/phone/verify/start',{});
      if(result.verified===true){verified(result);return;}
      if(result.sent!==true)throw new Error('PHONE_RESPONSE_UNCONFIRMED');
      requested=true;stage='pending';code.input.value='';
      const deadline=typeof result.expires_at==='string'?Date.parse(result.expires_at):NaN;
      expiresAt=Number.isFinite(deadline)?deadline:null;
      initialAttempts=Number.isInteger(result.attempts_left)&&result.attempts_left>=0?result.attempts_left:null;
      feedback.textContent='قبلت خدمة التحقق طلب إرسال SMS إلى رقمك. أدخل آخر رمز يصلك؛ طلب الإرسال لا يؤكد تسليم الرسالة.';
      if(initialAttempts===0){stage='exhausted';feedback.textContent=phoneError(new Error('VERIFICATION_ATTEMPTS_EXHAUSTED'));}
    }catch(error){
      if(error.status===401||error.status===403)sessionBlocked=true;
      feedback.textContent=phoneOperationUncertain(error)
        ?'تعذر تأكيد طلب الإرسال. ربما تصل رسالة؛ احتفظ بهذه الصفحة وأدخل آخر رمز إن وصلك، أو حدّث الحالة قبل طلب رمز آخر.'
        :phoneError(error);
      if(phoneOperationUncertain(error)){stage='entry';expiresAt=null;initialAttempts=null;stopExpiry();}
    }finally{busy=false;watchExpiry();render();if(stage==='pending')code.input.focus();}
  });
  entry.addEventListener('submit',async event=>{
    event.preventDefault();
    if(busy||sessionBlocked||configured!==true||!['entry','pending'].includes(stage))return;
    code.input.value=code.input.value.replace(/[٠-٩۰-۹]/g,digit=>String(digit.charCodeAt(0)%16)).trim();
    if(!/^[0-9]{4,8}$/.test(code.input.value)){feedback.textContent=phoneError(new Error('CODE_INVALID'));code.input.focus();return;}
    if(!entry.reportValidity())return;
    busy=true;feedback.textContent='جارٍ التحقق من الرمز…';render();
    try{verified(await api('/api/auth/phone/verify/check',{code:code.input.value}));}
    catch(error){
      // The check error carries no authoritative remaining-attempt count.
      initialAttempts=null;
      if(error.status===401||error.status===403)sessionBlocked=true;
      if(error.message==='VERIFICATION_EXPIRED'){stage='expired';stopExpiry();}
      if(error.message==='VERIFICATION_ATTEMPTS_EXHAUSTED'){stage='exhausted';stopExpiry();}
      if(error.message==='NO_PENDING_VERIFICATION'){stage='expired';expiresAt=null;stopExpiry();}
      feedback.textContent=phoneOperationUncertain(error)
        ?'تعذر تأكيد نتيجة التحقق. احتُفظ بالرمز في هذه الصفحة فقط. حدّث حالة التحقق قبل إعادة المحاولة؛ قد تكون العملية اكتملت.'
        :phoneError(error);
    }finally{busy=false;watchExpiry();render();}
  });
  globalThis.addEventListener?.('pagehide',()=>{stopExpiry();code.input.value='';});
  globalThis.addEventListener?.('pageshow',watchExpiry);
  globalThis.addEventListener?.('focus',watchExpiry);
  render();
}

async function requestPage(main){
  const token=decodeURIComponent(location.hash.slice(1)),status=h('p',{role:'status','aria-live':'polite'}),box=h('section',{class:'access-form'});
  main.append(h('h1',{},'متابعة طلب الحساب'),h('p',{class:'muted'},'احتفظ بهذا الرابط بسرية لتتابع القرار وتعيّن كلمة المرور بعد الموافقة. لا توجد رسالة بريد أو SMS آلية.'),status,box,button('تحديث الحالة',draw,'btn secondary'));
  async function draw(){try{
    const r=await api('/api/account-requests/status',{tracking_token:token});box.replaceChildren();status.textContent=({pending:'بانتظار الموافقة',approved:'تم اعتماد الطلب',rejected:'رُفض الطلب',expired:'انتهت صلاحية الطلب',cancelled:'أُلغي الطلب'})[r.status]||r.status;
    box.append(h('p',{},r.name+' · '+(r.phone||r.email||'')),h('code',{},r.id),h('p',{},'المشرف: '+r.supervisor_name),h('p',{},'النطاق: '+(r.scope_name||r.scope_id)+(r.organization_name?' · '+r.organization_name:'')));
    if(r.decision_reason)box.append(h('p',{},r.decision_reason));
    if(r.status==='pending')box.append(h('p',{},'لا يمكن الدخول أو إدارة النطاق قبل الموافقة.'),button('إلغاء طلبي',async()=>{await api('/api/account-requests/cancel',{tracking_token:token});await draw();},'text-btn'));
    if(r.setup_required&&r.setup_expired)box.append(h('p',{},'انتهت صلاحية تعيين كلمة المرور. راجع المشرف لتجديدها؛ لا يمكن تسجيل الدخول بعد.'));
    else if(r.setup_required){
      const pair=passwordPair(),feedback=h('p',{role:'status'}),submit=h('button',{type:'submit',class:'btn'},'تعيين كلمة المرور'),form=h('form',{},h('p',{},'رابط التعيين صالح حتى '+new Date(r.setup_expires_at).toLocaleString('ar-YE')+' ويستخدم مرة واحدة.'),pair.node,feedback,submit);let busy=false;
      form.addEventListener('submit',async e=>{e.preventDefault();if(busy||!form.reportValidity())return;busy=true;submit.disabled=true;try{validatePasswords(pair);await api('/api/account-requests/password',{tracking_token:token,password:pair.password.input.value,confirmation:pair.confirmation.input.value});pair.password.input.value='';pair.confirmation.input.value='';await draw();}catch(err){feedback.textContent=msg(err);}finally{busy=false;submit.disabled=false;}});box.append(form);
    }else if(r.status==='approved'&&!r.account_requested)box.append(h('p',{},'تم اعتماد ملف الجهة دون إنشاء حساب دخول.'));
    else if(r.status==='approved')box.append(h('a',{href:'/admin',class:'btn'},'تسجيل الدخول'));
    else if(r.status!=='pending')box.append(h('a',{href:'/start#account',class:'btn secondary'},'تقديم طلب جديد'));
  }catch(e){status.textContent=msg(e);}}
  await draw();
}

async function platformInvitePage(main){
  const token=decodeURIComponent(location.hash.slice(1)),status=h('p',{role:'status','aria-live':'polite'});
  main.append(h('h1',{},'طلب حساب مدير منصة مدعو'),status);
  try{
    const invite=await api('/api/account-invites/inspect',{invitation_token:token});
    const pair=passwordPair(),submit=h('button',{type:'submit',class:'btn'},'تقديم طلبي للمشرف'),form=h('form',{class:'access-form'},h('p',{},invite.name+' · '+(invite.phone||invite.email||'')),h('p',{},'البيانات مرتبطة بالدعوة. اختر كلمة مرورك، ثم انتظر الموافقة. لن تظهر كلمة المرور للمشرف.'),pair.node,submit);let busy=false;
    if(invite.submitted){location.href='/account/request#'+encodeURIComponent(token);return;}
    form.addEventListener('submit',async e=>{e.preventDefault();if(busy||!form.reportValidity())return;busy=true;submit.disabled=true;try{validatePasswords(pair);const r=await api('/api/account-invites/accept',{invitation_token:token,password:pair.password.input.value,confirmation:pair.confirmation.input.value});pair.password.input.value='';pair.confirmation.input.value='';location.href='/account/request#'+encodeURIComponent(r.tracking_token);}catch(error){status.textContent=msg(error);}finally{busy=false;submit.disabled=false;}});main.append(form);
  }catch(e){status.textContent=msg(e);}
}

function recoveryPage(main){
  let token=location.hash.slice(1);
  history.replaceState(null,'',location.pathname);
  const loginLink=()=>h('a',{href:'/admin',class:'btn secondary'},'تسجيل الدخول');
  main.append(h('h1',{},'استعادة حسابي'));
  if(!/^[A-Za-z0-9_-]{43}$/.test(token)){
    main.append(h('p',{role:'alert'},'رابط الاستعادة غير صالح. راجع المسؤول للحصول على رابط جديد.'),loginLink());
    return;
  }
  const pair=passwordPair(),status=h('p',{role:'status','aria-live':'polite'});
  const submit=h('button',{type:'submit',class:'btn'},'حفظ كلمة المرور الجديدة');
  const form=h('form',{class:'access-form'},pair.node,status,submit);
  form.addEventListener('submit',async event=>{
    event.preventDefault();
    if(submit.disabled || !form.reportValidity())return;
    submit.disabled=true;
    try{
      validatePasswords(pair);
      status.replaceChildren();
      await api('/api/auth/recovery/complete',{token,password:pair.password.input.value,confirmation:pair.confirmation.input.value});
      token='';
      form.replaceChildren(h('p',{role:'status'},'حُفظت كلمة المرور الجديدة. سجّل الدخول بها.'),
        loginLink());
    }catch(error){
      if(error.status===403 && error.message==='RECOVERY_UNAVAILABLE'){
        token='';
        form.reset();
        form.replaceChildren(h('p',{role:'alert'},msg(error)),loginLink(),button('كيفية طلب رابط جديد',openRecovery,'btn secondary'));
      }else if(error instanceof TypeError || error.name==='AbortError' || error.status>=500){
        status.replaceChildren('تعذر تأكيد حفظ كلمة المرور. عند عودة الاتصال جرّب تسجيل الدخول بكلمة المرور الجديدة. إذا تعذر الدخول، أعد المحاولة من هذه الصفحة أو اطلب رابطًا جديدًا. ',loginLink());
      }else{
        status.textContent=msg(error);
      }
    }
    finally{submit.disabled=false;}
  });
  main.append(form);
}
