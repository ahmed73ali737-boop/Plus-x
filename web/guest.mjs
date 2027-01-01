import {newRequestKey,h,root,api,field,selectField,check,button,toast,brand,eventConsentNotice} from './ui.mjs';
import {bundle,db,get,put,del,all,activate} from './offline.mjs';

function cleanLocalPhone(raw,countryCode='+967'){
  const digitMap={'٠':'0','١':'1','٢':'2','٣':'3','٤':'4','٥':'5','٦':'6','٧':'7','٨':'8','٩':'9','۰':'0','۱':'1','۲':'2','۳':'3','۴':'4','۵':'5','۶':'6','۷':'7','۸':'8','۹':'9'};
  const ascii=x=>String(x||'').replace(/[٠-٩۰-۹]/g,d=>digitMap[d]);
  let v=ascii(raw).trim().replace(/[\s().-]+/g,'');
  if(v.startsWith('00'))v='+'+v.slice(2);
  let digits;
  if(v.startsWith('+'))digits=v.slice(1);
  else{
    digits=v.replace(/\D/g,'').replace(/^0+/,'');
    const cc=ascii(countryCode||'+967').replace(/\D/g,'');
    if(!digits.startsWith(cc)||digits.length<cc.length+6)digits=cc+digits;
  }
  if(!/^\d{8,15}$/.test(digits))throw new Error('أدخل رقم هاتف صحيحًا مع رمز الدولة.');
  return '+'+digits;
}
async function localFingerprint(value){
  if(!crypto?.subtle)throw new Error('التخزين المحلي يحتاج متصفحًا آمنًا يدعم Web Crypto.');
  const buf=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(value));
  return [...new Uint8Array(buf)].map(x=>x.toString(16).padStart(2,'0')).join('');
}
const localPhoneFingerprint=localFingerprint;
export function deviceQueueBinding(token){return localFingerprint('gate-queue-v1:'+token);}
function newProvisionalNumber(){
  const hex=crypto.randomUUID().replace(/-/g,'').toUpperCase();
  return 'P-'+hex.slice(0,4)+'-'+hex.slice(4,8)+'-'+hex.slice(8,12)+'-'+hex.slice(12,16);
}

function newPassToken(){return crypto.randomUUID()+'.'+crypto.randomUUID();}
function localPhoneKey(slug,fingerprint){return 'phone-map:'+slug+':'+fingerprint;}
function applyTheme(page){
  const c=page.config||{};
  document.documentElement.style.setProperty('--accent',c.primary||'#176B73');
  document.documentElement.style.setProperty('--secondary',c.secondary||'#0F3D46');
  document.documentElement.style.setProperty('--theme-accent',c.accent||c.primary||'#29B8A8');
  document.documentElement.style.setProperty('--page-bg',c.background||'#F5F8FA');
  document.documentElement.style.setProperty('--surface',c.surface||'#fff');
  document.documentElement.style.setProperty('--text-color',c.text_color||'#17313B');
  document.body.dataset.template=c.template||'exhibition';
  document.body.classList.add('public-site','guest-surface');
}
function guestKey(slug,number){return slug+':'+number;}
async function dataUrl(url){
  const r=await fetch(url,{credentials:'same-origin',cache:'no-store'});if(!r.ok)throw new Error('QR_FETCH_FAILED');
  const b=await r.blob();return await new Promise((ok,no)=>{const fr=new FileReader();fr.onload=()=>ok(fr.result);fr.onerror=()=>no(fr.error);fr.readAsDataURL(b);});
}
async function cacheQr(slug,g){
  try{
    const qr='/api/public/events/'+encodeURIComponent(slug)+'/guests/'+encodeURIComponent(g.guest_number)+'/qr';
    g.qr_data_url=await dataUrl(qr);await put('guests',{...g,id:guestKey(slug,g.guest_number)});
  }catch{}
  return g;
}
// A visible pass, its event-specific phone map and the original consent
// envelope must commit together, even if the tab closes while saving.
async function guestTransaction(start){
  const connection=await db();
  return new Promise((resolve,reject)=>{
    const tx=connection.transaction(['guests','guest_outbox','guest_receipts'],'readwrite');
    let result;
    tx.oncomplete=()=>resolve(result);
    tx.onabort=()=>reject(new Error('تعذر حفظ حالة التسجيل على هذا الجهاز. أعد المحاولة.'));
    start(tx.objectStore('guests'),tx.objectStore('guest_outbox'),tx.objectStore('guest_receipts'),value=>{result=value;});
  });
}
async function applyRegistrationReceipt(slug,item,receipt){
  if(!['accepted','verification_required','rejected'].includes(receipt.status))return;
  if(receipt.status==='accepted'&&!/^G-[0-9A-F]{30}$/.test(receipt.guest_number||''))return;
  return guestTransaction((guests,outbox,receipts,done)=>{
    const request=outbox.get(item.id);
    request.onsuccess=()=>{
      const current=request.result;
      // Ignore stale or duplicate replies from another tab. A transport
      // failure or an unknown decision never consumes an unconfirmed item.
      if(current?.status!=='pending'||current.slug!==slug||current.local_id!==item.local_id||
         current.body.client_id!==receipt.client_id)return;
      const lookup=guests.get(current.local_id);
      lookup.onsuccess=()=>{
        const local=lookup.result;
        if(!local?.provisional||local.status!=='pending_sync'||local.slug!==slug||
           local.id!==guestKey(slug,local.guest_number)||local.pass_token!==current.body.pass_token)return;
        const at=new Date().toISOString();
        const summary={id:item.id,slug,status:receipt.status,at,notice_version:current.body.notice_version,
          notice_consent:current.body.notice_consent===true};
        if(receipt.status==='accepted'){
          const id=guestKey(slug,receipt.guest_number);
          const canonical={...local,id,guest_number:receipt.guest_number,pass_token:receipt.pass_token||local.pass_token||current.body.pass_token||'',
            status:'registered',synced:true,provisional:false,verification_required:false,created:receipt.created,updated_at:at};
          delete canonical.phone;
          guests.put(canonical);
          guests.put({id:current.local_id,slug,status:'reconciled',redirect_to:id,synced:true,provisional:false,updated_at:at});
          if(current.phone_key)guests.put({id:current.phone_key,kind:'phone_map',provisional_id:current.local_id,redirect_to:id,updated_at:at});
          done(canonical);
        }else if(receipt.status==='verification_required'){
          guests.put({id:current.local_id,slug,guest_number:local.guest_number,status:'verification_required',
            verification_required:true,synced:true,provisional:false,updated_at:at});
          done(true);
        }else{
          // A definite rejection is terminal. No QR or personal fields are
          // retained. A visitor can start a new, explicitly consented request.
          guests.put({id:current.local_id,slug,guest_number:local.guest_number,status:'rejected',
            provisional:true,updated_at:at});
          if(current.phone_key){
            const mapping=guests.get(current.phone_key);
            mapping.onsuccess=()=>{
              if(mapping.result?.provisional_id===local.id)guests.delete(current.phone_key);
            };
          }
          done(true);
        }
        receipts.put(summary);
        outbox.delete(current.id);
      };
    };
  });
}
async function syncGuestRegistrations(slug){
  if(!navigator.onLine)return{synced:0};
  const pending=(await all('guest_outbox')).filter(x=>x.slug===slug&&x.status==='pending').slice(0,100);
  if(!pending.length)return{synced:0};
  let synced=0;
  try{
    const out=await api('/api/public/events/'+encodeURIComponent(slug)+'/guests/sync',{items:pending.map(x=>x.body)});
    for(const receipt of out.receipts||[]){
      const item=pending.find(x=>x.body.client_id===receipt.client_id);if(!item)continue;
      const saved=await applyRegistrationReceipt(slug,item,receipt);
      if(saved?.guest_number)await cacheQr(slug,saved);
      if(saved)synced++;
    }
  }catch{/* Keep unconfirmed envelopes unchanged for reconnect. */}
  return{synced};
}
async function registerGuestOfflineFirst(slug,values){
  const phone=cleanLocalPhone(values.phone,values.country_code);
  const phoneKey=localPhoneKey(slug,await localPhoneFingerprint(phone));
  const local=await guestTransaction((guests,outbox,receipts,done)=>{
    const create=()=>{
      const guest_number=newProvisionalNumber(),id=guestKey(slug,guest_number);
      const pass_token=newPassToken(),client_id=crypto.randomUUID(),updated_at=new Date().toISOString();
      const record={id,slug,guest_number,pass_token,name:values.name,job_title:values.job_title,
        organization:values.organization,status:'pending_sync',synced:false,provisional:true,updated_at};
      guests.add(record);
      guests.put({id:phoneKey,kind:'phone_map',provisional_id:id,redirect_to:null,updated_at});
      outbox.add({id:client_id,slug,local_id:id,phone_key:phoneKey,status:'pending',body:{
        client_id,phone,country_code:values.country_code,name:values.name,job_title:values.job_title,
        organization:values.organization,pass_token,consent:true,notice_version:values.notice_version,
        ...(values.notice_consent===true?{notice_consent:true}:{})}});
      done(record);
    };
    const mapping=guests.get(phoneKey);
    mapping.onsuccess=()=>{
      const id=mapping.result?.redirect_to||mapping.result?.provisional_id;
      if(!id){create();return;}
      const previous=guests.get(id);
      previous.onsuccess=()=>{
        const existing=previous.result;
        if(existing?.slug===slug&&existing.status!=='rejected'&&
           (existing.provisional||existing.verification_required||parseGuestNumber(existing.guest_number))){
          // Reopening cannot change the profile shown for an in-flight consent.
          done(existing);
        }else create();
      };
    };
  });
  if(!local.provisional)return local;
  await syncGuestRegistrations(slug);
  const reconciled=await get('guests',local.id);
  if(reconciled?.redirect_to){const canonical=await get('guests',reconciled.redirect_to);if(canonical)return canonical;}
  return reconciled||local;
}
function guestHeader(page,slug){
  const title=page.config?.title||'إيفنتنا';const mark=title.trim().slice(0,1).toUpperCase()||'E';
  return h('header',{class:'topbar site-topbar'},h('div',{class:'topbar-inner'},brand(title,mark,'/e/'+slug),h('nav',{class:'toplinks'},h('a',{href:'/e/'+slug},'الفعالية'),h('a',{href:'/e/'+slug+'/guest'},'بطاقة الزائر'),h('a',{href:'/e/'+slug+'/scan'},'المسح')),h('span',{class:'tag'},navigator.onLine?'متصل':'دون اتصال')));
}
async function reconcileGuestPass(slug,g){
  await syncGuestRegistrations(slug);
  const cur=await get('guests',guestKey(slug,g.guest_number));
  if(cur?.redirect_to){
    const target=await get('guests',cur.redirect_to);
    if(target?.guest_number){
      location.replace('/e/'+slug+'/guest/'+encodeURIComponent(target.guest_number));
      return true;
    }
  }
  return false;
}
async function renderPass(page,slug,g){
  root.replaceChildren(guestHeader(page,slug));
  const host=h('main',{class:'guest-shell'});
  root.append(host);
  if(!g){
    host.append(h('section',{class:'guest-empty card'},h('h1',{},'تعذر العثور على بطاقة الزائر'),h('p',{class:'muted'},'سجّل برقم هاتفك أو جهّز هذه البطاقة على الجهاز قبل العمل دون اتصال.'),h('a',{class:'btn',href:'/e/'+slug+'/guest'},'إنشاء / استرجاع البطاقة')));
    return;
  }
  if(g.status==='rejected'){
    host.append(h('section',{class:'guest-empty card'},h('h1',{},'لم يُقبل طلب التسجيل'),
      h('p',{class:'notice'},'لن يُعاد إرسال هذا الطلب. راجع بياناتك والإشعار المنشور للفعالية قبل تقديم طلب جديد.'),
      h('a',{class:'btn',href:'/e/'+slug+'/guest'},'مراجعة البيانات والموافقة من جديد')));
    return;
  }
  if(g.verification_required||g.status==='verification_required'){
    host.append(h('section',{class:'guest-empty card guest-verification-required'},
      h('span',{class:'eyebrow'},'GUEST PASS · PROTECTED'),
      h('h1',{},'البطاقة موجودة بالفعل'),
      h('p',{class:'lead'},'هذا الهاتف مسجل في الفعالية، لكن هذا الجهاز لا يملك إثبات البطاقة السابقة. لن نعرض QR أو رقم الزائر اعتمادًا على معرفة رقم الهاتف فقط.'),
      h('p',{class:'notice'},'افتح البطاقة من الجهاز الذي أنشأها أول مرة، أو راجع الاستقبال/المنظم للتحقق واستعادة البطاقة.'),
      h('div',{class:'actions'},h('a',{class:'btn secondary',href:'/e/'+slug},'العودة إلى الفعالية'),h('a',{class:'btn',href:'/e/'+slug+'/guest'},'محاولة رقم آخر'))
    ));
    return;
  }
  if(!g.provisional&&(!parseGuestNumber(g.guest_number)||!['registered','active'].includes(g.status||'registered'))){
    host.append(h('section',{class:'guest-empty card'},h('h1',{},'البطاقة غير صالحة للدخول'),h('p',{class:'notice'},'أُلغيت البطاقة أو استُبدلت بنسخة جديدة. راجع المنظم لاستلام البطاقة المعتمدة.')));return;
  }
  if(navigator.onLine&&!g.qr_data_url&&!g.provisional)g=await cacheQr(slug,g);
  if(g.provisional){
    const reconcileAndRender=async()=>{if(await reconcileGuestPass(slug,g))return;const latest=await get('guests',guestKey(slug,g.guest_number));if(latest?.verification_required||['verification_required','rejected'].includes(latest?.status))await renderPass(page,slug,latest);};
    window.addEventListener('online',reconcileAndRender,{once:true});
    if(navigator.onLine){await reconcileAndRender();if(!document.body.contains(host))return;}
  }
  host.append(h('section',{class:'guest-pass-wrap'},
    h('div',{class:'guest-pass'},
      h('div',{class:'guest-pass-glow'}),
      h('div',{class:'guest-pass-head'},h('div',{},h('span',{class:'eyebrow'},'EVENTNA GUEST PASS'),h('h1',{},g.name||'زائر')),h('span',{class:'live-pill'},g.synced?'مسجّلة بالخادم':'محفوظة محليًا')),
      h('p',{class:'guest-event'},page.config.title),
      g.provisional?h('p',{class:'notice'},'بقي طلب التسجيل الأصلي محفوظًا لهذه الفعالية. إعادة فتح البطاقة لا تعدّل بيانات الطلب أو موافقته.'):null,
      h('div',{class:'guest-number'},h('span',{},g.provisional?'رقم محلي مؤقت':'رقم الزائر'),h('strong',{},g.guest_number)),
      g.qr_data_url?h('img',{src:g.qr_data_url,alt:'QR '+g.guest_number,class:'guest-qr'}):h('div',{class:'qr-pending'},h('strong',{},g.provisional?'بانتظار خادم الفعالية لإنشاء QR النهائي':'QR ينتظر المزامنة'),h('small',{},g.provisional?'هذا الرقم المحلي لا يكشف هاتفك ولا يُستخدم كبطاقة دخول نهائية. عند الاتصال بخادم الفعالية سيستبدل برقم QR آمن.':'عند الوصول لخادم الفعالية سيظهر QR تلقائيًا.')),
      h('div',{class:'guest-meta'},g.organization?h('span',{},g.organization):null,g.job_title?h('span',{},g.job_title):null),
      h('div',{class:'guest-pass-actions'},h('a',{class:'btn secondary',href:'/e/'+slug},'موقع الفعالية'),g.provisional?null:button('طباعة البطاقة',()=>window.print(),'btn secondary'),button('تحديث البطاقة',async()=>{if(await reconcileGuestPass(slug,g))return;const latest=await get('guests',guestKey(slug,g.guest_number));if(latest?.verification_required||['verification_required','rejected'].includes(latest?.status)){await renderPass(page,slug,latest);return;}location.reload();},'btn'))
    ),
    h('aside',{class:'guest-help'},h('h2',{},'كيف تستخدمها؟'),h('ol',{},h('li',{},'احتفظ بهذه البطاقة على هاتفك.'),h('li',{},'عند البوابة اعرض QR أو رقم الزائر.'),h('li',{},'يحتاج الدخول بالدعوة أو لعدد محدد من المرافقين اتصال البوابة بخادم الفعالية. ويمكن تجهيز سجل محلي للفعاليات التي تسمح سياستها بذلك.')),h('p',{class:'notice'},'رقم الهاتف هو مفتاح منع التكرار. لا نضع رقم الهاتف داخل QR، ولكل فعالية بطاقة مستقلة.'),guestDraftPanel(page))
  ));
  if(!g.provisional&&g.pass_token)host.append(linkPanel(slug,g));
}

