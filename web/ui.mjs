export function h(tag,attrs={},...children){const e=document.createElement(tag);for(const[k,v]of Object.entries(attrs||{})){if(v===undefined||v===null||v===false)continue;if(k==='class')e.className=v;else if(k==='text')e.textContent=v;else if(k==='checked')e.checked=!!v;else if(k==='value')e.value=v;else if(k.startsWith('on'))e.addEventListener(k.slice(2).toLowerCase(),v);else e.setAttribute(k,v===true?'':String(v));}for(const child of children.flat(Infinity)){if(child!==undefined&&child!==null&&child!==false)e.append(child instanceof Node?child:document.createTextNode(String(child)));}return e;}
export const $=s=>document.querySelector(s);
export const root=document.getElementById('app');
let csrf='', activityListeners;
export function setCSRF(token, idleSeconds){
  if(csrf===token && activityListeners)return;
  activityListeners?.abort();
  activityListeners=null;
  csrf=token||'';
  if(!csrf || !idleSeconds)return;
  // Public event, display and scanner interactions never renew a staff cookie.
  const path=location.pathname;
  if(!['/admin','/account','/certificates'].includes(path) && !path.startsWith('/admin/') && !path.startsWith('/account/'))return;
  const controller=new AbortController();
  activityListeners=controller;
  let nextReport=0;
  const record=event=>{
    if(!event.isTrusted || document.hidden || performance.now()<nextReport)return;
    nextReport=performance.now()+Math.min(5000,idleSeconds*100);
    api('/api/auth/activity',{}).catch(error=>{
      if(error.status===401 && activityListeners===controller)setCSRF('');
    });
  };
  for(const type of ['pointerdown','keydown','wheel','input']){
    document.addEventListener(type,record,{passive:true,capture:true,signal:controller.signal});
  }
}
export async function api(path,body,method=body===undefined?'GET':'POST'){const ctl=new AbortController();const timer=setTimeout(()=>ctl.abort(),12000);try{const r=await fetch(path,{method,credentials:'same-origin',cache:'no-store',signal:ctl.signal,headers:{...(body!==undefined?{'Content-Type':'application/json'}:{}),...(csrf?{'X-CSRF':csrf}:{})},body:body===undefined?undefined:JSON.stringify(body)});let x;try{x=await r.json();}catch{x={detail:'SERVER_RESPONSE_INVALID'};}if(!r.ok){const e=new Error(typeof x.detail==='string'?x.detail:JSON.stringify(x.detail));e.status=r.status;throw e;}return x;}finally{clearTimeout(timer);}}
const messages={TENANT_AUDIT_EXPORT_TOO_LARGE:'حجم التصدير أكبر من الحد المتاح. ضيّق مرشحات النشاط أو المنفّذ ثم أعد المحاولة؛ لم يتم تنزيل ملف جزئي.',TENANT_SUSPENDED:'المساحة معلقة مؤقتًا. يمكن قراءة البيانات؛ يلزم إعادة تفعيلها للكتابة.',TENANT_STATE_INVALID:'اختر حالة صحيحة للمساحة.',TENANT_STATE_REVISION_CONFLICT:'تغيرت حالة المساحة. حدّثها قبل إعادة المحاولة.',TENANT_NOT_FOUND:'هذه المساحة غير متاحة لحسابك.',TENANT_OWNER_REQUIRED:'هذا الإجراء متاح لمالك المساحة.',TENANT_CREATION_CONFLICT:'أُرسل طلب الإنشاء ببيانات مختلفة. حدّث الصفحة ثم أعد المحاولة.',TENANT_INVITATION_UNAVAILABLE:'الدعوة غير متاحة أو انتهت صلاحيتها. اطلب رابطًا جديدًا من مالك المساحة.',TENANT_MEMBER_NOT_FOUND:'لم يعد العضو في هذه المساحة.',TENANT_OWNER_CANNOT_LEAVE:'يجب أن يبقى مالك المساحة عضوًا فيها.',RECOVERY_UNAVAILABLE:'رابط الاستعادة غير صالح أو منتهٍ. راجع المسؤول.',RECOVERY_IDENTITY_CHECK_REQUIRED:'تحقق من هوية صاحب الحساب قبل إصدار الرابط.',ACCOUNT_INVITATION_EXPIRED:'انتهت صلاحية دعوة طلب الحساب. اطلب رابطًا جديدًا من المشرف.',ACCOUNT_REQUESTS_PAUSED:'استقبال طلبات الحسابات متوقف مؤقتًا. يمكنك متابعة طلب سابق أو التواصل مع المسؤول.',ACCOUNT_REQUEST_SUPERVISOR_UNAVAILABLE:'لا يوجد مشرف مستقل متاح لهذا الطلب. اطلب من صاحب الحساب تقديم طلبه أو راجع مسؤول المنصة.',ACCOUNT_REQUEST_PENDING:'يوجد طلب معلق لهذه الهوية في النطاق نفسه. تابع الطلب السابق.',ACCOUNT_REQUEST_SELF_REVIEW:'لا يمكنك اعتماد طلبك بنفسك؛ يلزم المشرف المستقل المعيّن.',ACCOUNT_REQUEST_NOT_FOUND:'الطلب غير متاح لهذا الرابط أو الحساب.',ACCOUNT_SETUP_UNAVAILABLE:'رابط تعيين كلمة المرور منتهي أو سبق استخدامه. راجع المشرف.',LEGACY_REQUEST_REQUIRES_RESUBMISSION:'هذا الطلب قديم وغير مرتبط بدورة الحسابات الجديدة. يلزم إعادة تقديمه.',ACCOUNT_ALREADY_EXISTS:'هذا البريد مرتبط بحساب؛ اطلب ربطه بالجهة.',EXISTING_ACCOUNT_ROLE_CONFLICT:'يلزم حساب مستقل لهذا الدور. لا يغير الطلب دور حساب قائم.',CONTACT_IDENTITIES_CONFLICT:'الهاتف والبريد مرتبطان بحسابين مختلفين؛ راجع بيانات العضو.',CANNOT_SUSPEND_SELF:'لا يمكنك إيقاف حسابك من هذه الشاشة.',USER_STATUS_INVALID:'اختر حالة حساب صحيحة.',PHONE_REQUIRED:'أدخل رقم الهاتف.',PHONE_ALREADY_REGISTERED:'يوجد حساب بهذا الرقم. سجّل الدخول أو راجع المسؤول لاستعادته.',PHONE_CHANGE_REQUIRES_SUPPORT:'الحساب مرتبط برقم آخر؛ راجع مسؤول المنصة لتغييره.',RECOVERY_REQUIRES_ADMIN:'استعادة كلمة المرور تتم من مسؤول المنصة أو الجهة.',ACCOUNT_SUSPENDED:'الحساب موقوف؛ راجع المسؤول.',USE_CURRENT_PASSWORD_CHANGE:'استخدم تغيير كلمة مرورك من إعدادات حسابك.',REQUEST_ALREADY_REVIEWED:'سبق اعتماد هذا الطلب أو رفضه؛ لم تُكرر العملية.',PASSWORD_CONFIRMATION_MISMATCH:'تأكيد كلمة المرور غير مطابق.',PASSWORD_MUST_DIFFER:'اختر كلمة مرور مختلفة عن الحالية.',RECOVERY_NOT_AVAILABLE:'تعذر استعادة الحساب بهذه البيانات. راجع مسؤول الجهة.',RATE_LIMIT:'محاولات كثيرة؛ انتظر دقيقة ثم أعد المحاولة.',EMAIL_EXISTS:'يوجد حساب بهذا البريد؛ استخدم تسجيل الدخول أو الاستعادة.',PASSWORD_CHANGE_REQUIRED:'غيّر كلمة المرور المؤقتة أولًا.',CODE_INVALID:'استخدم رمزًا ثابتًا من أحرف وأرقام إنجليزية فقط.',COLOR_INVALID:'اختر لونًا بصيغة صحيحة.',TEXT_LENGTH:'أكمل الحقول المطلوبة ضمن الطول المسموح.',DUPLICATE_CODE:'يوجد رمز مكرر. استخدم رمزًا مختلفًا لكل مادة.',QUESTION_TYPE_INVALID:'نوع السؤال غير مدعوم في هذه النسخة.',MATRIX_ROWS_REQUIRED:'أدخل صفوف المصفوفة دون تكرار.',OPTIONS_NOT_APPLICABLE:'هذا النوع لا يحتاج خيارات؛ أفرغ حقل الخيارات.',RANGE_INVALID:'يجب أن تكون أقل قيمة أصغر من أعلى قيمة.',TIMEZONE_REQUIRED:'استخدم تاريخًا يتضمن المنطقة الزمنية.',HTTPS_URL_REQUIRED:'أدخل رابط HTTPS أو مسار وسائط صحيحًا.',DATE_RANGE:'وقت النهاية يجب أن يكون بعد البداية.',ANSWER_REQUIRED:'أكمل السؤال المطلوب',NO_RECORDS:'الملف لا يحتوي سجلات قابلة للاستيراد.',SLUG_EXISTS:'هذا الرمز مستخدم في رابط آخر.',FORBIDDEN_ROLE:'هذه العملية غير متاحة لدورك.',LOGIN_REQUIRED:'يلزم تسجيل الدخول.',INVALID_CREDENTIALS:'بيانات الدخول غير صحيحة.',FORBIDDEN_SCOPE:'ليس لديك صلاحية لهذه الجهة.',POLL_CLOSED:'أُغلق التصويت. لم يُحتسب الطلب.',ALREADY_VOTED_OR_RECORDED:'سبق تسجيل التصويت لهذه الجلسة/الهوية المتصفحية.',OPTIONS_REQUIRED:'أضف خيارين على الأقل.',DRAFT_CHANGED_REFRESH_REQUIRED:'عُدلت المسودة في جلسة أخرى. أعد تحميلها قبل الحفظ.',DRAFT_CHANGED_REPREVIEW_REQUIRED:'تغيرت المسودة. أعد معاينة الاستيراد.',PASSWORD_12_TO_256_CHARACTERS:'كلمة المرور يجب أن تكون بين 12 و256 حرفًا.',CONTACT_CONSENT_REQUIRED:'يلزم قبول مشاركة بيانات التواصل.',TIME_INVALID:'أدخل وقتًا صحيحًا.',DATE_INVALID:'أدخل تاريخًا صحيحًا.',DATETIME_INVALID:'أدخل تاريخًا ووقتًا صحيحين.',SURVEY_NOT_DEFINED:'اختر استبيانًا موجودًا أولًا.',SURVEY_ID_INVALID:'رمز الاستبيان غير صحيح أو مكرر.',SURVEYS_INVALID:'بيانات الاستبيانات غير صحيحة.',EMAIL_INVALID:'أدخل بريدًا إلكترونيًا صحيحًا.',PHONE_INVALID:'أدخل رقم هاتف صحيحًا.'};
export function msg(e){if(e?.name==='AbortError')return 'انتهت مهلة الاتصال. تحقق من الشبكة قبل إعادة المحاولة.';if(['Failed to fetch','Load failed','NetworkError when attempting to fetch resource.'].includes(e?.message))return 'تعذر الاتصال بالخادم. التسجيل والتحقق وتغيير كلمة المرور تحتاج اتصالًا؛ لم تُحفظ العملية للتنفيذ دون اتصال.';return messages[e?.message||e]||e?.message||String(e);}
export function toast(t,error=false){const el=h('div',{class:'toast'+(error?' error':'')},t);$('#toasts').append(el);setTimeout(()=>el.remove(),7000);}
export function button(t,fn,cls='btn'){return h('button',{type:'button',class:cls,onclick:async ev=>{const b=ev.currentTarget;try{b.disabled=true;await fn(ev);}catch(e){toast(msg(e),true);}finally{b.disabled=false;}}},t);}
export function field(label,type='text',value='',attrs={}){const input=h(type==='textarea'?'textarea':'input',{type:type==='textarea'?undefined:type,value: value??'','aria-label':label,...attrs});const node=h('label',{class:'field'},h('span',{},label),input);return {node,input};}
export function selectField(label,options,value){const el=h('select',{'aria-label':label});for(const o of options){const pair=Array.isArray(o)?o:[o,o];el.append(h('option',{value:pair[0]},pair[1]));}el.value=value??'';return{node:h('label',{class:'field'},h('span',{},label),el),input:el};}
export function check(label,value=false){const el=h('input',{type:'checkbox',checked:value});return{node:h('label',{class:'check'},el,label),input:el};}
export function modal(title,body,wide=false){const invoker=document.activeElement,id='dialog-'+newRequestKey();const d=h('dialog',{class:wide?'modal wide':'modal','aria-labelledby':id},h('header',{},h('h2',{id},title),button('×',()=>d.close(),'icon-btn')),body);document.body.append(d);d.addEventListener('close',()=>{d.remove();if(invoker?.isConnected)invoker.focus({preventScroll:true});});d.showModal();return d;}
export function download(name,data,type='application/json'){const a=h('a',{href:URL.createObjectURL(new Blob([data],{type})),download:name});a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);}
export const labels={participant:'المشاركون',sponsor:'الرعاة',session:'البرنامج والأحداث',place:'الأماكن والمخططات',fact:'الحقائق والإحصائيات',service:'الخدمات',question:'الأسئلة والاستبيانات',poll:'التصويت',offer:'العروض',ad:'الإعلانات',media:'مكتبة العرض',contact:'التواصل',news:'المستجدات'};
export const types={single_choice:'اختيار واحد',multiple_choice:'اختيارات متعددة',image_choice:'اختيار بالصور',yes_no:'نعم / لا',short_text:'نص قصير',long_text:'نص طويل',number:'رقم',rating:'تقييم رقمي',nps:'مؤشر التوصية NPS',slider:'شريط تدريجي',ranking:'ترتيب الخيارات',matrix:'مصفوفة تقييم',emoji:'تقييم تعبيري',date:'تاريخ',time:'وقت',datetime:'تاريخ ووقت',email:'بريد إلكتروني',phone:'رقم هاتف',url:'رابط',consent:'موافقة',allocation:'توزيع 100 نقطة',quiz:'اختبار / إجابة صحيحة'};
export function media(r,cls='record-media'){if(!r.media)return null;return r.media_type==='video'?h('video',{class:cls,src:r.media,controls:true,muted:true,preload:'metadata',playsinline:true}):h('img',{class:cls,src:r.media,alt:r.title||'',loading:'lazy',onerror:e=>{e.currentTarget.hidden=true;}});}
export function brand(title='إيفنتنا',mark='E',href='/'){return h('a',{href,class:'brand'},h('span',{class:'brandmark'},mark||'E'),h('span',{},title));}

