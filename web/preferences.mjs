import {sessionPanel} from './account.mjs';
import {tenantContextPanel} from './tenant-context.mjs';
import {h,api,button,selectField,check,modal,msg,setCSRF,sessionChanged} from './ui.mjs';
const defaults={theme:'system',text_size:'normal',reduce_motion:false,high_contrast:false,notifications_enabled:true};
const guestKey='eventna-guest-preferences-v2';
function guestPreferences(){
  try{return {...defaults,...JSON.parse(localStorage.getItem(guestKey)||'{}')};}
  catch{return {...defaults};}
}
let config=guestPreferences();
const media=matchMedia('(prefers-color-scheme: dark)');
function apply(){
  document.documentElement.dataset.appearance=config.theme==='system'?(media.matches?'dark':'light'):config.theme;
  document.documentElement.dataset.textSize=config.text_size;
  document.documentElement.dataset.highContrast=String(config.high_contrast===true);
  document.documentElement.dataset.reduceMotion=String(config.reduce_motion);
}
media.addEventListener('change',apply);apply();
function applyGuestPreferences(){
  config=guestPreferences();
  apply();
}
export async function preferencePanel(host,{authenticated=false,user=null}={}){
  const card=h('section',{class:'card preference-card'});
  host.append(card);
  async function loadPreferences(){
    const state=h('p',{role:'status','aria-live':'polite'});
    if(authenticated){
      try{
        config=await api('/api/account/preferences');
        apply();
      }catch{
        card.replaceChildren(h('h2',{},'على راحتك'),h('p',{role:'alert'},'تعذر تحميل إعدادات الحساب.'),button('إعادة تحميل التفضيلات',loadPreferences));
        return;
      }
    }else applyGuestPreferences();
    const theme=selectField('المظهر',[['system','حسب الجهاز'],['light','فاتح'],['dark','داكن']],config.theme);
    const size=selectField('حجم النص',[['normal','عادي'],['large','كبير']],config.text_size);
    const motion=check('تقليل الحركة والمؤثرات',config.reduce_motion);
    const contrast=check('تباين عالٍ',config.high_contrast===true);
    const enabled=check('إظهار تنبيهات الرسائل الجديدة',config.notifications_enabled);
    const save=button('حفظ الإعدادات',async()=>{
      const next={theme:theme.input.value,text_size:size.input.value,reduce_motion:motion.input.checked,high_contrast:contrast.input.checked,notifications_enabled:enabled.input.checked};
      if(authenticated)await api('/api/account/preferences',next,'PUT');
      if(!authenticated){try{localStorage.setItem(guestKey,JSON.stringify(next));}catch{}}
      config=next;apply();if(authenticated)document.dispatchEvent(new Event('eventna:notifications'));state.textContent=authenticated?'حُفظت إعدادات حسابك.':'حُفظت الإعدادات على هذا الجهاز.';
    });
    card.replaceChildren(h('h2',{},'على راحتك'),h('p',{class:'muted'},'اختر المظهر وحجم النص المناسبين لك.'),theme.node,size.node,contrast.node,motion.node,enabled.node,save,state);
  }
  await loadPreferences();
  if(!host.isConnected)return;
  if(!authenticated){host.append(h('p',{},'إعدادات الضيف محفوظة على هذا الجهاز. سجّل الدخول لحفظ إعداداتك في حسابك.'),h('a',{href:'/admin',class:'text-btn'},'الدخول إلى حسابي'));return;}
  host.append(sessionPanel());
  try{await tenantContextPanel(host);}
  catch(error){host.append(h('p',{role:'alert'},msg(error)));}
  if(!host.isConnected)return;
  const inbox=h('section',{class:'card preference-card','aria-label':'صندوق الإشعارات'});host.append(inbox);
  let inboxRevision=0;
  async function refresh(){
    const request=++inboxRevision;
    const result=await api('/api/account/notifications');
    if(request!==inboxRevision||!inbox.isConnected)return;
    inbox.replaceChildren(h('h2',{},'صندوق الإشعارات'),h('p',{class:'muted'},'رسائل من إدارة المنصة. تصل إلى هذا الصندوق؛ لا تتضمن SMS أو إشعارات الهاتف أثناء إغلاق التطبيق.'),button('تحديث الرسائل',refresh,'btn secondary'));
    if(!result.items.length)inbox.append(h('p',{class:'empty'},'ليس لديك رسائل حتى الآن.'));
    for(const item of result.items){
      const article=h('article',{class:'inbox-message'+(item.read_at?'':' unread')},h('h3',{},item.title),h('p',{class:'inbox-body'},item.body),h('small',{class:'muted'},new Date(item.created_at).toLocaleString('ar-YE')));
      if(!item.read_at)article.append(button('تحديد كمقروء',async()=>{await api('/api/account/notifications/'+encodeURIComponent(item.id)+'/read',{});document.dispatchEvent(new Event('eventna:notifications'));await refresh();},'text-btn'));
      inbox.append(article);
    }
  }
  try{await refresh();}catch{inbox.append(h('p',{role:'alert'},'تعذر تحميل الرسائل. تحقق من الاتصال.'),button('إعادة المحاولة',refresh));}
  if(!host.isConnected)return;
  if(user?.role==='platform'){
    const email=h('input',{type:'text',inputmode:'tel',required:true,maxlength:200,autocomplete:'off'}),title=h('input',{required:true,maxlength:160}),body=h('textarea',{required:true,maxlength:2000,rows:4});
    const output=h('p',{role:'status','aria-live':'polite'}),send=h('button',{type:'submit',class:'btn'},'إرسال إلى صندوق الحساب');
    const form=h('form',{class:'card preference-card'},h('h2',{},'رسالة من الإدارة'),h('label',{class:'field'},'رقم الهاتف أو بريد حساب قديم',email),h('label',{class:'field'},'العنوان',title),h('label',{class:'field'},'الرسالة',body),send,output);
    let sending=false;
    form.addEventListener('submit',async e=>{e.preventDefault();if(sending||!form.reportValidity())return;sending=true;send.disabled=true;try{await api('/api/admin/notifications',{...(email.value.includes('@')?{email:email.value.trim()}:{phone:email.value.trim()}),title:title.value.trim(),body:body.value.trim()});output.textContent='وصلت الرسالة إلى صندوق الحساب.';form.reset();try{await refresh();}catch{output.textContent='وصلت الرسالة إلى صندوق الحساب. تعذر تحديث العرض؛ استخدم تحديث الرسائل.';}}catch{output.textContent='تعذر الإرسال. راجع رقم الحساب والاتصال.';}finally{sending=false;send.disabled=false;}});
    host.append(form);
  }
}
export function installPreferences(renderSession=()=>{}){
  const params=new URLSearchParams(location.search);
  const parts=location.pathname.split('/').filter(Boolean);
  const shared=parts[0]==='live'||(parts[0]==='e'&&['scan','guest'].includes(parts[2]))||
    ((!parts.length||parts[0]==='e')&&(params.get('kiosk')==='1'||params.get('operator')==='1'));
  if(shared){applyGuestPreferences();return;}
  function studioChanged(token){
    if(!document.querySelector('.admin-layout')||!sessionChanged(token))return false;
    location.reload();
    return true;
  }
  const launcher=button('المظهر والإشعارات',async()=>{
    const host=h('div',{});const dialog=modal('إعدادات التطبيق',host);
    dialog.querySelector('header button')?.setAttribute('aria-label','إغلاق الإعدادات');
    let user=null;
    try{const me=await api('/api/auth/me');if(studioChanged(me.csrf))return;if(!me.user.must_change_password){user=me.user;setCSRF(me.csrf,me.idle_timeout_seconds);}}catch(error){
      if(error.status!==401){
        if(dialog.isConnected)host.append(h('p',{role:'alert'},msg(error)),button('إغلاق وإعادة المحاولة',()=>dialog.close()));
        return;
      }
    }
    if(dialog.isConnected)await preferencePanel(host,{authenticated:!!user,user});
  },'btn secondary preferences-launcher');
  launcher.title='المظهر والإشعارات';
  const guide=document.getElementById('product-experience');
  const tools=h('div',{class:'app-tools',role:'group','aria-label':'أدوات التطبيق'},launcher,guide);
  // The app replaces its root on sign-in and on guest pass changes.
  function placeTools(){
    const host=document.querySelector(
      '.site-topbar:not(.brand-exhibition-topbar) .topbar-inner,.access-header,.plans-header,.sidebar,.login-art'
    )||document.body;
    if(tools.parentElement!==host)host.append(tools);
  }
  placeTools();
  new MutationObserver(placeTools).observe(document.getElementById('app'),{childList:true});
  document.addEventListener('display:connect', event=>{
    if(typeof event.detail==='function')event.detail({open:()=>launcher.click()});
  });
  let owner=null, generation=0;
  async function refreshBadge(){
    const request=++generation;
    if(document.hidden)return;
    if(!navigator.onLine){renderSession('unknown');return;}
    let verified=false;
    try{
      const me=await api('/api/auth/me');
      if(generation!==request||studioChanged(me.csrf))return;
      if(!me.user?.id)throw new Error('SESSION_INVALID');
      verified=true;
      renderSession('signed-in',me.user);
      if(me.user.must_change_password)throw new Error('PASSWORD_CHANGE_REQUIRED');
      if(owner!==me.user.id){
        const next=await api('/api/account/preferences');
        if(generation!==request)return;
        config=next;apply();owner=me.user.id;
      }
      if(!config.notifications_enabled){delete launcher.dataset.unread;launcher.textContent='المظهر والإشعارات';launcher.setAttribute('aria-label','المظهر والإشعارات');return;}
      const result=await api('/api/account/notifications');
      if(generation!==request)return;
      const unread=result.items.filter(item=>!item.read_at).length;
      if(unread)launcher.dataset.unread=String(unread);else delete launcher.dataset.unread;
      launcher.textContent=unread?'الإشعارات ('+unread+') · الإعدادات':'المظهر والإشعارات';
      launcher.setAttribute('aria-label',unread?'لديك '+unread+' رسالة غير مقروءة. افتح الإعدادات':'المظهر والإشعارات');
    }catch(error){
      if(generation!==request)return;
      if(error.status===401){
        renderSession('guest');
        if(document.querySelector('.admin-layout')){location.reload();return;}
      }else if(!verified)renderSession('unknown');
      if(error.status===401 || error.message==='PASSWORD_CHANGE_REQUIRED'){owner=null;applyGuestPreferences();}
      delete launcher.dataset.unread;
      launcher.textContent='المظهر والإشعارات';launcher.setAttribute('aria-label','المظهر والإشعارات');}
  }
  refreshBadge();
  setInterval(refreshBadge,45000);
  document.addEventListener('visibilitychange',refreshBadge);
  document.addEventListener('eventna:notifications',refreshBadge);
  window.addEventListener('pageshow',event=>{if(event.persisted)refreshBadge();});
  window.addEventListener('online',refreshBadge);
  window.addEventListener('offline',refreshBadge);
}