function lossReference(){
  const output=h('div',{role:'status',style:'overflow-wrap:anywhere'});
  const issue=button('إنشاء مرجع محلي للبلاغ',()=>{
    if(output.childElementCount)return;
    const bytes=crypto.getRandomValues(new Uint8Array(8));
    const digits=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('').toUpperCase();
    const check=String(bytes.reduce((n,b)=>(n*256+b)%97,0)).padStart(2,'0');
    const reference='GL1-'+digits.match(/.{4}/g).join('-')+'-'+check;
    output.append(h('bdi',{dir:'ltr'},reference),
      h('p',{},'احتفظ بهذا المرجع وقدمه للاستقبال. لم يُرسل طلب بعد. لن يُحفظ المرجع عند مغادرة الصفحة.'),
      button('إخفاء مرجع البلاغ',()=>output.replaceChildren(),'btn secondary'));
  },'btn secondary');
  const box=h('details',{class:'card'},h('summary',{},'فقدت البطاقتين ولا أملك رمز السحب'),
    h('p',{},'يمكن لمالك المساحة فتح طلب مراجعة بهذا المرجع. لا يثبت هويتك ولا يفتح البطاقة أو يسحب الربط. لا تشارك رموز البطاقات أو كلمات المرور.'),
    issue,output);
  box.addEventListener('toggle',()=>{if(!box.open)output.replaceChildren();});
  return box;
}

function withdrawWithCode(){
  const code=field('رمز السحب المحفوظ','password','',{autocomplete:'off',maxlength:69,dir:'ltr'});
  const note=h('p',{role:'status'});
  const send=button('تنفيذ سحب الربط',async()=>{
    const value=code.input.value.trim();
    if(!/^PXW1-[a-f0-9]{64}$/.test(value)){note.textContent='تحقق من صيغة رمز السحب.';return;}
    if(!window.confirm('هل تريد إنهاء الموافقة المرتبطة بهذا الرمز؟'))return;
    send.disabled=code.input.disabled=true;
    try{
      await api('/api/public/guests/link-withdrawal',{confirm_withdraw:true,code:value});
      code.input.value='';
      note.textContent='عولج الطلب دون كشف حالة الربط. يسري السحب فقط إذا كان الرمز صالحًا للموافقة الحالية.';
    }catch{note.textContent='تعذر تأكيد الطلب. أعد المحاولة عند توفر الاتصال.';}
    finally{send.disabled=code.input.disabled=false;}
  },'btn secondary');
  const box=h('details',{class:'card'},h('summary',{},'سحب الربط بعد فقد البطاقتين'),
    h('p',{},'استخدم الرمز الصادر قبل الفقد. لا يفتح الرمز أي بطاقة ولا يسجّلك في فعالية.'),code.node,send,note);
  box.addEventListener('toggle',()=>{if(!box.open)code.input.value='';});
  return box;
}

