// Loaded only on explicit account access. The host owns its login session.
export function connect(ui) {
  const {tr,node,button,show,snapshot,valid,apply,notify,product} = ui;
  let binding, timer, sending=false, queued=false, reading=false;
  const errorText = e => {
    if (e.status===401) return tr('سجّل الدخول إلى النظام ثم أعد المحاولة.','Sign in to the application and try again.');
    if (e.status===409) return tr('تغيّر الحساب أو النسخة. توقفت المزامنة، أعد قراءة النسخة.','Account or version changed. Sync paused. Read the saved copy again.');
    if (e.status===429) return tr('انتظر دقيقة ثم أعد المحاولة.','Please retry in a minute.');
    return tr('تعذّر الاتصال بالخدمة. تحقق من الجلسة والشبكة.','Service unavailable. Check your session and network.');
  };
  async function call(native, name, body) {
    if (native?.companion) return native.companion(name,body);
    const response=await fetch('/_companion/v1/'+name,{
      method:body?'POST':'GET', headers:{'Content-Type':'application/json','X-Companion':'1'},
      body:body ? JSON.stringify(body) : undefined, cache:'no-store',credentials:'same-origin',
      mode:'same-origin', redirect:'error',signal:AbortSignal.timeout(30000)
    });
    if (!response.ok) throw Object.assign(Error(),{status:response.status});
    return response.json();
  }
  async function read(native) {
    const state=await call(native,'state');
    if (state.product!==product || !/^[0-9a-f]{32}$/.test(state.viewer)) throw Error();
    // Keep using the system's existing display table when an adapter is available.
    const copy=native?.read ? await native.read() : state;
    if (!Number.isSafeInteger(copy.revision) || copy.revision<0 ||
        (copy.revision===0 ? copy.display!==null : !valid(copy.display))) throw Error();
    return {...state,revision:copy.revision,display:copy.display,native};
  }
  function stop() {
    clearInterval(timer);
    binding=null;
    queued=false;
  }
  function suspend(e,account) {
    if (binding!==account) return;
    stop();
    notify(errorText(e));
  }
  const same=(one,two)=>one&&two&&Object.keys(one).every(k=>one[k]===two[k]);
  async function push(account) {
    const display=snapshot();
    const result=account.native?.save ?
      await account.native.save(display,account.revision) :
      await call(account.native,'display',{viewer:account.viewer,display,revision:account.revision});
    if (result.revision!==account.revision+1 || !same(display,result.display)) throw Error();
    account.revision=result.revision;
    account.display=display;
  }
  async function changed() {
    const active=binding;
    if (!active) return;
    if (sending || reading) {queued=true;return;}
    sending=true;
    try {
      do {
        queued=false;
        if (!same(snapshot(),active.display)) await push(active);
      } while (queued && active===binding);
    } catch(e){suspend(e,active);}
    finally {sending=false;}
  }
  async function pull() {
    const active=binding;
    if (!active || reading || sending || document.hidden) return;
    reading=true;
    try {
      const next=await read(active.native);
      if (active!==binding) return;
      if (next.viewer!==active.viewer || next.revision<active.revision)
        throw Object.assign(Error(),{status:409});
      if (next.revision>active.revision) {
        if (queued) throw Object.assign(Error(),{status:409});
        Object.assign(active,next);
        apply(next.display);
        notify(tr('تم تحديث المظهر من حسابك.','Display updated from your account.'));
      }
    } catch(e){suspend(e,active);}
    finally {
      reading=false;
      if (queued) changed();
    }
  }
  document.addEventListener('visibilitychange',pull);
  window.addEventListener('pagehide',stop);
  function start(account) {
    stop();
    binding=account;
    timer=setInterval(pull,15000);
  }
  function command(text,key,run,cls) {
    const b=button(text,run,cls);
    b.dataset.cloud=key;
    return b;
  }
  function status() {
    const box=node('p');
    box.setAttribute('role','status');
    return box;
  }
  async function mount(host,live) {
    const state=status();
    state.textContent=tr('جارٍ التحقق من الحساب…','Checking your account…');
    host.replaceChildren(state);
    let native, account;
    document.dispatchEvent(new CustomEvent('display:connect',{detail:value=>{native=value;}}));
    document.dispatchEvent(new CustomEvent('companion:connect',{detail:value=>{native=value;}}));
    const retry=command(tr('إعادة القراءة','Read again'),'retry',()=>show('cloud'));
    function failed(e) {
      if (binding?.viewer===account?.viewer) stop();
      if (!live()) return;
      state.textContent=errorText(e);
      host.replaceChildren(state,retry);
    }
    try {
      if (sending || reading) throw Error();
      account=await read(native);
      if (!live()) return;
      if (binding && account.viewer!==binding.viewer) stop();
    } catch(e) {failed(e);return;}
    const viewer=account.viewer;
    const request=(action,data={})=>call(native,action,{...data,viewer});
    const tabs=node('div',null,'cloud-actions');
    const work=node('div');
    const select=(name,render)=>{
      work.replaceChildren();
      for(const item of tabs.children) item.setAttribute('aria-pressed',String(item.dataset.cloud===name));
      render();
    };
    function add(label,id,fn){
      tabs.append(command(label,id,()=>select(id,fn)));
    }
    function sync(){
      const active=binding?.viewer===viewer;
      const intro=node('p',tr('المزامنة تخص إعدادات العرض فقط، وتستمر في هذا التبويب حتى إيقافها أو إعادة التحميل.','Only display settings sync. Sync lasts in this tab until stopped or reloaded.'));
      const actions=node('div',null,'cloud-actions');
      const result=status();
      const current=active ? binding : account;
      result.textContent=active ? tr('المزامنة مفعّلة','Sync is on') :
        current.display ? tr('توجد نسخة محفوظة في حسابك.','A saved display is available.') :
        tr('لا توجد نسخة في الحساب بعد.','No saved display yet.');
      const use=async(publish)=>{
        if(sending || reading) return;
        for(const b of actions.children)b.disabled=true;
        try {
          const fresh=await read(native);
          if (!live() || !actions.isConnected) return;
          if (fresh.viewer!==viewer || fresh.revision!==account.revision) throw Object.assign(Error(),{status:409});
          if (publish) await push(fresh);
          if (!live() || !actions.isConnected) return;
          account=fresh;
          start(account);
          if(!publish)apply(account.display);
          notify(tr('تم تفعيل المزامنة','Sync enabled'));
          show('cloud');
        } catch(e){failed(e);}
      };
      if(active) actions.append(command(tr('إيقاف المزامنة','Stop syncing'),'stop',()=>{stop();show('cloud');}));
      else {
        if (current.display) {
          const d=current.display;
          work.append(node('p',[d.language,d.font,d.size+'%',d.theme,d.color,
            d.motion?tr('حركة مخفّضة','Reduced motion'):tr('حركة عادية','Normal motion')].join(' · '),'feed'));
          actions.append(command(tr('استخدام نسخة الحساب والمزامنة','Apply account copy and sync'),'pull',()=>use(false),'primary'));
        }
        actions.append(command(tr('حفظ مظهر هذا الجهاز والمزامنة','Save this display and sync'),'push',()=>use(true),current.display?'':'primary'));
      }
      actions.append(retry);
      work.append(result,intro,actions);
    }
    function chat(ai) {
      if (ai && !account.model) {
        work.append(node('p',tr('النموذج غير مهيأ على الخادم. يمكنك استخدام دليل الأسئلة المحلي.','The server model is not configured. You can use the local guide.')),
          button(tr('فتح الدليل','Open guide'),()=>show('chat')));
        return;
      }
      if(!ai && !account.support) {
        work.append(node('p',tr('لم تُحدّد جهة دعم لهذا الحساب بعد.','No support operator has been assigned for this account.')));
        return;
      }
      const note=node('p',ai ?
        tr('يعالج نموذج النظام سؤالك ويختار إجابة من دليل الخدمة. لا يُحفظ السؤال في صندوق الدعم.','The system model chooses an answer from the guide. Questions are not added to your support thread.') :
        tr('يُحفظ الحوار في حسابك ويطّلع عليه فريق الدعم المخوّل. لا تشارك بيانات شخصية أو مالية.','Messages are stored for your account and authorized support staff. Do not share personal or payment details.'));
      const form=node('form'), input=node('input'), log=node('div',null,'log'), feedback=status();
      const send=node('button',tr('إرسال','Send'),'primary');
      input.placeholder=ai?tr('اسأل عن خدمة…','Ask about a service…'):tr('رسالتك…','Your message…');
      input.setAttribute('aria-label',input.placeholder);
      input.maxLength=ai?320:800; input.required=true; input.autocomplete='off';
      send.type='submit'; log.setAttribute('role','log');
      const roomPicker=node('select');
      roomPicker.setAttribute('aria-label',tr('صندوق الدعم','Support inbox'));
      let room=viewer, last=0, draft, refreshing=false;
      const staff=account.staff && !ai;
      const visible=()=>live() && form.isConnected;
      function line(text,mine){
        log.append(node('div',text,mine?'mine':'reply'));
        while(log.childElementCount>60)log.firstElementChild.remove();
        log.scrollTop=log.scrollHeight;
      }
      async function refresh(){
        if (!visible() || refreshing || document.hidden) return;
        refreshing=true;
        try {
          if(staff){
            const {rooms}=await request('inbox');
            if (!visible()) return;
            if (!rooms.includes(room)) {
              room=rooms[0];
              last=0;
              log.replaceChildren();
              input.value='';
              draft=null;
            }
            roomPicker.replaceChildren(...rooms.map(id=>new Option('#'+id.slice(0,10),id)));
            if(room)roomPicker.value=room;
            form.hidden=!room;
            feedback.textContent=room?'':tr('لا توجد محادثات بعد.','No conversations yet.');
            if(!room) return;
          }
          const selected=room;
          const {items}=await request('history',{room:selected});
          if(!visible() || room!==selected)return;
          for(const item of items)if(item.id>last){
            line(item.text,item.support===staff);last=item.id;
          }
        } catch(e){if(visible())failed(e);}
        finally{refreshing=false;}
      }
      form.onsubmit=async e=>{
        e.preventDefault();
        const text=input.value.trim();
        if (!text || send.disabled || !room) return;
        if(/(?:\d[ -]?){12,}|\S+@\S+\.\S+|(?:password|كلمة المرور)\s*[:=]/i.test(text)){
          feedback.textContent=tr('احذف البيانات الحساسة قبل الإرسال.','Remove sensitive details before sending.');return;
        }
        input.disabled=send.disabled=roomPicker.disabled=true;
        feedback.textContent=tr('جارٍ الإرسال…','Sending…');
        try{
          if(ai){
            const result=await request('ask',{text,language:snapshot().language});
            if(!visible())return;
            line(text,true);
            line(result.answer,false);
            log.append(button(result.source,()=>show(result.target)));
            log.scrollTop=log.scrollHeight;
          } else {
            if(!draft || draft.text!==text || draft.room!==room) draft={text,room,clientId:crypto.randomUUID()};
            await request('message',draft);
            draft=null;
            await refresh();
          }
          feedback.textContent=''; input.value='';
        }catch(e){
          if([401,403,409].includes(e.status))failed(e);
          else feedback.textContent=errorText(e);
        }finally{input.disabled=send.disabled=roomPicker.disabled=false;if(visible())input.focus();}
      };
      roomPicker.onchange=()=>{
        room=roomPicker.value;last=0;input.value='';draft=null;log.replaceChildren();refresh();
      };
      work.append(note);
      if(staff){work.append(roomPicker);form.hidden=true;}
      form.append(input,send);
      work.append(log,form,feedback);
      if(!ai){
        refresh();
        const poll=setInterval(()=>visible()?refresh():clearInterval(poll),4000);
      }
    }
    add(tr('المزامنة','Sync'),'sync',sync);
    add(tr('المساعد الذكي','AI assistant'),'ai',()=>chat(true));
    add(account.staff?tr('صندوق الدعم','Support inbox'):tr('دعم مباشر','Support chat'),'support',()=>chat(false));
    host.replaceChildren(tabs,work);
    select('sync',sync);
  }
  return {mount,changed,stop};
}
