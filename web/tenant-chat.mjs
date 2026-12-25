import {recoveryControl,recoveryQueue} from './chat-recovery.mjs';
import {api,apiFile,confirmReceivedBlob,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';
import {messageModerationActions,renderChatModeration,showOwnChatReports} from './chat-moderation.mjs';
export async function tenantChatPage(main,id,userId){
  const base='/api/account/tenants/'+encodeURIComponent(id),data=await api(base),owner=data.tenant.role==='owner';
  const status=h('p',{role:'status'}),rooms=h('section',{class:'access-form'}),feed=h('section',{class:'access-form'}),manage=h('section',{class:'access-form'});
  let selected=null,cursor=0,moderationCursor=0,generation=0,sendKey=newRequestKey(),roomOffset=0,fileCursor='',searchCursor=0,searchTerm='',searchRequest=0,filesRequest=0;
  const messageNodes=new Map(),archivePanel=h('div'),composer=h('div');
  let archiveRevision=-1,archived=false;
  let archiveControls='';
  function showArchive(room,g,rid,delegated=false,people=[],saved=null,request=null,continued=false,target=null,recovery=null,pause=null){
    if(!room.event_id||room.archive_revision<archiveRevision)return;
    const candidates=owner?data.members.filter(m=>m.user_id!==userId&&people.some(p=>p.user_id===m.user_id)):[];
    const controls=JSON.stringify([delegated,saved,request,continued,target,recovery,pause,candidates.map(m=>m.user_id)]);
    if(room.archive_revision===archiveRevision&&controls===archiveControls)return;
    archiveControls=controls;
    title.textContent=roomTitle(room);
    archiveRevision=room.archive_revision;
    archived=room.archived;
    composer.hidden=archived;
    for(const box of messages.querySelectorAll('[data-chat-upload]'))box.hidden=archived;
    archivePanel.replaceChildren();
    if(archived)archivePanel.append(h('p',{role:'status'},'الغرفة مؤرشفة للقراءة منذ '+new Date(room.archive_changed_at).toLocaleString('ar')+'. يبقى البحث والتنزيل والإبلاغ متاحًا للمشاركين.'));
    if(continued){
      archivePanel.append(h('p',{},'أُنشئت غرفة متابعة مستقلة. يبقى هذا الأرشيف للقراءة فقط.'));
      if(target)archivePanel.append(button('الانتقال إلى غرفة المتابعة',async()=>{
        if(!current(g,rid))return;
        clearRoom();selected=target;filter.input.value='';status.textContent='';
        await Promise.all([list(),poll(),loadFiles(true)]);
        if(selected===target)participants();
      }));
      return;
    }
    if(recovery||pause)archivePanel.append(recoveryControl({state:recovery,pause,path:path(rid),
      current:()=>current(g,rid)&&archiveRevision===room.archive_revision&&archiveControls===controls,poll,status}));
    if(request){
      const toggle=button(request.requested?'سحب طلب غرفة المتابعة':'طلب غرفة جديدة مع المالك',async()=>{
        if(!current(g,rid)||room.archive_revision!==archiveRevision)return;
        if(!confirm(request.requested?'سحب طلبك قبل قبول المالك؟':
          'سيظهر للمالك اسمك والفعالية لفتح غرفة فارغة لكما. لن تظهر له محادثتك القديمة. هل توافق؟'))return;
        toggle.disabled=true;
        try{
          const next=await api(path(rid)+'/continuation',{...request,requested:!request.requested},'PUT');
          if(current(g,rid)){
            showArchive(room,g,rid,false,people,null,next,false,null,recovery);
            invalidateRequests();
          }
        }catch(e){if(current(g,rid)){status.textContent=msg(e);await poll();}}
        finally{toggle.disabled=false;}
      },'btn secondary');
      archivePanel.append(h('p',{},request.requested?'طلب المتابعة بانتظار المالك.':
        request.revision?'لا يوجد طلب قائم. يمكنك تقديم طلب جديد بموافقة مستقلة.':
        'المالك خارج الأرشيف ولا يوجد تفويض صالح. يمكنك اقتراح غرفة مستقلة.'),toggle);
    }
    if(owner||delegated){
      const delegate=selectField('تفويض إعادة الفتح بعد نقل الملكية',[['','دون تفويض'],...candidates.map(m=>[m.user_id,m.name])],candidates.some(m=>m.user_id===saved)?saved:'');
      if(candidates.length||saved)archivePanel.append(delegate.node,h('p',{},'اختياري لمرة واحدة إذا انتقلت الملكية التالية إلى غير مشارك. لا يمنح المالك الجديد حق القراءة.'));
      if(owner&&archived&&(candidates.length||saved)){
        if(saved&&!candidates.some(m=>m.user_id===saved))archivePanel.append(h('p',{},'المفوّض السابق غير متاح. يمكنك سحب التفويض أو تغييره.'));
        archivePanel.append(button('حفظ تفويض إعادة الفتح',async()=>{
          if(!current(g,rid)||room.archive_revision!==archiveRevision)return;
          const next=delegate.input.value||null;
          if(!confirm(next?'حفظ التفويض للمشارك المحدد مع بقاء الأرشفة؟':'سحب التفويض مع بقاء الأرشفة؟'))return;
          try{
            const result=await api(path(rid)+'/archive',{revision:room.archive_revision,archived:true,reopen_delegate_id:next},'PUT');
            if(!current(g,rid))return;
            showArchive(result.room,g,rid,false,people,next);
            status.textContent=next?'تم حفظ التفويض.':'تم سحب التفويض.';
          }catch(e){error(e,g,rid);}
        },'btn secondary'));
      }
      if(delegated)archivePanel.append(h('p',{},'فُوّضت بإعادة الفتح لهذه الأرشفة فقط. لن يُضاف المالك إلى الغرفة.'));
      const action=button(archived?'إعادة فتح غرفة الفعالية':'أرشفة غرفة الفعالية',async()=>{
        if(!current(g,rid)||room.archive_revision!==archiveRevision)return;
        const target=room.archived?'':delegate.input.value;
        if(target&&!confirm('تفويض '+delegate.input.selectedOptions[0].textContent+' بإعادة فتح الغرفة بعد انتقال الملكية إلى غير مشارك؟'))return;
        if(!confirm(room.archived?'السماح للمشاركين الحاليين بالكتابة مجددًا؟':'إيقاف الرسائل والمرفقات الجديدة وإضافة مشاركين مع الاحتفاظ بالسجل؟'))return;
        try{
          const result=await api(path(rid)+'/archive',{revision:room.archive_revision,archived:!room.archived,...(target?{reopen_delegate_id:target}:{})},'PUT');
          if(!current(g,rid))return;
          showArchive(result.room,g,rid,false,people,target||null);
          status.textContent=archived?'تمت الأرشفة مع حفظ السجل.':'أعيد فتح الغرفة.';
          await list();
        }catch(e){error(e,g,rid);}
      },'btn secondary');
      archivePanel.append(action);
      participants();
    }
  }
  const inFlight=new Set(),text=field('نص الرسالة','textarea','',{maxlength:5000,required:true});
  text.input.addEventListener('input',()=>{sendKey=newRequestKey();});
  const messages=h('div',{'aria-live':'polite'}),title=h('h2',{},'اختر محادثة'),liveBadge=h('p',{class:'muted small',role:'status'},''),files=h('div'),results=h('div');
  const names=new Map(data.members.map(m=>[m.user_id,m.name]));
  const roomTitle=room=>room.event_id?(room.archived?'مؤرشفة · ':'')+room.name+' · فعالية '+room.event_id+' · داخل المنصة فقط':room.name;
  const path=rid=>base+'/chat/rooms/'+encodeURIComponent(rid);
  const current=(g,rid)=>g===generation&&rid===selected&&main.isConnected;
  let roomSocket=null,roomStream=null,wsReconnect=null;
  function closeSocket(){
    if(wsReconnect){clearTimeout(wsReconnect);wsReconnect=null;}
    if(roomSocket){try{roomSocket.onclose=null;roomSocket.onmessage=null;roomSocket.onerror=null;roomSocket.close();}catch{}roomSocket=null;}
    if(roomStream){try{roomStream.close();}catch{}roomStream=null;}
    liveBadge.textContent='';
  }
  function connectSse(rid,g){
    if(typeof EventSource!=='function'||!current(g,rid)){liveBadge.textContent='تحديث تلقائي (HTTP)';return;}
    try{
      const es=new EventSource(path(rid)+'/stream');
      roomStream=es;
      es.onopen=()=>{if(current(g,rid))liveBadge.textContent='متصل لحظيًا (بث مباشر)';};
      es.onmessage=ev=>{
        if(!current(g,rid))return;
        try{const payload=JSON.parse(ev.data);if(payload?.type==='message')void poll();}catch{}
      };
      es.onerror=()=>{
        if(roomStream===es){try{es.close();}catch{}roomStream=null;}
        if(current(g,rid))liveBadge.textContent='تحديث تلقائي (HTTP)';
      };
    }catch{liveBadge.textContent='تحديث تلقائي (HTTP)';}
  }
  function connectSocket(rid,g){
    closeSocket();
    if(!current(g,rid))return;
    if(typeof WebSocket!=='function'){connectSse(rid,g);return;}
    const proto=location.protocol==='https:'?'wss:':'ws:';
    const wsUrl=proto+'//'+location.host+path(rid)+'/ws';
    let opened=false;
    try{
      const ws=new WebSocket(wsUrl);
      roomSocket=ws;
      ws.onopen=()=>{opened=true;if(current(g,rid))liveBadge.textContent='متصل لحظيًا (WebSocket)';};
      ws.onmessage=ev=>{
        if(!current(g,rid))return;
        try{const payload=JSON.parse(ev.data);if(payload?.type==='message')void poll();}catch{}
      };
      ws.onerror=()=>{if(!opened&&current(g,rid)){if(roomSocket===ws)roomSocket=null;connectSse(rid,g);}};
      ws.onclose=()=>{
        if(roomSocket===ws)roomSocket=null;
        if(!current(g,rid))return;
        if(!opened){connectSse(rid,g);return;}
        liveBadge.textContent='تحديث تلقائي (HTTP)';
        wsReconnect=setTimeout(()=>{if(current(g,rid))connectSocket(rid,g);},5000);
      };
    }catch{connectSse(rid,g);}
  }
  function clearRoom(){closeSocket();archiveRevision=-1;archived=false;archivePanel.replaceChildren();composer.hidden=false;generation++;selected=null;cursor=0;moderationCursor=0;messageNodes.clear();messages.replaceChildren();files.replaceChildren();results.replaceChildren();manage.replaceChildren();text.input.value='';sendKey=newRequestKey();title.textContent='اختر محادثة';fileMore.hidden=true;searchMore.hidden=true;query.input.value='';searchTerm='';searchCursor=0;fileCursor='';}
  function error(e,g,rid){if(!current(g,rid))return;if(['CHAT_EVENT_ARCHIVED','CHAT_ARCHIVE_CHANGED'].includes(e.message)){
      status.textContent='تغيرت حالة الأرشفة. راجع الحالة الحالية قبل تكرار الإجراء.';
      void poll();return;
    }
    status.textContent=msg(e);if([401,403,404].includes(e.status)){
    clearRoom();invalidateRequests();
    listRequest++;rooms.replaceChildren();
    if(e.status===404)list().catch(err=>{status.textContent=msg(err);});
  }}
  async function download(file,g,rid){
    try{const response=await apiFile(path(rid)+'/files/'+encodeURIComponent(file.id),undefined,false,'GET',{receipt:Boolean(globalThis.crypto?.subtle)});
      const blob=await response.blob();if(!current(g,rid))return;
      const url=URL.createObjectURL(blob),a=h('a',{href:url,download:file.filename});a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
      const confirmed=await confirmReceivedBlob(base,response,blob);
      if(current(g,rid))status.textContent=confirmed?'تأكد وصول الملف كاملًا إلى المتصفح.':'بدأ التنزيل دون تأكيد استلام مستقل.';
    }catch(e){error(e,g,rid);}
  }
  async function loadFiles(reset=false){
    if(!selected)return;const g=generation,rid=selected,after=reset?'':fileCursor,request=++filesRequest;
    try{const result=await api(path(rid)+'/files?limit=50&after='+encodeURIComponent(after));if(!current(g,rid)||request!==filesRequest)return;
      if(reset)files.replaceChildren();
      for(const file of result.files)files.append(h('p',{},button('تنزيل '+file.filename+' ('+file.size+' بايت)',()=>download(file,g,rid),'btn secondary')));
      if(reset&&!result.files.length)files.append(h('p',{},'لا توجد مرفقات.'));
      fileCursor=result.next_cursor;fileMore.hidden=!result.has_more;
    }catch(e){error(e,g,rid);}
  }
  function messageCard(m,g,rid,attach=false){
    const card=h('article',{class:'card'},h('strong',{},names.get(m.author_id)||m.author_id),h('p',{},m.hidden?'أُخفيت هذه الرسالة بعد مراجعة بلاغ.':m.body),h('small',{},new Date(m.created_at).toLocaleString('ar')));
    card.append(messageModerationActions({tenantId:id,roomId:rid,message:m,userId,isCurrent:()=>current(g,rid),onChange:async()=>{if(current(g,rid)){status.textContent='تم حفظ طلب المراجعة.';await poll();}}}));
    if(attach&&!m.hidden&&m.author_id===userId){
      const file=field('إرفاق ملف بالرسالة','file','',{accept:'.txt,.png,.jpg'});let key=newRequestKey();
      file.input.addEventListener('change',()=>{key=newRequestKey();});
      const box=h('div',{'data-chat-upload':'',hidden:archived});
      card.append(box);
      box.append(file.node,button('رفع المرفق',async()=>{
        const chosen=file.input.files[0];if(!chosen||!current(g,rid))return;
        if(!chosen.size||chosen.size>2097152){status.textContent='اختر ملفًا لا يتجاوز 2 ميغابايت.';return;}
        const ext=chosen.name.toLowerCase().split('.').pop(),type={txt:'text/plain',png:'image/png',jpg:'image/jpeg'}[ext];
        if(!type){status.textContent='الأنواع المسموحة: TXT وPNG وJPG.';return;}
        try{const uploadKey=key,params=new URLSearchParams({filename:chosen.name,media_type:type,request_key:uploadKey});
          await apiFile(path(rid)+'/messages/'+encodeURIComponent(m.id)+'/files?'+params,chosen);
          if(!current(g,rid))return;if(key===uploadKey){file.input.value='';key=newRequestKey();}status.textContent='تم إرفاق الملف.';await loadFiles(true);
        }catch(e){error(e,g,rid);}
      },'btn secondary'));
    }return card;
  }
  async function poll(){
    if(!selected||inFlight.has(generation))return;const g=generation,rid=selected;inFlight.add(g);
    try{const result=await api(path(rid)+'?after='+cursor+'&after_moderation='+moderationCursor+'&limit=100');if(!current(g,rid))return;
      showArchive(result.room,g,rid,result.delegated_reopen,result.participants,result.reopen_delegate_id,result.continuation,result.continued,result.continuation_room_id,result.recovery,result.pause_recovery);
      if((result.room.archive_revision??-1)>=archiveRevision)title.textContent=roomTitle(result.room);
      for(const m of result.messages){const card=messageCard(m,g,rid,true),previous=messageNodes.get(m.id);if(previous)previous.replaceWith(card);else messages.append(card);messageNodes.set(m.id,card);}cursor=result.next_cursor;
      for(const m of result.moderation_changes||[]){const previous=messageNodes.get(m.id);if(previous){const card=messageCard(m,g,rid,true);previous.replaceWith(card);messageNodes.set(m.id,card);}}
      moderationCursor=result.next_moderation_cursor??moderationCursor;
      if(result.moderation_changes?.length){searchRequest++;results.replaceChildren();searchCursor=0;searchMore.hidden=true;files.replaceChildren();fileCursor='';filesRequest++;await loadFiles(true);if(!current(g,rid))return;}
      if(cursor)await api(path(rid)+'/read',{sequence:cursor},'PUT');
    }catch(e){error(e,g,rid);}finally{inFlight.delete(g);}
  }
  let listRequest=0;
  const filter=selectField('حالة المحادثات',[['','كل المحادثات'],['false','غير مؤرشفة'],['true','مؤرشفة']],'');
  filter.input.addEventListener('change',()=>{rooms.replaceChildren();list().catch(e=>{status.textContent=msg(e);});});
  async function list(reset=true){
    const request=++listRequest,scope=filter.input.value;
    const result=await api(base+'/chat/rooms?offset='+(reset?0:roomOffset)+'&limit=30'+(scope?'&archived='+scope:''));
    if(request!==listRequest)return;
    if(reset){roomOffset=0;rooms.replaceChildren(h('h2',{},'المحادثات'));}
    rooms.querySelector('[data-more]')?.remove();
    if(reset&&!result.rooms.length)rooms.append(h('p',{},scope?'لا توجد محادثات مطابقة.':'لا توجد محادثات تشارك فيها.'));
    for(const room of result.rooms)rooms.append(button(roomTitle(room),async()=>{clearRoom();selected=room.id;status.textContent='';connectSocket(room.id,generation);await Promise.all([poll(),loadFiles(true)]);participants();},'btn secondary'));
    roomOffset+=result.rooms.length;
    if(result.has_more){const more=button('محادثات إضافية',()=>list(false),'btn secondary');more.dataset.more='true';rooms.append(more);}
  }
  function participants(){
    manage.replaceChildren();if(!owner||!selected)return;
    const g=generation,rid=selected,person=selectField('عضو المحادثة',data.members.map(m=>[m.user_id,m.name]),data.members[0]?.user_id);
    async function change(remove){try{await api(path(rid)+'/participants/'+person.input.value,remove?undefined:{},remove?'DELETE':'PUT');if(current(g,rid)){await poll();if(current(g,rid))status.textContent=remove?'تمت إزالة العضو.':'تمت إضافة العضو.';}}catch(e){error(e,g,rid);}}
    manage.append(h('h2',{},'مشاركو المحادثة'),person.node);
    if(!archived)manage.append(button('إضافة إلى المحادثة',()=>change(false)));
    manage.append(button('إزالة من المحادثة',()=>change(true),'btn secondary'));
  }
  const query=field('البحث في المحادثة','search','',{maxlength:200});
  async function search(reset=true){
    if(!selected)return;const g=generation,rid=selected,term=reset?query.input.value.trim():searchTerm,request=++searchRequest;if(!term)return;
    try{const result=await api(path(rid)+'/search?'+new URLSearchParams({q:term,after:reset?0:searchCursor,limit:30}));if(!current(g,rid)||request!==searchRequest)return;
      if(reset){results.replaceChildren();searchTerm=term;}
      for(const m of result.messages)results.append(messageCard(m,g,rid));
      if(reset&&!result.messages.length)results.append(h('p',{},'لا توجد نتائج.'));
      searchCursor=result.next_cursor;searchMore.hidden=!result.has_more;
    }catch(e){error(e,g,rid);}
  }
  const fileMore=button('مرفقات إضافية',()=>loadFiles(false),'btn secondary'),searchMore=button('نتائج إضافية',()=>search(false),'btn secondary');fileMore.hidden=true;searchMore.hidden=true;
  composer.append(text.node,button('إرسال الرسالة',async()=>{
    if(!selected||!text.input.reportValidity())return;const g=generation,rid=selected,key=sendKey,value=text.input.value;
    try{await api(path(rid)+'/messages',{body:value,request_key:key});if(!current(g,rid))return;if(sendKey===key){text.input.value='';sendKey=newRequestKey();}await poll();}catch(e){error(e,g,rid);}
  }));
  feed.append(title,liveBadge,archivePanel,button('حالة بلاغاتي',()=>selected?showOwnChatReports({tenantId:id,roomId:selected,isCurrent:(()=>{const g=generation,rid=selected;return()=>current(g,rid);})()}):undefined,'btn secondary'),messages,composer,h('h3',{},'المرفقات الخاصة'),h('p',{},'أرفق الملفات برسائلك بعد إرسالها. TXT وPNG وJPG فقط، حتى 2 ميغابايت وخمسة ملفات لكل رسالة.'),button('تحديث المرفقات',()=>loadFiles(true),'btn secondary'),files,fileMore,query.node,button('بحث',()=>search(true),'btn secondary'),results,searchMore);
  main.replaceChildren(h('a',{href:'/account/tenants/'+encodeURIComponent(id)},'العودة إلى المساحة'),h('h1',{},'محادثات المساحة'),h('p',{},'تتحدث الرسائل تلقائيًا عند الاتصال. لا تصل رسائل الغرفة إلا إلى المشاركين المخولين.'),status,filter.node,button('تحديث المحادثات',()=>list(),'btn secondary'),rooms,feed,manage);
  if(owner)main.append(recoveryQueue(base));
  const requests=h('div'),requestNotice=h('p',{role:'status'});
  const requestEvent=field('معرّف الفعالية للمتابعة','search','',{maxlength:64});
  const requester=owner?selectField('تصفية طلبات المتابعة حسب المشارك',
    [['','كل المشاركين'],...data.members.map(m=>[m.user_id,m.name])],''):null;
  let inboxVersion=0;
  function invalidateRequests(){
    inboxVersion++;requests.replaceChildren();requestNotice.textContent='';
  }
  requestEvent.input.addEventListener('input',invalidateRequests);
  requester?.input.addEventListener('change',invalidateRequests);
  {
    async function loadRequests(after=''){
      const version=++inboxVersion;
      requestNotice.textContent='جارٍ التحقق من الطلبات…';
      try{
        const params=new URLSearchParams({after});
        if(requestEvent.input.value.trim())params.set('event_id',requestEvent.input.value.trim());
        if(requester?.input.value)params.set('requester',requester.input.value);
        const page=await api(base+'/chat/continuations'+(owner?'':'/mine')+'?'+params);
        if(version!==inboxVersion)return;
        if(!after)requests.replaceChildren();
        requests.querySelector('[data-more]')?.remove();
        requestNotice.textContent=page.items.length||after?'':'لا توجد طلبات متابعة متاحة.';
        for(const item of page.items){
          if(!owner){
            const open=button('فتح الأرشيف الأصلي',async()=>{
              clearRoom();selected=item.room_id;status.textContent='';
              await Promise.all([poll(),loadFiles(true)]);
            },'btn secondary');
            const withdraw=button('سحب هذا الطلب',async()=>{
              if(!confirm('سحب طلبك قبل قبول المالك؟'))return;
              withdraw.disabled=true;
              try{
                await api(path(item.room_id)+'/continuation',item.withdrawal,'PUT');
                if(selected===item.room_id)await poll();
                await loadRequests();
              }catch(e){
                await loadRequests();
                requestNotice.textContent=[404,409].includes(e.status)?
                  'تغيّر الطلب أو انتهت المشاركة. راجع الطلبات الحالية.':msg(e);
              }finally{withdraw.disabled=false;}
            },'btn secondary');
            requests.append(h('div',{},h('p',{},item.name+' · فعالية '+item.event_id+
              ' · '+new Date(item.changed_at).toLocaleString('ar')),open,withdraw));
            continue;
          }
          const accept=button('قبول طلب المتابعة',async()=>{
            if(!confirm('فتح غرفة مستقلة لك ولصاحب الطلب فقط دون الاطلاع على الأرشيف؟'))return;
            accept.disabled=decline.disabled=true;
            try{
              const room=await api(base+'/chat/continuations/'+encodeURIComponent(item.id)+'/accept',{confirm_new_room:true});
              clearRoom();selected=room.id;filter.input.value='';
              await Promise.all([loadRequests(),list(),poll(),loadFiles(true)]);
              if(selected===room.id)participants();
            }catch(e){
              await loadRequests();
              requestNotice.textContent='تعذر قبول الطلب. راجع حالة الطلب والغرف الحالية.';
            }finally{accept.disabled=decline.disabled=false;}
          });
          const decline=button('رفض طلب المتابعة',async()=>{
            if(!confirm('رفض هذا الطلب دون فتح غرفة أو تعديل الأرشيف؟ يمكن للمشارك طلب المتابعة مجددًا.'))return;
            accept.disabled=decline.disabled=true;
            try{
              await api(base+'/chat/continuations/'+encodeURIComponent(item.id)+'/decline',{confirm_decline:true});
              await loadRequests();
            }catch(e){
              await loadRequests();
              requestNotice.textContent=[404,409].includes(e.status)?
                'انتهى الطلب أو تغيّرت حالته. راجع القائمة المحدثة.':
                'تعذر تأكيد الرفض. حدّث الطلبات قبل إعادة المحاولة.';
            }finally{accept.disabled=decline.disabled=false;}
          },'btn secondary');
          requests.append(h('div',{},h('p',{},(names.get(item.user_id)||'مشارك')+' · فعالية '+item.event_id+
            ' · '+new Date(item.changed_at).toLocaleString('ar')),accept,decline));
        }
        const next=owner?(page.has_more?page.items.at(-1).id:null):page.next_after;
        if(next){
          const more=button('طلبات متابعة إضافية',()=>loadRequests(next),'btn secondary');
          more.dataset.more='true';requests.append(more);
        }
      }catch(e){if(version===inboxVersion){requests.replaceChildren();requestNotice.textContent=msg(e);}}
    }
    main.append(h('section',{class:'access-form'},h('h2',{},owner?'طلبات متابعة المشاركين':'طلبات المتابعة المعلّقة'),
      requestEvent.node,...(owner?[requester.node]:[]),
      button(owner?'عرض طلبات المتابعة':'عرض طلباتي المعلّقة',()=>loadRequests(),'btn secondary'),
      button('مسح مرشحات المتابعة',()=>{
        requestEvent.input.value='';if(requester)requester.input.value='';
        invalidateRequests();return loadRequests();
      },'btn secondary'),requestNotice,requests));
  }
  if(owner){
    const orphanList=h('div'),notice=h('p',{role:'status'});
    let orphanRequest=0;
    async function listOrphans(after=''){
      const request=++orphanRequest;
      notice.textContent='جارٍ التحقق من الغرف…';
      try{
        const result=await api(base+'/chat/orphans?after='+encodeURIComponent(after));
        if(request!==orphanRequest)return;
        if(!after)orphanList.replaceChildren();
        orphanList.querySelector('[data-more]')?.remove();
        notice.textContent=result.rooms.length||after?'':'لا توجد غرف مؤرشفة دون مشاركين نشطين.';
        for(const item of result.rooms){
          const row=h('div',{},h('p',{},'الفعالية '+item.event_id+' · الغرفة '+item.room_id));
          const resume=button('إنشاء غرفة متابعة',async()=>{
            if(!confirm('إنشاء غرفة جديدة لك وحدك؟ تبقى الرسائل والمرفقات والمشاركات السابقة في الأرشيف.'))return;
            resume.disabled=true;
            try{
              const room=await api(path(item.room_id)+'/successor',{revision:item.archive_revision,confirm_new_room:true});
              clearRoom();selected=room.id;filter.input.value='';
              await Promise.all([list(),listOrphans(),poll(),loadFiles(true)]);
              if(selected===room.id)participants();
            }catch(e){notice.textContent=msg(e);resume.disabled=false;}
          });
          row.append(resume);orphanList.append(row);
        }
        if(result.has_more){
          const next=button('غرف إضافية دون مشاركين',()=>listOrphans(result.rooms.at(-1).room_id),'btn secondary');
          next.dataset.more='true';orphanList.append(next);
        }
      }catch(e){if(request===orphanRequest){orphanList.replaceChildren();notice.textContent=msg(e);}}
    }
    main.append(h('section',{class:'access-form'},h('h2',{},'متابعة الفعاليات المؤرشفة'),
      h('p',{},'عند غياب كل المشاركين النشطين يمكنك إنشاء غرفة فارغة للفعالية ثم دعوة الفريق. لا ينتقل أي سجل سابق.'),
      button('عرض الغرف دون مشاركين',()=>listOrphans(),'btn secondary'),notice,orphanList));
    const name=field('اسم المحادثة','text','',{required:true,maxlength:160}),members=data.members.map(m=>({id:m.user_id,input:h('input',{type:'checkbox',checked:m.user_id===userId}),name:m.name}));
    const event=selectField('ربط المحادثة بفعالية',[['','بدون فعالية']],'');
    let after='';
    const eventStatus=h('p',{role:'status'});
    const loadEvents=button('عرض فعاليات المساحة',async()=>{
      eventStatus.textContent='جارٍ تحميل الفعاليات…';
      try{
        const page=await api(base+'/chat/events?after='+encodeURIComponent(after));
        for(const item of page.events){
          event.input.append(h('option',{value:item.id},item.slug+' · '+item.id));
          after=item.id;
        }
        loadEvents.hidden=!page.has_more;
        loadEvents.textContent='فعاليات إضافية';
        eventStatus.textContent=after?'اختر فعالية من القائمة لربط الغرفة بها.':'لا توجد فعاليات مرتبطة بهذه المساحة.';
      }catch(e){eventStatus.textContent=msg(e);}
    },'btn secondary');
    const creation=h('section',{class:'access-form'},h('h2',{},'محادثة جديدة'),name.node,event.node,loadEvents,eventStatus,
      h('p',{},'ربط الفعالية دائم. يقتصر الوصول على المشاركين المحددين هنا داخل المنصة ما دامت الفعالية للمساحة. لا تضاف حسابات الضيوف ولا ترسل إشعارات خارجية.'),
      ...members.map(m=>h('label',{},m.input,m.name)));
    let roomKey=newRequestKey();creation.addEventListener('input',()=>{roomKey=newRequestKey();});
    creation.append(button('إنشاء المحادثة',async()=>{try{if(!name.input.reportValidity())return;await api(base+'/chat/rooms',{name:name.input.value,...(event.input.value?{event_id:event.input.value}:{}),participant_ids:members.filter(m=>m.input.checked).map(m=>m.id),request_key:roomKey});roomKey=newRequestKey();filter.input.value='';await list();}catch(e){status.textContent=msg(e);}}));main.append(creation);
  }
  const moderationHost=h('section',{class:'access-form'});main.append(moderationHost);
  await renderChatModeration(moderationHost,{tenantId:id,owner,onChange:()=>poll()});
  main.append(h('a',{href:'/account/tenants/'+encodeURIComponent(id)+'/channel-operations'},'القنوات وموافقة الإشعارات'));
  await list();const timer=setInterval(()=>{if(!main.isConnected){clearInterval(timer);clearRoom();return;}if(document.visibilityState==='visible')poll();},3000);window.addEventListener('pagehide',()=>{clearInterval(timer);clearRoom();},{once:true});
}