function linkPanel(slug,guest){
  const other=field('رمز الفعالية الأخرى','text','',{maxlength:160});
  const number=field('رقم بطاقتك الأخرى','text','',{maxlength:32});
  const confirm=check('أوافق على ربط البطاقتين لسجلي الشخصي فقط دون مشاركة الملف أو تغيير صلاحية الدخول.');
  const note=h('p',{role:'status'});
  const duration=selectField('مدة موافقة الربط',[['','حتى السحب'],['1','يوم واحد'],['7','7 أيام'],['30','30 يومًا'],['90','90 يومًا']],'');
  duration.input.addEventListener('change',()=>{confirm.input.checked=false;});
  let revision=null, consentScope=null, generation=0, sweepKey=newRequestKey();
  const sweep=button('سحب جميع روابط هذه البطاقة',async()=>{
    if(!window.confirm('سحب موافقات الربط الحالية لهذه البطاقة مع الفعاليات الأخرى؟ لن تتغير صلاحية الدخول أو الروابط بين البطاقات الأخرى.'))return;
    reset();
    const turn=generation;
    try{
      await api('/api/public/events/'+encodeURIComponent(slug)+'/guests/withdraw-links',{
        number:guest.guest_number,proof:guest.pass_token,request_key:sweepKey,confirm_withdraw_all:true});
      sweepKey=newRequestKey();
      if(turn===generation)note.textContent='عولج طلب سحب روابط البطاقة دون عرض أي فعالية أخرى.';
    }catch{if(turn===generation)note.textContent='تعذّر تأكيد السحب. أعد المحاولة بالبطاقة نفسها.';}
  },'btn secondary');
  const inspect=button('مراجعة حالة الربط',()=>send('status'));
  const grant=button('تأكيد الربط',()=>send('grant'));
  const codeBox=h('div',{}),history=h('div',{});
  const review=button('سجل الموافقات والسحب',()=>send('history'),'btn secondary');
  const issue=button('إصدار رمز للسحب عند الفقد',async()=>{
    if(!window.confirm('إصدار رمز لسحب هذه الموافقة فقط؟ سيُلغى الرمز السابق. احفظ الرمز الجديد في مكان خاص.'))return;
    issue.disabled=true;
    try{await send('issue_withdrawal');}finally{issue.disabled=false;}
  },'btn secondary');
  let codeVersion=null;
  const codeNote=h('p',{class:'small'});
  const cancelCode=button('إبطال رمز السحب فقط',async()=>{
    if(!codeVersion||!window.confirm('إبطال الرمز الحالي مع الإبقاء على الربط؟ ستحتاج إلى البطاقتين لإصدار رمز جديد.'))return;
    cancelCode.disabled=true;
    try{await send('cancel_withdrawal_code');}finally{cancelCode.disabled=false;}
  },'btn secondary');
  function showCodeState(receipt){
    codeVersion=receipt?.version||null;
    cancelCode.hidden=!codeVersion;
    codeNote.textContent=codeVersion?'يتوفر رمز سحب منذ '+new Date(receipt.issued_at).toLocaleString('ar-YE')
      :receipt===null?'لا يوجد رمز سحب فعّال لهذه الموافقة.':'';
  }
  const lost=button('سحب الربط عند فقد البطاقة الأخرى',()=>{
    const known=Boolean(number.input.value.trim());
    if(window.confirm(known?'تأكيد سحب الربط للرقم المدخل دون عرض بيانات البطاقة الأخرى؟':
        'سحب موافقة الربط مع الفعالية المحددة حتى دون رقم البطاقة المفقودة؟'))send(known?'withdraw_only':'withdraw_event');
  },'btn secondary');
  const withdraw=button('سحب الموافقة',()=>send('withdraw'),'btn secondary');
  function reset(){
    generation++;revision=null;consentScope=null;confirm.input.checked=false;note.textContent='';
    codeBox.replaceChildren();
    history.replaceChildren();
    showCodeState();
    duration.node.hidden=review.hidden=grant.hidden=withdraw.hidden=issue.hidden=true;
  }
  async function send(action,before=null){
    const peer=other.input.value.trim(),pass=number.input.value.trim().toUpperCase();
    if(!peer||peer===slug||(action!=='withdraw_event'&&!parseGuestNumber(pass))){note.textContent='تحقق من الفعالية ورقم البطاقة.';return;}
    if(action==='grant'&&!confirm.input.checked){note.textContent='الموافقة المستقلة مطلوبة.';return;}
    const turn=++generation;
    if(!before)history.replaceChildren();
    codeBox.replaceChildren();
    try{
      if(action==='withdraw_only'||action==='withdraw_event'){
        await api('/api/public/events/'+encodeURIComponent(slug)+'/guests/link-choice',{
          action,other_event:peer,purpose:'self_history_v1',
          first:{number:guest.guest_number,proof:guest.pass_token},...(action==='withdraw_only'?{second:{number:pass}}:{})});
        if(turn!==generation)return;
        reset();note.textContent='تمت معالجة الطلب. يُسحب الربط إذا كانت البطاقتان متطابقتين مع موافقة نشطة.';return;
      }
      const local=await get('guests',guestKey(peer,pass));
      if(turn!==generation)return;
      if(!local?.pass_token||local.provisional||local.verification_required)throw Error();
      const result=await api('/api/public/events/'+encodeURIComponent(slug)+'/guests/link-choice',{
        ...(action==='grant'&&consentScope?{consent_scope:consentScope}:{}),
        ...(action==='grant'&&duration.input.value?{valid_days:Number(duration.input.value)}:{}),
        action,revision,...(before?{before}:{}),other_event:peer,purpose:'self_history_v1',...(action==='issue_withdrawal'?{confirm_replace:true}
          :action==='cancel_withdrawal_code'?{confirm_cancel:true,code_version:codeVersion}:{consent:action==='grant'}),
        first:{number:guest.guest_number,proof:guest.pass_token},second:{number:pass,proof:local.pass_token}});
      if(turn!==generation)return;
      revision=result.revision;confirm.input.checked=false;
      if('linked' in result)consentScope=result.consent_scope||null;
      if(action==='grant'&&result.linked)sweepKey=newRequestKey();
      if(action==='history'){
        history.querySelector('button')?.remove();
        if(!result.items.length)history.append(h('p',{},'لا توجد موافقات سابقة لهاتين البطاقتين.'));
        for(const item of result.items)history.append(h('p',{},'الإصدار '+item.revision+' · '+
          (item.decision==='grant'?'موافقة على الربط':'سحب الربط')+' · '+new Date(item.created_at).toLocaleString('ar-YE')+
          (item.expires_at?' · موعد الانتهاء '+new Date(item.expires_at).toLocaleString('ar-YE'):'')));
        if(result.next_before)history.append(button('قرارات أقدم',()=>send('history',result.next_before),'btn secondary'));
        return;
      }
      review.hidden=false;
      showCodeState(result.linked===false?undefined:result.withdrawal_code);
      if(action==='issue_withdrawal'){
        const output=h('code',{dir:'ltr',style:'overflow-wrap:anywhere'},result.code);
        codeBox.append(h('p',{},'احفظ الرمز الآن. يستطيع حامله سحب الربط فقط.'),output,
          button('إخفاء الرمز',()=>codeBox.replaceChildren(),'btn secondary'));
        note.textContent='صدر رمز السحب للموافقة الحالية.';
        return;
      }
      duration.node.hidden=grant.hidden=result.linked;withdraw.hidden=issue.hidden=!result.linked;
      if(!result.expired&&action==='cancel_withdrawal_code'){note.textContent='أُبطل رمز السحب وبقي الربط مفعّلًا. الإصدار '+revision;return;}
      note.textContent=(result.linked?'الربط مفعّل':result.expired?'انتهت مدة الموافقة':'لا توجد موافقة نشطة')+' · الإصدار '+revision+
        (result.expires_at?' · موعد الانتهاء '+new Date(result.expires_at).toLocaleString('ar-YE'):'');
    }catch{
      if(turn!==generation)return;
      reset();note.textContent='تعذر التحقق من البطاقتين أو تغيّر إسناد الفعالية. راجع حالة الربط من جديد.';
    }
  }
  reset();
  for(const input of [other.input,number.input])input.addEventListener('input',reset);
  const panel=h('details',{class:'card'},h('summary',{},'ربط بطاقتين بموافقة مستقلة'),other.node,number.node,
    h('p',{class:'small'},'الربط مستقل عن مسودة التسجيل. يتطلب الربط والمراجعة وجود البطاقتين على الجهاز. لسحب الربط عند فقد الرقم أدخل رمز الفعالية الأخرى واترك رقم البطاقة فارغًا.'),
    duration.node,confirm.node,inspect,grant,withdraw,lost,issue,codeBox,codeNote,cancelCode,note,review,history,
    h('p',{class:'small'},'إذا نسيت أسماء الفعاليات، يمكنك سحب كل روابط هذه البطاقة في نطاقها الحالي دون إدخال رقم آخر.'),sweep);
  panel.addEventListener('toggle',()=>{if(!panel.open)reset();});
  window.addEventListener('pagehide',reset,{once:true});
  return panel;
}
// An optional form draft, never a guest credential, consent receipt or identity lookup.
// Scope to this deployment's asset directory even under a shared-origin mount.
const draftFields={name:['الاسم',160],organization:['الجهة',200],job_title:['المسمى الوظيفي',160]};
const draftDurations=[5,15,60];
function guestDraftKey(){return 'px-guest-draft-v1:'+new URL('.',import.meta.url).pathname;}
function readGuestDraft(){
  const raw=sessionStorage.getItem(guestDraftKey());
  if(raw===null)return null;
  try{
    const {values,saved,minutes}=JSON.parse(raw),age=Date.now()-saved;
    const valid=Number.isSafeInteger(saved)&&draftDurations.includes(minutes)&&age>=0&&age<minutes*60000&&
      values&&Object.keys(values).length>0&&Object.entries(values).every(([k,v])=>
        Object.hasOwn(draftFields,k)&&typeof v==='string'&&v.trim()&&v.length<=draftFields[k][1]&&!/[\u0000-\u001f\u007f]/.test(v));
    if(valid)return{values,expires:saved+minutes*60000};
  }catch{/* Drop unreadable drafts without disturbing registration or the offline queue. */}
  sessionStorage.removeItem(guestDraftKey());
  return null;
}
function guestDraftPanel(page,fields,resetConsent){
  const panel=h('details',{class:'guest-draft card'});
  const status=h('p',{role:'status',class:'muted small'});
  const actions=h('div',{class:'actions'});
  const scope=selectField('البيانات التي أريد حفظها',[['name','الاسم فقط'],['work','الجهة والمسمى فقط'],['all','الاسم والجهة والمسمى']],'name');
  const duration=selectField('صلاحية المسودة',draftDurations.map(n=>[String(n),n+' دقيقة']),'15');
  const options=h('div',{},scope.node,duration.node);
  const summary=h('summary');
  panel.append(summary,h('p',{class:'small'},'لجهازك الشخصي فقط. تُحفظ المسودة في جلسة المتصفح بهذا التبويب. يمكن لمن يستخدمه الاطلاع عليها. لا تشمل الهاتف أو البطاقة أو الموافقات. استخدامها لا يربط البطاقات. تُمسح عند استخدامها أو حذفها، وتنتهي صلاحيتها بعد المدة المختارة.'),options,status,actions);
  let timer;
  function render(message=''){
    clearTimeout(timer);
    actions.replaceChildren();
    panel.hidden=false;
    options.hidden=true;
    summary.textContent='مسودة لفعالية أخرى (اختياري)';
    status.textContent=message;
    let draft;
    try{draft=readGuestDraft();}
    catch{status.textContent='تعذّر الوصول إلى المسودة. يمكنك التسجيل يدويًا.';return;}
    if(draft){
      summary.textContent='لديك مسودة مؤقتة';
      status.textContent=[message,'تتضمن '+Object.keys(draft.values).map(k=>draftFields[k][0]).join('، ')+'. تنتهي '+new Date(draft.expires).toLocaleTimeString('ar')+'.'].join(' ');
      timer=setTimeout(()=>render('انتهت صلاحية المسودة.'),Math.max(1,draft.expires-Date.now()));
      if(fields){
        const review=h('div',{class:'notice'});
        const preview=button('معاينة المسودة لهذه الفعالية',()=>{
          const current=readGuestDraft();
          if(!current||current.expires!==draft.expires)return render('تغيّرت المسودة أو انتهت صلاحيتها.');
          preview.hidden=true;
          review.hidden=false;
          review.replaceChildren(
            h('p',{},'التعبئة في ',h('bdi',{},page.config.title),' ',h('bdi',{},page.slug)),
            ...Object.entries(current.values).map(([k,v])=>h('p',{},draftFields[k][0]+' — ',h('bdi',{},v))),
            h('p',{},'تُحفظ تعديلاتك الحالية وتُمسح المسودة كاملة عند التعبئة. لن يُرسل طلب حتى تؤكد التسجيل.'),
            button('تعبئة الحقول الفارغة',()=>{
              const fresh=readGuestDraft();
              if(!fresh||JSON.stringify(fresh)!==JSON.stringify(current))return render('تغيّرت المسودة أو انتهت صلاحيتها. راجع الحقول.');
              const empty=Object.entries(fresh.values).filter(([k])=>!fields[k].value.trim());
              if(!empty.length)return render('الحقول معبأة بالفعل. أفرغ ما تريد تعبئته من المسودة.');
              sessionStorage.removeItem(guestDraftKey());
              for(const [k,v] of empty)fields[k].value=v;
              resetConsent();
              render('تمت تعبئة '+empty.map(([k])=>draftFields[k][0]).join('، ')+' وحذف المسودة. راجع بياناتك ووافق لهذه الفعالية قبل الإرسال.');
            },'btn secondary'));
        },'btn secondary');
        actions.append(preview,review);
        review.hidden=true;
      }
      actions.append(button('حذف المسودة',()=>{
        sessionStorage.removeItem(guestDraftKey());
        render('حُذفت المسودة. لا تتغير التسجيلات السابقة.');
      },'btn secondary'));
    }else if(fields){
      options.hidden=false;
      actions.append(button('حفظ مسودة مؤقتة',()=>{
        const values={};
        for(const [key,input] of Object.entries(fields)){
          if(scope.input.value==='all'||(scope.input.value==='name' ? key==='name' : key!=='name')){
            if(input.value.trim())values[key]=input.value.trim();
          }
        }
        if(!Object.keys(values).length)return render('أدخل البيانات التي اخترت حفظها أولًا.');
        sessionStorage.setItem(guestDraftKey(),JSON.stringify({values,saved:Date.now(),minutes:Number(duration.input.value)}));
        render('لم تُرسل أي بيانات.');
      },'btn secondary'));
    }else if(!message)panel.hidden=true;
  }
  render();
  panel.addEventListener('toggle',()=>{if(!panel.open)render();});
  window.addEventListener('pagehide',()=>{clearTimeout(timer);actions.replaceChildren();});
  window.addEventListener('pageshow',event=>{if(event.persisted)render();});
  return panel;
}