export function isoToLocalInput(v){if(!v)return'';const d=new Date(v);if(Number.isNaN(d.getTime()))return String(v).slice(0,16);const z=n=>String(n).padStart(2,'0');return `${d.getFullYear()}-${z(d.getMonth()+1)}-${z(d.getDate())}T${z(d.getHours())}:${z(d.getMinutes())}`;}
export function localInputToISO(v){if(!v)return'';const d=new Date(v);if(Number.isNaN(d.getTime()))throw new Error('DATETIME_INVALID');return d.toISOString();}

export function newRequestKey(){const bytes=new Uint8Array(24);crypto.getRandomValues(bytes);return Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');}

export async function apiFile(path,body,json=false,method='POST',options={}){
 const ctl=new AbortController(),timer=setTimeout(()=>ctl.abort(),35000),abort=()=>ctl.abort();
 if(options.signal?.aborted)ctl.abort();else options.signal?.addEventListener('abort',abort,{once:true});
 try{
  const r=await fetch(path,{method,credentials:'same-origin',cache:'no-store',signal:ctl.signal,headers:{...(csrf?{'X-CSRF':csrf}:{}),...(json?{'Content-Type':'application/json'}:{'Content-Type':'application/octet-stream'})},body:json?JSON.stringify(body):body});
  if(!r.ok){let x;try{x=await r.json();}catch{x={detail:'SERVER_RESPONSE_INVALID'};}const e=new Error(typeof x.detail==='string'?x.detail:'CERTIFICATE_INPUT_INVALID');e.status=r.status;throw e;}
  return r;
 }finally{clearTimeout(timer);options.signal?.removeEventListener('abort',abort);}
}

export function eventConsentNotice(config, version) {
  if (!Number.isInteger(version) || version < 1) return null;
  const sections = [['privacy','الخصوصية','ar'],['privacy_en','Privacy notice','en'],
                    ['terms_ar','شروط الاستخدام','ar'],['terms_en','Terms of use','en']].filter(([key]) => config[key]);
  if (!sections.length) return null;
  const notice = h('details', {class:'event-consent-notice'},
    h('summary', {}, 'الخصوصية وشروط الاستخدام · إصدار ' + version));
  for (const [key,label,lang] of sections) {
    notice.append(h('section', {lang,dir:lang==='ar'?'rtl':'ltr'},
      h('h3',{},label), h('p',{style:'white-space:pre-line'},config[key])));
  }
  return notice;
}