export async function guestPage(slug,number=''){
  if(number){
    let g=await get('guests',guestKey(slug,number.toUpperCase()));
    if(g?.redirect_to){
      const target=await get('guests',g.redirect_to);
      if(target?.guest_number){location.replace('/e/'+slug+'/guest/'+encodeURIComponent(target.guest_number));return;}
    }
    // A private-event pass is an independent bearer endpoint. Do not fetch the
    // private event's public bundle merely to render its minimal pass surface.
    if(!g?.provisional&&!parseGuestNumber(number)){g=null;}
    else if(navigator.onLine&&!g?.provisional){
      try{const p=await api('/api/public/events/'+encodeURIComponent(slug)+'/guests/'+encodeURIComponent(number));g={...(g||{}),id:guestKey(slug,p.guest_number),slug,...p,guest_number:p.guest_number,synced:true};await put('guests',g);}catch(e){
        if([401,403,404,410].includes(e.status)){await del('guests',guestKey(slug,number.toUpperCase()));g=null;}
      }
    }
    const page={slug,config:{title:g?.event_title||'بطاقة الفعالية'}};applyTheme(page);document.title='بطاقة الزائر | '+page.config.title;activate();
    return renderPass(page,slug,g);
  }
  const page=await bundle(slug);applyTheme(page);document.title='بطاقة الزائر | '+page.config.title;activate();
  root.replaceChildren(guestHeader(page,slug));
  const host=h('main',{class:'guest-shell'});
  const country=field('رمز الدولة','tel','+967',{maxlength:6,inputmode:'tel',dir:'ltr'});
  const phone=field('رقم الهاتف','tel','',{required:true,autocomplete:'tel',inputmode:'tel',dir:'ltr',placeholder:'مثال: 777123456'});
  const name=field('الاسم — اختياري','text','',{autocomplete:'name',maxlength:draftFields.name[1]});
  const org=field('الجهة / الشركة — اختياري','text','',{maxlength:draftFields.organization[1]});
  const job=field('المسمى الوظيفي — اختياري','text','',{maxlength:draftFields.job_title[1]});
  const notice=eventConsentNotice(page.config,page.version);
  const consent=check('أوافق على استخدام رقم الهاتف لإنشاء هوية زائر فريدة ومنع التسجيل المكرر.');
  const noticeConsent=notice?check('اطلعت على الخصوصية وشروط الاستخدام المعروضة وأوافق عليها، الإصدار '+page.version+'.',false):null;
  const form=h('form',{class:'guest-register-card card',onsubmit:async e=>{e.preventDefault();if(!consent.input.checked){toast('الموافقة مطلوبة لإنشاء بطاقة مرتبطة بالهاتف.',true);return;}if(noticeConsent&&!noticeConsent.input.checked){toast('اقرأ النص المعروض وأقرّ موافقتك قبل التسجيل.',true);return;}const submit=e.currentTarget.querySelector('button[type=submit]');submit.disabled=true;try{const g=await registerGuestOfflineFirst(slug,{notice_version:notice?page.version:undefined,notice_consent:noticeConsent?.input.checked===true,country_code:country.input.value,phone:phone.input.value,name:name.input.value.trim(),organization:org.input.value.trim(),job_title:job.input.value.trim()});history.replaceState({},'', '/e/'+slug+'/guest/'+g.guest_number);await renderPass(page,slug,g);}catch(err){toast(err.message||String(err),true);submit.disabled=false;}}},
    h('span',{class:'eyebrow'},'ONE PHONE · ONE GUEST'),h('h1',{},'بطاقتك للفعالية'),h('p',{class:'lead'},'أدخل رقم هاتفك مرة واحدة. لن ننشئ سجلًا ثانيًا للهاتف نفسه؛ وعلى جهازك الأصلي ستفتح بطاقتك نفسها، بينما جهاز جديد يحتاج إثبات البطاقة أو مساعدة المنظم.'),
    h('div',{class:'phone-grid'},country.node,phone.node),name.node,org.node,job.node,
    guestDraftPanel(page,{name:name.input,organization:org.input,job_title:job.input},()=>{
      consent.input.checked=false;
      if(noticeConsent)noticeConsent.input.checked=false;
    }),notice,noticeConsent?.node,consent.node,
    h('p',{class:'muted small'},navigator.onLine?'سيتم التحقق من عدم التكرار وإثبات ملكية البطاقة على هذا الجهاز.':'أنت دون اتصال: سنحفظ طلبًا محليًا مؤقتًا، ولا يصدر QR نهائي إلا بعد المصالحة مع خادم الفعالية.'),
    h('button',{type:'submit',class:'btn guest-submit'},'إنشاء / فتح بطاقة الزائر'));
  host.append(form,h('section',{class:'guest-side'},h('div',{class:'guest-orbit'},h('span',{},'QR'),h('small',{},'SCAN · ENTER · ENGAGE')),h('h2',{},'الدخول أسرع. التجربة تستمر.'),h('p',{},'البطاقة تعمل مع المسح عند البوابة، وربط التفاعلات، والاستبيانات، والتصويت، والمتابعة داخل الفعالية.')));
  host.append(withdrawWithCode(),lossReference());
  root.append(host);
}
export function parseGuestNumber(value, expectedSlug){
  const raw=String(value||'').trim();
  if(/^G-[0-9A-F]{30}$/i.test(raw))return raw.toUpperCase();
  try{
    const url=new URL(raw,location.origin);
    if(!['http:','https:'].includes(url.protocol)||url.origin!==location.origin||
      url.username||url.password||url.search||url.hash)return '';
    const match=url.pathname.match(/^\/E\/([^/]+)\/guest\/(G-[0-9A-F]{30})\/?$/i);
    if(match&&(!expectedSlug||decodeURIComponent(match[1])===expectedSlug))return match[2].toUpperCase();
  }catch{}
  return '';
}
function gatePresenceKey(eventId,guestNumber){return eventId+':'+guestNumber;}
export function manifestReadiness(manifest,at=Date.now()){
  if(!manifest||typeof manifest!=='object'||!Array.isArray(manifest.guests))return{valid:false,reason:'MANIFEST_INCOMPLETE'};
  if(manifest.blocked)return{valid:false,reason:manifest.error||'DEVICE_NOT_PAIRED'};
  if(manifest.credential_version!==2)return{valid:false,reason:'MANIFEST_LEGACY'};
  if((manifest.guests||[]).some(g=>!/^G-[0-9A-F]{30}$/.test(g.guest_number||'')))return{valid:false,reason:'MANIFEST_LEGACY'};
  const limit=Number(manifest.access_control?.manifest_max_age_minutes),generated=Date.parse(manifest.generated_at||'');
  const age=(at-generated)/60000;
  if(!Number.isFinite(limit)||limit<=0||!Number.isFinite(age)||age< -5||age>limit)return{valid:false,reason:'MANIFEST_EXPIRED'};
  for(const field of ['device_valid_from','device_valid_until']){
    const raw=manifest[field];if(raw===undefined||raw===null||raw==='')continue;
    const time=Date.parse(raw);if(!Number.isFinite(time))return{valid:false,reason:'DEVICE_SHIFT_INVALID'};
    if((field==='device_valid_from'&&at<time)||(field==='device_valid_until'&&at>=time))return{valid:false,reason:'DEVICE_SHIFT_CLOSED'};
  }
  if(manifest.allowed_checkpoints!==undefined&&manifest.allowed_checkpoints!==null&&(!Array.isArray(manifest.allowed_checkpoints)||manifest.allowed_checkpoints.length===0))return{valid:false,reason:'DEVICE_CHECKPOINT_SCOPE'};
  if(!manifest.manifest_version||!manifest.access_policy_version)return{valid:false,reason:'MANIFEST_INCOMPLETE'};
  return{valid:true,age};
}
export function localManifestDecision(manifest,guest,online=navigator.onLine,checkpoint=''){
  const ready=manifestReadiness(manifest);if(!ready.valid)return{status:'invalid',reason:ready.reason};
  if(Array.isArray(manifest.allowed_checkpoints)&&checkpoint&&!manifest.allowed_checkpoints.includes(checkpoint))return{status:'invalid',reason:'DEVICE_CHECKPOINT_SCOPE'};
  if((manifest.requires_online||guest.admission_managed)&&(!online||manifest.offline))return{status:'invalid',reason:'ADMISSION_ONLINE_REQUIRED'};
  return{status:'valid'};
}
function emptyManifest(eventId,error='MANIFEST_UNAVAILABLE'){return{event_id:eventId,guests:[],blocked:true,error,offline:true,access_control:{checkpoints:[]}};}
export async function loadManifest(eventId,token){
  if(!eventId||!token)return emptyManifest(eventId,'DEVICE_NOT_PAIRED');
  try{
    const r=await fetch('/api/device/events/'+encodeURIComponent(eventId)+'/guest-manifest',{credentials:'same-origin',cache:'no-store',signal:globalThis.AbortSignal?.timeout?.(12000),headers:{'X-PulseX-Device-Token':token}});
    if(!r.ok){await del('guest_manifests',eventId);return emptyManifest(eventId,'MANIFEST_HTTP_'+r.status);}
    let data;
    try{data=await r.json();}catch{await del('guest_manifests',eventId);return emptyManifest(eventId,'MANIFEST_INCOMPLETE');}
    if(!data||data.event_id!==eventId){await del('guest_manifests',eventId);return emptyManifest(eventId,'MANIFEST_EVENT_SCOPE');}
    const cached_at=new Date().toISOString();
    const state=manifestReadiness(data);if(!state.valid){await del('guest_manifests',eventId);return emptyManifest(eventId,state.reason);}
    await put('guest_manifests',{id:eventId,data,cached_at,token});
    for(const guest of data.guests||[])await put('gate_presence',{id:gatePresenceKey(eventId,guest.guest_number),event_id:eventId,guest_number:guest.guest_number,state:guest.presence||'outside',last_direction:guest.last_direction||'',last_checkpoint:guest.last_checkpoint||'',updated_at:guest.presence_updated_at||cached_at,source:'manifest'});
    return {...data,cached_at,offline:false};
  }catch{
    const cached=await get('guest_manifests',eventId);
    if(!cached||cached.token!==token)return emptyManifest(eventId,'MANIFEST_UNAVAILABLE');
    if(cached.data?.event_id!==eventId){await del('guest_manifests',eventId);return emptyManifest(eventId,'MANIFEST_EVENT_SCOPE');}
    const state=manifestReadiness(cached.data);if(!state.valid)return emptyManifest(eventId,state.reason);
    return{...cached.data,cached_at:cached.cached_at,offline:true};
  }
}
export async function gateContext(slug,token){
  const key='gate-context:'+slug;
  if(!token)return{slug,config:{title:'بوابة الفعالية'},blocked:true,error:'DEVICE_NOT_PAIRED'};
  try{
    const r=await fetch('/api/device/events/by-slug/'+encodeURIComponent(slug)+'/gate-context',{credentials:'same-origin',cache:'no-store',signal:globalThis.AbortSignal?.timeout?.(12000),headers:{'X-PulseX-Device-Token':token}});
    if(!r.ok){const cached=await get('bundles',key);if(cached?.data?.event_id)await del('guest_manifests',cached.data.event_id);await del('bundles',key);return{slug,config:{title:'بوابة الفعالية'},blocked:true,error:'GATE_CONTEXT_HTTP_'+r.status};}
    const data=await r.json();await put('bundles',{id:key,data,token});return{id:data.event_id,slug,config:{title:data.title||'بوابة الفعالية'}};
  }catch{
    const cached=await get('bundles',key);
    if(cached?.token===token&&cached.data?.event_id)return{id:cached.data.event_id,slug,config:{title:cached.data.title||'بوابة الفعالية'}};
    return{slug,config:{title:'بوابة الفعالية'},blocked:true,error:'GATE_CONTEXT_UNAVAILABLE'};
  }
}
const checkinSyncing=new Map();
const movementTime=(a,b)=>String(a.payload?.client_time||'').localeCompare(String(b.payload?.client_time||''));
const changedSinceScan=r=>r.status==='duplicate'&&(
  (r.direction==='entry'&&r.presence==='outside')||(r.direction==='exit'&&r.presence==='inside')
);
const needsReview=r=>['already_inside','already_outside','invalid','rejected'].includes(r.status)||changedSinceScan(r);
export async function syncCheckins(eventId,token){
  const binding=token?await deviceQueueBinding(token):'';
  const scope=JSON.stringify([eventId,binding]);
  if(checkinSyncing.has(scope))return checkinSyncing.get(scope);
  const task=(async()=>{
    const pending=()=>all('checkin_outbox').then(xs=>xs.filter(x=>x.event_id===eventId&&x.status==='pending'));
    if(!token)return{synced:0,pending:(await pending()).length,error:'DEVICE_NOT_PAIRED'};
    if(!navigator.onLine)return{synced:0,pending:(await pending()).length,offline:true};
    const queued=await pending();
    const owned=queued.filter(item=>item.device_binding===binding);
    const held=queued.length-owned.length;
    // IndexedDB orders by scan UUID, not the sequence of entries and exits.
    const items=owned.sort(movementTime).slice(0,100);
    if(!items.length)return{synced:0,pending:held,held};
    try{
      const r=await fetch('/api/device/events/'+encodeURIComponent(eventId)+'/guest-checkins',{method:'POST',credentials:'same-origin',cache:'no-store',signal:globalThis.AbortSignal?.timeout?.(12000),headers:{'Content-Type':'application/json','X-PulseX-Device-Token':token},body:JSON.stringify({items:items.map(x=>x.payload)})});
      if(!r.ok){if([401,403].includes(r.status)){await del('guest_manifests',eventId);return{synced:0,pending:(await pending()).length,error:'MANIFEST_HTTP_'+r.status,authorization_failed:true};}throw new Error('CHECKIN_SYNC_'+r.status);}
      const out=await r.json(),receipts=[];let synced=0,rejected=0;
      for(const rc of out.receipts||[]){
        const item=items.find(x=>x.payload.scan_id===rc.scan_id);if(!item)continue;
        const terminal=['accepted','duplicate','already_inside','already_outside'];
        const priorReceipt=await get('checkin_receipts',item.id);
        if(priorReceipt?.status&&terminal.includes(priorReceipt.status)){await del('checkin_outbox',item.id);continue;}
        const settled=terminal.includes(rc.status);
        if(!settled&&!needsReview(rc))continue;
        if(!settled||rc.status.startsWith('already_'))rejected++;else synced++;
        const receipt={...rc,id:item.id,event_id:eventId,device_binding:binding,
          guest_number:item.payload.guest_number,checkpoint:item.payload.checkpoint,
          direction:item.payload.direction,scanned_at:item.payload.client_time,at:new Date().toISOString()};
        await put('checkin_receipts',receipt);
        receipts.push(receipt);
        if(rc.presence)await put('gate_presence',{id:gatePresenceKey(eventId,item.payload.guest_number),event_id:eventId,guest_number:item.payload.guest_number,state:rc.presence,last_direction:rc.presence==='inside'?'entry':'exit',last_checkpoint:changedSinceScan(rc)?'':rc.checkpoint||item.payload.checkpoint||'',updated_at:new Date().toISOString(),source:'server'});
        if(settled)await del('checkin_outbox',item.id);
        else{
          // A fresh manifest or a server receipt supersedes a provisional local state.
          const latest=await get('gate_presence',gatePresenceKey(eventId,item.payload.guest_number));
          if(!rc.presence&&latest?.source==='local-pending'&&item.previous_presence)await put('gate_presence',{...item.previous_presence,id:gatePresenceKey(eventId,item.payload.guest_number),event_id:eventId,guest_number:item.payload.guest_number,updated_at:new Date().toISOString(),source:'server-rejected'});
          await put('checkin_outbox',{...item,status:'rejected',error:rc.error||rc.reason||rc.status});
        }
      }
      return{synced,rejected,held,pending:(await pending()).length,receipts};
    }catch(e){return{synced:0,pending:(await pending()).length,error:String(e?.message||e)};}
  })();
  checkinSyncing.set(scope,task);
  try{return await task;}finally{checkinSyncing.delete(scope);}
}
export async function scanPage(slug){
  const auth=(await get('bundles','device-auth'))?.data||{};const token=auth.token||'';
  // Only the scanner route needs the decoder. Manual input survives a missing cached module.
  const cameraAPI=navigator.mediaDevices?.getUserMedia?await import('./qr-scanner.mjs').catch(()=>null):null;
  const cameraReady=!!cameraAPI?.cameraAvailable();
  const page=await gateContext(slug,token);applyTheme(page);document.body.dataset.surface='gate';document.title='ماسح الزوار | '+page.config.title;activate();
  let manifest=page.blocked?emptyManifest(page.id,page.error):await loadManifest(page.id,token);
  root.replaceChildren(guestHeader(page,slug));const host=h('main',{class:'scanner-shell'});root.append(host);

  const status=h('p',{class:'muted small',role:'status'});
  const syncState=h('span',{class:'tag'},'المزامنة: جاهزة');
  const preflight=h('div',{class:'scanner-preflight'});
  const networkTag=root.querySelector('.site-topbar .tag');
  const gatePolicy=h('p',{class:'muted small'});
  const operatorGuide=h('details',{class:'notice gate-guide'},
    h('summary',{},'سياسة النقطة وخطة انقطاع الاتصال'),gatePolicy,
    h('ol',{},
      h('li',{},'إذا تعذّرت الكاميرا، ابحث برقم الزائر أو اسمه وطابق البطاقة قبل تأكيد الحركة.'),
      h('li',{},'إذا تعذّر التحقق، ارجع للمشرف والقائمة الورقية المعتمدة. لا تسمح بمرور دعوة تتطلب اتصالًا قبل تأكيد الخادم.'),
      h('li',{},'قد تختلف الأعداد بين الأجهزة. قرب امتلاء الموقع أوقف القبول المتوازي وأحِل قرار آخر مقعد إلى مشرف واحد.'),
      h('li',{},'عند عودة الاتصال اختر «مزامنة الآن» وطابق الحركات المعلّقة والقائمة الورقية مع المشرف قبل استئناف القبول.')));
  const review=h('section',{class:'gate-review',hidden:true,'aria-label':'مراجعة حركات البوابة','aria-live':'polite'});
  const deviceBinding=token?await deviceQueueBinding(token):'';
  let reviewItems=null,reviewSignature='',preflightVersion=0,syncError=false;
  const input=field('امسح QR أو ابحث بالاسم / الجهة / رقم الزائر','text','',{placeholder:'QR أو G-... أو اسم الزائر',autocomplete:'off'});
  const mode=selectField('وضع المسح',[['entry','دخول'],['exit','خروج'],['validate','تحقق فقط']],'entry');
  const checkpoint=selectField('نقطة الوصول',[], '');
  const result=h('div',{class:'scan-result empty',role:'status','aria-live':'polite','aria-atomic':'true'},'بانتظار المسح');
  let currentGuest=null;
  let showSerial=0,editing=false,recording=false;
  function resetSelection(message){
    // Editing the search box also invalidates lookups still awaiting the server.
    showSerial++;
    currentGuest=null;
    result.className='scan-result empty';
    result.replaceChildren(message);
  }
  function editSearch(){
    editing=!!input.input.value.trim();
    resetSelection(editing?'اضغط بحث أو مفتاح الإدخال لفتح سجل الزائر.':'بانتظار المسح');
  }
  const clear=button('مسح بيانات الزائر',()=>{
    input.input.value='';
    editSearch();
    input.input.focus();
  },'btn secondary');
  let endCamera=()=>{};
  const authorizationRevoked=()=>{
    endCamera();
    input.input.value='';editing=false;
    manifest=emptyManifest(page.id,'DEVICE_NOT_PAIRED');currentGuest=null;showSerial++;
    reviewItems=null;renderReview([]);
    result.className='scan-result denied';result.replaceChildren(h('p',{class:'warning'},'أوقف الخادم تفويض الجهاز. أعد الربط بعد مراجعة المنظم. العمليات المعلقة محفوظة ولم تُحذف.'));
    refreshCheckpointOptions();refreshPreflight().catch(()=>{});
  };
  window.addEventListener('px-device-authorization-revoked',authorizationRevoked);
  window.addEventListener('beforeunload',()=>window.removeEventListener('px-device-authorization-revoked',authorizationRevoked),{once:true});

  function access(){return manifest.access_control||{anti_passback:true,allow_reentry:true,manifest_max_age_minutes:7200,checkpoints:[{key:'main',label:'البوابة الرئيسية',enabled:true,allowed_guest_types:[]}]};}
  function checkpoints(){const scoped=Array.isArray(manifest.allowed_checkpoints);const xs=(access().checkpoints||[]).filter(x=>x.enabled!==false&&(!scoped||manifest.allowed_checkpoints.includes(x.key)));return xs;}
  function refreshCheckpointOptions(){
    const old=checkpoint.input.value;checkpoint.input.replaceChildren(...checkpoints().map(cp=>h('option',{value:cp.key},cp.label||cp.key)));
    if(!checkpoints().length){checkpoint.input.append(h('option',{value:'',disabled:true},'لا توجد بوابة مخوّلة'));checkpoint.input.value='';return;}
    checkpoint.input.value=checkpoints().some(cp=>cp.key===old)?old:checkpoints()[0].key;
  }
  refreshCheckpointOptions();

  function reasonText(reason,fallback=reason){
    return ({
      VERIFICATION_TIMEOUT:'لم يصل رد التحقق في الوقت المحدد. أعد المحاولة قبل السماح بالمرور.',
      CHECKPOINT_NOT_FOUND:'نقطة الوصول غير معرفة.',
      CHECKPOINT_DISABLED:'نقطة الوصول موقوفة.',
      CHECKPOINT_WINDOW_CLOSED:'نقطة الوصول خارج وقت السماح.',
      GUEST_TYPE_NOT_ALLOWED:'نوع هذا الزائر غير مسموح في نقطة الوصول.',
      GUEST_NOT_ACTIVE:'تسجيل الزائر غير فعال.',
      REENTRY_NOT_ALLOWED:'سياسة الفعالية لا تسمح بإعادة الدخول بعد الخروج.',
      ACCESS_POLICY_CHANGED:'تغيرت سياسة الوصول منذ تجهيز الجهاز؛ راجع الحركة قبل اعتمادها.',
      OFFLINE_SCAN_TIME_INVALID:'وقت المسح غير صالح.',
      OFFLINE_SCAN_TIME_FUTURE:'ساعة الجهاز متقدمة أكثر من الحد المسموح.',
      SCAN_ID_CONFLICT:'معرّف المسح استُخدم سابقًا لحركة مختلفة.',
      GUEST_NOT_REGISTERED:'الزائر غير مسجل في هذه الفعالية.',
      DEVICE_NOT_PAIRED:'اربط جهاز البوابة من لوحة الإدارة ثم افتح الماسح متصلًا بخادم الفعالية.',
      MANIFEST_LEGACY:'سجل قديم: يلزم تحديث بطاقات الزوار وتجهيز البوابة من جديد.',
      MANIFEST_EXPIRED:'انتهت صلاحية سجل الزوار أو توقيت الجهاز غير صحيح؛ اتصل بالخادم لتحديثه.',
      MANIFEST_INCOMPLETE:'سجل الزوار غير مكتمل؛ أعد تجهيزه من الخادم.',
      MANIFEST_UNAVAILABLE:'لا يوجد سجل زوار صالح مرتبط بهذا الجهاز.',
      ONLINE_ADMISSION_REQUIRED:'هذه الدعوة تحتاج تأكيد الخادم؛ لا تسمح بالدخول أثناء الانقطاع.',
      OFFLINE_SCAN_EXPIRED:'الحركة المحلية قديمة وتحتاج مراجعة المشرف؛ لم تُعتمد.',
      ADMISSION_ONLINE_REQUIRED:'هذه الدعوة تحتاج تأكيد الخادم. اتصل بشبكة الفعالية المحلية أو بالإنترنت؛ لا تسمح بالدخول قبل التأكيد.',
      ADMISSION_ALREADY_USED:'اكتمل العدد المسموح بهذه الدعوة لهذا اليوم.',
      ADMISSION_QUANTITY_INVALID:'عدد الأشخاص غير صالح أو يتجاوز المتبقي في الدعوة.',
      MANIFEST_HTTP_401:'انتهى ربط الجهاز. أعد ربطه من لوحة الإدارة.',
      MANIFEST_HTTP_403:'الجهاز غير مخوّل لهذه الفعالية. لا يمكن استخدام السجل المحلي.',
      GATE_CONTEXT_HTTP_401:'انتهى ربط الجهاز. أعد ربطه من لوحة الإدارة.',
      GATE_CONTEXT_HTTP_403:'الجهاز غير مخوّل لهذه الفعالية. لا يمكن استخدام السجل المحلي.',
      GATE_CONTEXT_UNAVAILABLE:'افتح الماسح متصلًا بخادم الفعالية لتجهيز الجهاز أول مرة.',
      DEVICE_SHIFT_CLOSED:'الجهاز خارج وقت المناوبة المسموح. لا يمكن اعتماد الدخول من السجل المحلي.',
      DEVICE_SHIFT_INVALID:'توقيت مناوبة الجهاز غير صالح؛ راجع المشرف.',
      DEVICE_CHECKPOINT_SCOPE:'هذه البوابة غير مخوّلة لهذا الجهاز؛ راجع المشرف.',
    })[reason]||fallback||'غير مسموح.';
  }
  function feedback(ok){try{navigator.vibrate?.(ok?60:[80,45,80]);}catch{}}
  function localAccess(g){
    if(!token)return{status:'invalid',reason:'DEVICE_NOT_PAIRED'};
    const decision=localManifestDecision(manifest,g,navigator.onLine,checkpoint.input.value);if(decision.status!=='valid')return decision;
    const cp=(access().checkpoints||[]).find(x=>x.key===checkpoint.input.value);
    if(!cp)return{status:'invalid',reason:'CHECKPOINT_NOT_FOUND'};
    if(cp.enabled===false)return{status:'invalid',reason:'CHECKPOINT_DISABLED'};
    const nowMs=Date.now(),start=cp.start?Date.parse(cp.start):NaN,end=cp.end?Date.parse(cp.end):NaN;
    if((Number.isFinite(start)&&nowMs<start)||(Number.isFinite(end)&&nowMs>=end))return{status:'invalid',reason:'CHECKPOINT_WINDOW_CLOSED'};
    const allowed=cp.allowed_guest_types||[];if(allowed.length&&!allowed.includes(g.guest_type||'visitor'))return{status:'invalid',reason:'GUEST_TYPE_NOT_ALLOWED'};
    if(!['registered','active'].includes(g.status||'registered'))return{status:'invalid',reason:'GUEST_NOT_ACTIVE'};
    return{status:'valid'};
  }
  function presenceLabel(state){
    return state==='inside'?'داخل الفعالية':state==='outside'?'خارج الفعالية':'غير محددة';
  }
  async function authoritativeValidate(g){
    const local=localAccess(g);if(local.status!=='valid'||!navigator.onLine||!token)return local;
    try{
      const r=await fetch('/api/device/events/'+encodeURIComponent(page.id)+'/guests/'+encodeURIComponent(g.guest_number)+'/validate?checkpoint='+encodeURIComponent(checkpoint.input.value)+'&mode='+encodeURIComponent(mode.input.value),{credentials:'same-origin',cache:'no-store',signal:globalThis.AbortSignal?.timeout?.(12000),headers:{'X-PulseX-Device-Token':token}});
      if(!r.ok){const e=await r.json().catch(()=>({}));if([401,403].includes(r.status)){await del('guest_manifests',page.id);manifest=emptyManifest(page.id,'MANIFEST_HTTP_'+r.status);}return{status:'invalid',reason:e.detail||('HTTP_'+r.status)};}
      return await r.json();
    }catch(error){
      if(error?.name==='TimeoutError')return{status:'invalid',reason:'VERIFICATION_TIMEOUT'};
      return(manifest.requires_online||g.admission_managed)?{status:'invalid',reason:'ADMISSION_ONLINE_REQUIRED'}:{...local,offline:true};
    }
  }
  function inScope(item){
    return deviceBinding&&item.event_id===page.id&&item.device_binding===deviceBinding&&
      checkpoints().some(cp=>cp.key===(item.payload?.checkpoint||item.checkpoint));
  }
  // Review acknowledgements are retried independently of the movement outbox.
  const shared=h('details',{class:'gate-shared'},h('summary',{},'مراجعات البوابات المصرّح بها'));
  const sharedRows=h('div'),reviewNote=h('p',{class:'muted small',role:'status'});
  let after='',reviewOffset=0,reviewBusy=false,lastReviewSync=0,reviewFailed=false,queuedReviews=0;
  const refreshReviews=button('تحديث المراجعات',()=>syncReviews(true),'btn secondary');
  shared.append(refreshReviews,sharedRows);
  shared.addEventListener('toggle',()=>{if(shared.open)syncReviews(true);});
  function renderShared(data){
    sharedRows.replaceChildren();
    const entries=data.items.filter(item=>checkpoints().some(cp=>cp.key===item.checkpoint));
    if(!entries.length)sharedRows.append(h('p',{},'لا توجد مراجعات متاحة في هذه الصفحة.'));
    const labels={already_inside:'داخل بالفعل',already_outside:'خارج بالفعل',changed:'تغيّرت حالة الزائر',invalid:'حركة غير صالحة',rejected:'حركة مرفوضة'};
    for(const item of entries){
      const label=checkpoints().find(cp=>cp.key===item.checkpoint)?.label||item.checkpoint;
      sharedRows.append(h('article',{class:'notice'},
        h('strong',{},label+' · '+(item.direction==='exit'?'خروج':'دخول')+' · '+labels[item.status]),
        h('p',{},'آخر أربعة رموز ',h('bdi',{},item.suffix),' · '+new Date(item.created_at).toLocaleString('ar-YE')),
        button('تأكيد مراجعة البوابة',async()=>{
          if(!navigator.onLine||reviewBusy){toast('انتظر الاتصال وتحديث المراجعات.',true);return;}
          if(confirm('هل طابقت هذه الحركة مع المشرف؟ لن تتغير حالة الحضور.'))await syncReviews(true,item.id);
        },'btn secondary')));
    }
    if(after)sharedRows.append(button('أول صفحة',()=>{after='';return syncReviews(true);},'text-btn'));
    if(data.next)sharedRows.append(button('الصفحة التالية',()=>{after=data.next;return syncReviews(true);},'text-btn'));
  }
  async function syncReviews(force=false,remoteId=null){
    if(reviewBusy||!deviceBinding||!manifestReadiness(manifest).valid)return;
    if(!force&&Date.now()-lastReviewSync<12000&&!queuedReviews)return;
    if(!navigator.onLine){
      if(shared.open)sharedRows.replaceChildren(h('p',{},'تحتاج المراجعات المشتركة إلى اتصال.'));
      return;
    }
    reviewBusy=true;
    try{
      if((await get('bundles','device-auth'))?.data?.token!==token)return;
      const local=(reviewItems??await all('checkin_receipts')).filter(r=>r.review_id&&inScope(r)&&!r.reviewed_at);
      const queued=local.filter(r=>r.review_pending);
      const ack=queued.slice(0,remoteId?99:100).map(r=>r.review_id);
      if(remoteId)ack.push(remoteId);
      lastReviewSync=Date.now();
      if(!ack.length&&!local.length&&!shared.open&&!force&&!reviewFailed)return;
      const known=local.slice(reviewOffset,reviewOffset+100).map(r=>r.review_id);
      const response=await fetch('/api/device/events/'+encodeURIComponent(page.id)+'/gate-reviews',{
        method:'POST',cache:'no-store',signal:globalThis.AbortSignal?.timeout?.(10000),
        headers:{'Content-Type':'application/json','X-PulseX-Device-Token':token},
        body:JSON.stringify({ack,known,after})});
      if((await get('bundles','device-auth'))?.data?.token!==token)return;
      if([401,403].includes(response.status)){authorizationRevoked();return;}
      if(!response.ok)throw new Error('REVIEW_SYNC');
      const data=await response.json();
      if(!manifestReadiness(manifest).valid)return;
      for(const row of local){
        const at=data.reviewed[row.review_id];
        if(at)await put('checkin_receipts',{...row,reviewed_at:at,review_pending:false});
      }
      reviewOffset=reviewOffset+100>=local.length?0:reviewOffset+100;
      reviewFailed=ack.some(id=>!data.reviewed[id]);
      if(Object.keys(data.reviewed).length)reviewItems=null;
      if(shared.open)renderShared(data);
      if(remoteId&&!reviewFailed)toast('تأكدت المراجعة المشتركة دون تغيير الحضور.');
    }catch{
      reviewFailed=true;
    }finally{
      reviewBusy=false;
      await refreshPreflight();
    }
  }

  let reviewPage=0;
  function renderReview(rows){
    reviewPage=Math.min(reviewPage,Math.max(0,Math.ceil(rows.length/5)-1));
    const visible=rows.slice(reviewPage*5,reviewPage*5+5);
    const signature=JSON.stringify([rows.length,reviewPage,visible.map(r=>[r.id,r.review_pending])]);
    if(signature===reviewSignature)return;
    reviewSignature=signature;
    review.hidden=!rows.length;
    review.replaceChildren();
    if(!rows.length)return;
    review.append(h('h3',{},'حركات تحتاج مراجعة ('+rows.length+')'),
      h('p',{class:'muted small'},'طابق سجل البوابة مع المشرف قبل السماح بالمرور. يتزامن تأكيد المراجعة عند الاتصال دون إعادة إرسال حركة الحضور.'));
    for(const row of visible){
      const checkpointName=checkpoints().find(cp=>cp.key===row.checkpoint)?.label||'البوابة';
      const details=changedSinceScan(row)?'اعتمد الخادم الحركة سابقًا ثم تغيّرت حالة الزائر. عند المزامنة كان الزائر '+presenceLabel(row.presence)+'. تحقّق من حالته قبل المرور.':
        row.status==='already_inside'?'لم يُسجّل دخول جديد. الزائر داخل الفعالية بالفعل حسب سجل الخادم وقت المزامنة.':
        row.status==='already_outside'?'لم يُسجّل خروج جديد. الزائر خارج الفعالية بالفعل حسب سجل الخادم وقت المزامنة.':
        'لم يعتمد الخادم الحركة. '+reasonText(row.error||row.reason,'راجع صلاحية التذكرة ونقطة الوصول مع المشرف.');
      const when=new Date(row.scanned_at||row.at).toLocaleString('ar-YE');
      const acknowledge=button('تأكيد المراجعة',async()=>{
        const active=(await get('bundles','device-auth'))?.data?.token;
        const receipt=await get('checkin_receipts',row.id);
        if(active!==token||!manifestReadiness(manifest).valid||!receipt||!inScope(receipt)){
          await refreshPreflight();return;
        }
        if(!receipt.reviewed_at){
          const patch=receipt.review_id?{review_pending:true}:{reviewed_at:new Date().toISOString()};
          await put('checkin_receipts',{...receipt,...patch});
        }
        reviewItems=null;
        await refreshPreflight();
        if(receipt.review_id)await syncReviews(true);
        (review.querySelector('button:not(:disabled)')||input.input).focus();
        toast(!receipt.review_id?'مراجعة قديمة بلا مرجع خادم. حُفظت محليًا فقط.':
          queuedReviews?'بانتظار مزامنة تأكيد المراجعة.':'تأكدت المراجعة دون تغيير الحضور.');
      },'btn secondary');
      if(row.review_pending){
        acknowledge.disabled=true;
        acknowledge.textContent='بانتظار تأكيد الخادم';
      }
      review.append(h('article',{class:'notice'},
        h('strong',{},checkpointName+' · '+(row.direction==='exit'?'خروج':'دخول')+' · آخر أربعة رموز للزائر ',h('bdi',{},String(row.guest_number||'').slice(-4))),
        h('p',{class:'muted small'},when),h('p',{},details),acknowledge));
    }
    if(rows.length>5){
      const turn=delta=>{reviewPage+=delta;renderReview(rows);review.scrollIntoView({block:'start'});};
      review.append(h('div',{class:'actions'},
        reviewPage?button('السابق',()=>turn(-1),'btn secondary'):null,
        h('span',{},(reviewPage+1)+' / '+Math.ceil(rows.length/5)),
        (reviewPage+1)*5<rows.length?button('التالي',()=>turn(1),'btn secondary'):null));
    }
  }
  async function refreshPreflight(){
    const version=++preflightVersion;
    const [queue,auth,history]=await Promise.all([all('checkin_outbox'),get('bundles','device-auth'),
      reviewItems===null?all('checkin_receipts'):null]);
    let persisted=false;try{persisted=await navigator.storage?.persisted?.()||false;}catch{}
    if(version!==preflightVersion)return;
    if(auth?.data?.token!==token&&token&&!manifest.blocked){authorizationRevoked();return;}
    if(history)reviewItems=history.filter(r=>needsReview(r)&&!r.reviewed_at&&r.event_id===page.id&&r.device_binding===deviceBinding)
      .sort((a,b)=>b.at.localeCompare(a.at));
    const readiness=manifestReadiness(manifest),age=(Date.now()-Date.parse(manifest.generated_at||''))/60000,fresh=readiness.valid;
    const local=fresh?queue.filter(inScope):[];
    const pending=local.filter(item=>item.status==='pending').length;
    const rows=fresh?(reviewItems||[]).filter(inScope):[];
    queuedReviews=rows.filter(row=>row.review_pending).length;
    shared.hidden=!fresh;
    if(!fresh)sharedRows.replaceChildren();
    reviewNote.textContent=reviewFailed?'تعذرت مطابقة المراجعات مع الخادم. أعد المحاولة عند الاتصال.':
      queuedReviews?'تأكيدات مراجعة بانتظار المزامنة: '+queuedReviews:'';
    renderReview(rows);
    const held=fresh&&queue.some(r=>r.event_id===page.id&&r.status==='pending'&&r.device_binding!==deviceBinding);
    const notices=[];
    if(!fresh)notices.push('تحقق من صلاحية الجهاز والسجل');
    if(pending)notices.push('معلّق: '+pending);
    if(local.some(r=>r.restored&&r.status==='pending'))notices.push('حركات مستعادة تنتظر المطابقة');
    if(held)notices.push('يوجد سجل معلّق يحتاج مطابقة الجهاز الأصلي');
    if(rows.length)notices.push('حركات تحتاج مراجعة');
    if(reviewFailed)notices.push('تعذّرت مزامنة المراجعات');
    if(!navigator.onLine)notices.push('غير متصل');
    else if(syncError)notices.push('تعذّرت المزامنة');
    syncState.textContent=notices.join(' · ')||'تمت المزامنة';
    showStation();
    const cp=checkpoints().find(c=>c.key===checkpoint.input.value);
    const closes=Date.parse(cp?.end),opens=Date.parse(cp?.start);
    const unavailable=!fresh?reasonText(readiness.reason):!cp?reasonText('DEVICE_CHECKPOINT_SCOPE'):
      Date.now()<opens||Date.now()>=closes?reasonText('CHECKPOINT_WINDOW_CLOSED'):'';
    const deadline=Math.min(Date.parse(manifest.generated_at)+Number(access().manifest_max_age_minutes)*60000,
      manifest.device_valid_until?Date.parse(manifest.device_valid_until):Infinity,Number.isFinite(closes)?closes:Infinity);
    gatePolicy.textContent=unavailable||[
      cp.label||cp.key,'تنتهي صلاحية العمل عند '+new Date(deadline).toLocaleString('ar-YE')+' بتوقيت الجهاز',
      access().allow_reentry===false?'العودة بعد الخروج ممنوعة':'العودة بعد الخروج مسموحة',
      manifest.requires_online?'يلزم اتصال بالخادم':'الحركات دون اتصال مؤقتة، وقد تتطلب بعض الدعوات اتصالًا'
    ].join(' · ');
    status.textContent=unavailable?unavailable:manifest.requires_online&&(!navigator.onLine||manifest.offline)?reasonText('ADMISSION_ONLINE_REQUIRED'):manifest.offline||!navigator.onLine?'حركات محلية مؤقتة حتى تأكيد الخادم':'الجهاز مرتبط · سجل الزوار محدث';
    status.className='muted small'+(unavailable||manifest.offline||!navigator.onLine?' warning':'');
    if(networkTag)networkTag.textContent=navigator.onLine?'متصل':'دون اتصال';
    const checks=[
      ['الربط',!token?'غير مربوط':manifest.blocked?'تحقق من الربط':'جاهز',!!token&&!manifest.blocked],
      ['سجل الزوار',(manifest.guest_count??(manifest.guests||[]).length)+' زائر',(manifest.guests||[]).length>0],
      ['نسخة السجل',manifest.manifest_version?manifest.manifest_version.slice(0,8):'—',!!manifest.manifest_version],
      ['نسخة السياسة',manifest.access_policy_version?manifest.access_policy_version.slice(0,8):'—',!!manifest.access_policy_version],
      ['حداثة السجل',Number.isFinite(age)?Math.round(age)+' د':'غير مجهز',fresh],
      ['نقاط الوصول',String(checkpoints().length),checkpoints().length>0],
      ['الطابور',pending+' معلّق',pending===0],
      ['للمراجعة',String(rows.length),rows.length===0],
      ['التخزين',persisted?'مستمر':'قد يفرغه المتصفح',persisted],
      ['الكاميرا',cameraReady?('BarcodeDetector'in window?'مدعومة':'قارئ محلي'):'ماسح/بحث يدوي',true],
      ['الشبكة',navigator.onLine?'متصل':'غير متصل',navigator.onLine],
      ['صلاحية النقطة',unavailable?'متوقفة':new Date(deadline).toLocaleTimeString('ar-YE'),!unavailable],
    ];
    preflight.replaceChildren(...checks.map(([label,value,ok])=>h('div',{class:'preflight-chip'+(ok?' ready':' warning')},h('small',{},label),h('strong',{},value))));if(manifest.cached_at)preflight.append(h('small',{class:'muted preflight-time'},'آخر تجهيز: '+new Date(manifest.cached_at).toLocaleString('ar-YE')));
  }
  async function refreshSync(notify=false){
    if(token&&(await get('bundles','device-auth'))?.data?.token!==token){
      if(!manifest.blocked)authorizationRevoked();
      return {error:'DEVICE_NOT_PAIRED'};
    }
    const out=await syncCheckins(page.id,token);
    syncError=!!out.error;
    if(notify)reviewItems=null;
    if(out.authorization_failed){authorizationRevoked();await del('bundles','gate-context:'+slug);}
    if(out.receipts?.some(r=>needsReview(r))){
      reviewItems=null;
      if(currentGuest&&out.receipts.some(r=>needsReview(r)&&r.guest_number===currentGuest.guest_number))
        resetSelection('راجع سجل البوابة ثم تحقق من حالة الزائر مجددًا.');
    }
    const latest=out.receipts?.filter(r=>r.guest_number===currentGuest?.guest_number).at(-1);
    if(latest?.presence){
      const summary=result.querySelector('.scan-presence');
      if(summary)summary.textContent='الحالة المؤكدة من الخادم: '+presenceLabel(latest.presence);
    }
    await refreshPreflight();
    if(!out.authorization_failed)void syncReviews(notify);
    if(notify){
      if(!review.hidden)toast('راجع الحركات المعلّمة قبل السماح بالمرور.',true);
      else if(out.rejected)toast('لم تُعتمد '+out.rejected+' حركة. راجع الحالات المرفوضة.',true);
      else if(out.pending)toast(syncState.textContent);
      else if(out.error||out.offline||!manifestReadiness(manifest).valid)toast('تعذّرت المزامنة. راجع اتصال الجهاز وربطه.',true);
      else toast('تمت مزامنة حركات البوابة.');
    }
    return out;
  }
  function matchesFor(raw){
    const exact=parseGuestNumber(raw,slug);if(exact)return(manifest.guests||[]).filter(x=>x.guest_number===exact);
    // Malformed/legacy QR values must never become a fuzzy name search.
    if(/^G-|^P-|https?:|\/guest\//i.test(String(raw||'').trim()))return[];
    const q=String(raw||'').trim().toLowerCase();if(q.length<2)return[];
    return(manifest.guests||[]).filter(g=>[g.guest_number,g.name,g.organization,g.job_title].some(v=>String(v||'').toLowerCase().includes(q)));
  }
  function chooseMatches(matches){
    result.className='scan-result';
    result.replaceChildren(h('h3',{},'وجدت أكثر من زائر'),h('p',{class:'muted'},'اختر السجل الصحيح قبل تنفيذ أي حركة.'),h('div',{class:'scan-match-list'},matches.slice(0,8).map(g=>button((g.name||'زائر')+' · '+g.guest_number,()=>{input.input.value=g.guest_number;show(g.guest_number);},'btn secondary'))));
  }
  async function findGuest(raw,serial){
    let matches=matchesFor(raw);
    if(!matches.length&&navigator.onLine&&token){
      const updated=await loadManifest(page.id,token);
      if(serial!==showSerial)return [];
      manifest=updated;
      refreshCheckpointOptions();
      await refreshPreflight();
      matches=matchesFor(raw);
    }
    return matches;
  }
  async function show(raw){
    if(refreshing)return;
    if(!String(raw||'').trim()){editSearch();return;}
    editing=false;
    resetSelection('جارٍ التحقق من سجل الزائر…');
    const serial=showSerial;
    try{await lookup(raw,serial);}
    catch{
      if(serial!==showSerial)return;
      resetSelection('تعذر إكمال التحقق. أعد البحث قبل تسجيل أي حركة.');
      feedback(false);
    }
  }
  async function lookup(raw,serial){
    const matches=await findGuest(raw,serial);
    if(serial!==showSerial)return;
    if(matches.length>1){currentGuest=null;chooseMatches(matches);feedback(false);return;}
    const g=matches[0];currentGuest=g||null;
    if(!g){const ready=manifestReadiness(manifest);result.className='scan-result denied';result.replaceChildren(h('p',{class:'warning'},ready.valid?'لم أجد زائرًا مطابقًا في سجل البوابة. استخدم الاسم أو رقم الزائر، أو حدّث السجل عند توفر الاتصال.':reasonText(ready.reason)));feedback(false);return;}

    const validation=await authoritativeValidate(g);
    if(serial!==showSerial)return;
    if(validation.status!=='valid'){
      result.className='scan-result denied';result.replaceChildren(h('span',{class:'tag'},'غير مسموح'),h('h2',{},g.name||'زائر'),h('strong',{class:'scan-number'},g.guest_number),h('p',{class:'warning'},reasonText(validation.reason)));feedback(false);return;
    }

    const selectedMode=mode.input.value;
    const typeKey=g.guest_type||'visitor';
    const typeLabel=access().guest_types?.find(type=>type.key===typeKey)?.label||(typeKey==='visitor'?'زائر':typeKey);
    const presence=await get('gate_presence',gatePresenceKey(page.id,g.guest_number))||{state:g.presence||'outside',last_direction:g.last_direction||'',last_checkpoint:g.last_checkpoint||''};
    if(serial!==showSerial)return;
    if(selectedMode==='validate'){
      const provisional=validation.offline||manifest.offline||!navigator.onLine;
      result.className='scan-result '+(provisional?'ready':'success');result.replaceChildren(h('span',{class:'tag status-current'},provisional?'تحقق محلي مؤقت':'البيانات صالحة — لم يُسجل دخول'),h('h2',{},g.name||'زائر'),h('strong',{class:'scan-number'},g.guest_number),h('p',{},[g.organization,g.job_title,typeLabel].filter(Boolean).join(' · ')),h('p',{class:'muted'},'الحالة الحالية: '+presenceLabel(validation.presence||presence.state)+' · نقطة الوصول: '+(checkpoint.input.selectedOptions[0]?.textContent||checkpoint.input.value)));feedback(!provisional);return;
    }

    const policy=access();
    const managed=!!(manifest.requires_online||g.admission_managed||validation.admission?.managed);
    const quantity=field('عدد الأشخاص الداخلين الآن','number','1',{min:1,max:validation.admission?.remaining||51,step:1,inputmode:'numeric'});
    let pendingScanId='';
    const check=button(selectedMode==='exit'?'تسجيل خروج':'تسجيل دخول',async()=>{
      if(recording||serial!==showSerial)return;
      recording=true;
      const original=check.textContent;
      const locked=[...tools.querySelectorAll('input,select,button'),quantity.input].filter(control=>!control.disabled);
      locked.forEach(control=>control.disabled=true);
      check.textContent='جارٍ تأكيد الحركة…';
      try{await recordMovement();}
      finally{
        recording=false;
        locked.forEach(control=>control.disabled=false);
        check.textContent=original;
      }
    },'btn');
    async function recordMovement(){
      const admission=await authoritativeValidate(g);if(serial!==showSerial)return;if(admission.status!=='valid'){toast(reasonText(admission.reason),true);feedback(false);return;}
      const count=managed&&selectedMode==='entry'?Number(quantity.input.value):1;
      if(!Number.isInteger(count)||count<1||count>51||(Number.isFinite(admission.admission?.remaining)&&count>admission.admission.remaining)){toast(reasonText('ADMISSION_QUANTITY_INVALID'),true);return;}
      const latest=await get('gate_presence',gatePresenceKey(page.id,g.guest_number))||presence;
      if(serial!==showSerial)return;
      if(!managed&&policy.anti_passback!==false&&selectedMode==='entry'&&latest.state==='inside'){toast('الزائر داخل الفعالية بالفعل. استخدم «تحقق فقط» أو «خروج».',true);feedback(false);return;}
      if(policy.anti_passback!==false&&selectedMode==='exit'&&latest.state!=='inside'){toast('الزائر خارج الفعالية بالفعل.',true);feedback(false);return;}
      if(selectedMode==='entry'&&policy.allow_reentry===false&&latest.last_direction==='exit'){toast('سياسة الفعالية لا تسمح بإعادة الدخول بعد الخروج.',true);feedback(false);return;}
      const binding=await deviceQueueBinding(token);
      const matching=(await all('checkin_outbox')).filter(x=>x.event_id===page.id&&x.status==='pending'&&x.payload?.guest_number===g.guest_number).sort(movementTime);
      if(matching.some(item=>item.device_binding!==binding)){
        toast('توجد حركة معلّقة لهذا الزائر تحتاج مطابقة الجهاز الأصلي قبل تسجيل حركة أخرى.',true);
        return;
      }
      if(matching.some(item=>item.restored)){
        toast('تعذّر تسجيل حركة جديدة قبل مطابقة الحركة المستعادة. اختر مزامنة الآن.',true);
        return;
      }
      const last=matching.at(-1);
      const pending=last?.payload.mode===selectedMode?last:null;
      if(serial!==showSerial)return;
      const scan_id=pending?.id||pendingScanId||crypto.randomUUID(),point=checkpoint.input.value;pendingScanId=scan_id;
      const previous={state:latest.state||'outside',last_direction:latest.last_direction||'',last_checkpoint:latest.last_checkpoint||''};
      const scannedOffline=!navigator.onLine||manifest.offline||!!admission.offline;
      if(managed&&scannedOffline){toast(reasonText('ADMISSION_ONLINE_REQUIRED'),true);return;}
      if(!pending)await put('checkin_outbox',{id:scan_id,event_id:page.id,device_binding:binding,status:'pending',previous_presence:previous,payload:{scan_id,guest_number:g.guest_number,mode:selectedMode,direction:selectedMode,checkpoint:point,quantity:count,client_time:new Date().toISOString(),offline_scan:scannedOffline,manifest_generated_at:manifest.generated_at,access_policy_version:manifest.access_policy_version||''}});
      pendingScanId='';
      if(!managed)await put('gate_presence',{id:gatePresenceKey(page.id,g.guest_number),event_id:page.id,guest_number:g.guest_number,state:selectedMode==='entry'?'inside':'outside',last_direction:selectedMode,last_checkpoint:point,updated_at:new Date().toISOString(),source:'local-pending'});
      await refreshSync(false);
      const receipt=await get('checkin_receipts',scan_id),label=selectedMode==='exit'?'الخروج':'الدخول';
      if(receipt&&changedSinceScan(receipt)){toast('تغيّرت حالة الزائر منذ تسجيل الحركة. تحقق مجددًا قبل السماح بالمرور.',true);feedback(false);return;}
      if(receipt?.status==='already_inside'||receipt?.status==='already_outside'){toast(receipt.status==='already_inside'?'لم تُسجل حركة جديدة: الزائر داخل الفعالية بالفعل.':'لم تُسجل حركة جديدة: الزائر خارج الفعالية بالفعل.',true);feedback(false);return;}
      const rejected=await get('checkin_outbox',scan_id);
      if(rejected?.status==='rejected'){toast('رفض الخادم الحركة: '+reasonText(rejected.error,'راجع المشرف.'),true);feedback(false);return;}
      if(!receipt||!['accepted','duplicate'].includes(receipt.status)){
        const summary=result.querySelector('.scan-presence');
        if(serial===showSerial&&summary)summary.textContent='بانتظار تأكيد الخادم لحركة '+label+'.';
        toast(managed?'الطلب محفوظ وبانتظار تأكيد الخادم. لا تسمح بالدخول بعد؛ استخدم مزامنة الآن للتحقق.':'الحركة محفوظة محليًا ومؤقتة حتى تأكيد الخادم؛ لا يمكن ضمان عدم التكرار بين الأجهزة المنقطعة.',true);feedback(false);return;}
      toast('أكد الخادم تسجيل '+label+'.');feedback(true);
      g.presence=receipt.presence||(selectedMode==='entry'?'inside':'outside');g.last_direction=selectedMode;g.last_checkpoint=point;
      if(managed&&serial===showSerial){
        const updated=await loadManifest(page.id,token);
        if(serial!==showSerial)return;
        manifest=updated;
        await show(g.guest_number);
      }
    }
    result.className='scan-result ready';result.replaceChildren(...[h('span',{class:'tag'},typeLabel),h('h2',{},g.name||'زائر'),h('strong',{class:'scan-number'},g.guest_number),h('p',{},[g.organization,g.job_title].filter(Boolean).join(' · ')),h('p',{class:'muted scan-presence'},'الحالة الحالية: '+presenceLabel(presence.state)+' · '+(checkpoint.input.selectedOptions[0]?.textContent||checkpoint.input.value)),managed&&selectedMode==='entry'?quantity.node:null,managed&&selectedMode==='entry'?h('p',{class:'notice'},'يلزم تأكيد الخادم لكل دفعة. المتبقي: '+(validation.admission?.remaining??'يحدده الخادم')):null,check].filter(Boolean));
  }

  let refreshing=false;
  async function updateRoster(notify=true){
    if(refreshing||recording)return;
    if(!page.id||!token){if(notify)toast(reasonText(page.error||'DEVICE_NOT_PAIRED'),true);return;}
    refreshing=true;
    try{
      // Retain only the receipt status on reconnect so the pending movement
      // can receive server confirmation without reusing stale admission controls.
      const summary=!notify&&currentGuest&&result.querySelector('.scan-presence');
      if(summary){showSerial++;result.replaceChildren(summary);}
      else resetSelection('جارٍ تحديث سجل الزوار…');
      const next=await loadManifest(page.id,token);
      if((await get('bundles','device-auth'))?.data?.token!==token){authorizationRevoked();return;}
      manifest=next;
      refreshCheckpointOptions();
      const ready=manifestReadiness(manifest);
      if(!ready.valid||!checkpoints().length){
        endCamera();
        input.input.value='';editing=false;
        resetSelection(reasonText(ready.reason||'DEVICE_CHECKPOINT_SCOPE'));
      }else if(!summary)editSearch();
      await refreshPreflight();
      if(!notify)return;
      if(!ready.valid||!checkpoints().length)toast(reasonText(ready.reason||'DEVICE_CHECKPOINT_SCOPE'),true);
      else if(manifest.offline)toast('تعذّر تحديث السجل. تُستخدم النسخة المحلية حتى عودة الاتصال.',true);
      else toast('تم تحديث السجل: '+manifest.guests.length+' زائر · '+manifest.manifest_version.slice(0,8));
    }finally{refreshing=false;}
  }
  const search=button('بحث / فتح',()=>show(input.input.value),'btn');
  const sync=button('مزامنة الآن',()=>refreshSync(true),'btn secondary');
  const refresh=button('تحديث سجل الزوار',()=>updateRoster(),'btn secondary');
  const tools=h('div',{class:'scanner-tools'},input.node,mode.node,checkpoint.node,search,clear,refresh,sync,syncState);
  const station=h('strong',{class:'gate-station',hidden:true});
  const focus=button('وضع التركيز',()=>{
    if(recording||refreshing)return;
    const active=host.classList.toggle('gate-focused');
    focus.setAttribute('aria-pressed',String(active));
    focus.textContent=active?'تغيير الوضع أو النقطة':'وضع التركيز';
    mode.node.hidden=checkpoint.node.hidden=active;
    station.hidden=!active;
    if(active){
      operatorGuide.open=false;
      // Keep the camera stream mounted while bringing confirmation next to search.
      tools.after(result);
      clear.textContent='الزائر التالي';
    }else{
      cameraBox.after(result);
      clear.textContent='مسح بيانات الزائر';
    }
  },'btn secondary');
  focus.setAttribute('aria-pressed','false');
  function showStation(){
    station.textContent=mode.input.selectedOptions[0]?.textContent+' · '+
      (checkpoint.input.selectedOptions[0]?.textContent||'لا توجد بوابة مخوّلة');
  }
  showStation();
  mode.input.addEventListener('change',showStation);
  checkpoint.input.addEventListener('change',showStation);
  input.input.addEventListener('input',editSearch);
  input.input.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();show(input.input.value);}});
  // Native Android QR decoding is only another input channel. The same scoped
  // manifest, verification, anti-passback and server confirmation still apply.
  async function scanCode(raw){
    // QR data is a credential, never an instruction to search by visitor name.
    if(!token||!manifestReadiness(manifest).valid||!checkpoints().length)return;
    const number=typeof raw==='string'&&raw.length<=4096?parseGuestNumber(raw,slug):'';
    if(!number){
      input.input.value='';editing=false;
      resetSelection('الرمز غير صالح لهذه الفعالية. امسح بطاقة الزائر الخاصة بها.');
      feedback(false);return;
    }
    input.input.value=number;
    await show(number);
  }
  const nativeScan=e=>{
    if(typeof e.detail!=='string'||e.detail.length>4096)return;
    if(recording){toast('انتظر نتيجة الحركة ثم أعد المسح.',true);return;}
    scanCode(e.detail);
  };
  window.addEventListener('pulsex:native-scan',nativeScan);
  window.addEventListener('beforeunload',()=>window.removeEventListener('pulsex:native-scan',nativeScan),{once:true});
  mode.input.addEventListener('change',()=>currentGuest&&show(currentGuest.guest_number));
  checkpoint.input.addEventListener('change',()=>{refreshPreflight();if(currentGuest)show(currentGuest.guest_number);});

  const video=h('video',{class:'scanner-video',autoplay:true,playsinline:true,muted:true});
  const cameraBox=h('section',{class:'scanner-camera'},video,h('div',{class:'scan-frame'}));
  host.append(h('section',{class:'scanner-panel'},h('div',{class:'between gate-heading'},
    h('h1',{},'بوابة الدخول والتحقق'),station,focus),status,h('div',{class:'between preflight-head'},h('h3',{},'جاهزية البوابة'),button('إعادة الفحص',refreshPreflight,'text-btn')),preflight,operatorGuide,tools,reviewNote,review,shared,cameraBox,result));
  await refreshPreflight();

  const retry=async()=>{const out=await refreshSync(false);return out;};
  const reconnect=async()=>{await updateRoster(false);await retry();};
  const retryTimer=setInterval(()=>{if(navigator.onLine){if(!refreshing)retry();}else refreshPreflight();},3000);
  window.addEventListener('online',reconnect);
  window.addEventListener('beforeunload',()=>{clearInterval(retryTimer);window.removeEventListener('online',reconnect);},{once:true});
  await refreshSync(false);

  if(cameraReady){
    let generation=0,timer,reader,opening=false;
    const note=h('span',{role:'status',class:'muted small'});
    const control=h('button',{type:'button',class:'btn secondary',onclick:()=>{
      if(opening||video.srcObject)stopCamera();else startCamera();
    }},'تشغيل الكاميرا');
    const bar=h('div',{class:'actions scanner-camera-actions'},control,note);
    cameraBox.before(bar);
    function stopCamera(text='الكاميرا متوقفة. يمكن استخدام البحث اليدوي.'){
      generation++;opening=false;clearInterval(timer);
      reader?.close();reader=null;
      const previous=video.srcObject;
      video.srcObject=null;
      previous?.getTracks().forEach(track=>track.stop());
      cameraBox.hidden=true;
      note.textContent=text;
      control.textContent='تشغيل الكاميرا';
    }
    endCamera=()=>{stopCamera('أوقفنا الكاميرا لعدم توفر التفويض.');control.disabled=true;};
    async function startCamera(){
      if(!host.isConnected||!token||!manifestReadiness(manifest).valid||!checkpoints().length){
        stopCamera('تحقّق من ربط الجهاز وتحديث سجل البوابة قبل تشغيل الكاميرا.');return;
      }
      const active=++generation;
      opening=true;control.textContent='إلغاء فتح الكاميرا';note.textContent='بانتظار إذن الكاميرا…';
      try{
        const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'}},audio:false});
        if(active!==generation||!host.isConnected||!manifestReadiness(manifest).valid){
          stream.getTracks().forEach(track=>track.stop());
          if(active===generation)stopCamera();return;
        }
        opening=false;video.srcObject=stream;cameraBox.hidden=false;
        const detector=reader=cameraAPI.cameraReader();
        control.textContent='إيقاف الكاميرا';note.textContent='المسح بالكاميرا قيد التشغيل';
        stream.getTracks().forEach(track=>track.addEventListener('ended',()=>{
          if(active===generation)stopCamera('انقطع اتصال الكاميرا. أعد تشغيلها أو استخدم البحث اليدوي.');
        },{once:true}));
        // A stationary code should not reset a companion count or start a second validation.
        let busy=false,lastRaw='',emptyFrames=0;
        const tick=async()=>{
          if(active!==generation||busy||recording||editing||document.hidden)return;
          busy=true;
          const serial=showSerial;
          try{
            const codes=await detector.detect(video);
            if(active!==generation||recording||editing||serial!==showSerial)return;
            if(codes.length>1){
              input.input.value='';resetSelection('اعرض بطاقة واحدة فقط أمام الكاميرا.');
              lastRaw='';return;
            }
            const raw=codes[0]?.rawValue;
            if(!raw){
              if(++emptyFrames>=2)lastRaw='';
              return;
            }
            emptyFrames=0;
            if(raw===lastRaw)return;
            lastRaw=raw;
            await scanCode(raw);
          }catch{
            if(active===generation)stopCamera('تعذّرت قراءة الكاميرا. أعد التشغيل أو استخدم البحث اليدوي.');
          }
          finally{busy=false;}
        };
        timer=setInterval(()=>{
          if(!host.isConnected||!manifestReadiness(manifest).valid||!checkpoints().length){stopCamera();return;}
          tick();
        },650);
      }catch{
        if(active===generation)stopCamera('تعذر فتح الكاميرا. استخدم البحث اليدوي أو ماسح QR متصلًا بالجهاز.');
      }
    }
    window.addEventListener('pagehide',()=>stopCamera());
    document.addEventListener('visibilitychange',()=>{
      if(document.hidden&&(opening||video.srcObject))stopCamera('توقفت الكاميرا عند مغادرة الصفحة. شغّلها عند العودة.');
    });
    await startCamera();
  }else{
    cameraBox.hidden=true;
    tools.before(h('p',{class:'notice'},'الكاميرا غير متاحة. استخدم البحث اليدوي أو قارئ QR متصلًا بالجهاز.'));
  }
}
