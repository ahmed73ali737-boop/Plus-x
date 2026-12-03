import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';
export async function tenantChatPage(main,id,userId){
  const base='/api/account/tenants/'+encodeURIComponent(id),data=await api(base),owner=data.tenant.role==='owner';
  const status=h('p',{role:'status'}),rooms=h('section',{class:'access-form'}),feed=h('section',{class:'access-form'}),manage=h('section',{class:'access-form'});
  let selected=null,cursor=0,loading=false,generation=0,sendKey=newRequestKey();
  const text=field('نص الرسالة','textarea','',{maxlength:5000,required:true});
  text.input.addEventListener('input',()=>{sendKey=newRequestKey();});
  const messages=h('div',{'aria-live':'polite'}),title=h('h2',{},'اختر محادثة');
  const names=new Map(data.members.map(m=>[m.user_id,m.name]),data.members[0]?.user_id);
  async function poll(){
    if(!selected||loading)return;loading=true;const current=generation,rid=selected;
    try{
      const result=await api(base+'/chat/rooms/'+rid+'?after='+cursor+'&limit=100');
      if(current!==generation)return;
      title.textContent=result.room.name;
      for(const m of result.messages)messages.append(h('article',{class:'card'},h('strong',{},names.get(m.author_id)||m.author_id),h('p',{},m.body),h('small',{},new Date(m.created_at).toLocaleString('ar'))));
      cursor=result.next_cursor;
      if(cursor)await api(base+'/chat/rooms/'+rid+'/read',{sequence:cursor},'PUT');
      status.textContent='';
    }catch(e){if(current===generation){status.textContent=msg(e);if([403,404].includes(e.status)){messages.replaceChildren();selected=null;}}}
    finally{loading=false;}
  }
  async function list(){
    const result=await api(base+'/chat/rooms');rooms.replaceChildren(h('h2',{},'المحادثات'));
    if(!result.rooms.length)rooms.append(h('p',{},'لا توجد محادثات تشارك فيها.'));
    for(const room of result.rooms)rooms.append(button(room.name,async()=>{generation++;selected=room.id;cursor=0;messages.replaceChildren();await poll();await participants();},'btn secondary'));
  }
  async function participants(){
    manage.replaceChildren();if(!owner||!selected)return;
    const rid=selected,person=selectField('عضو المحادثة',data.members.map(m=>[m.user_id,m.name]),data.members[0]?.user_id);
    manage.append(h('h2',{},'مشاركو المحادثة'),person.node,button('إضافة إلى المحادثة',async()=>{await api(base+'/chat/rooms/'+rid+'/participants/'+person.input.value,{},'PUT');status.textContent='تمت إضافة العضو.';}),button('إزالة من المحادثة',async()=>{await api(base+'/chat/rooms/'+rid+'/participants/'+person.input.value,undefined,'DELETE');await poll();status.textContent='تمت إزالة العضو.';},'btn secondary'));
  }
  feed.append(title,messages,text.node,button('إرسال الرسالة',async()=>{
    if(!selected||!text.input.reportValidity())return;
    try{await api(base+'/chat/rooms/'+selected+'/messages',{body:text.input.value,request_key:sendKey});text.input.value='';sendKey=newRequestKey();await poll();}catch(e){status.textContent=msg(e);}
  }));
  main.replaceChildren(h('a',{href:'/account/tenants/'+encodeURIComponent(id)},'العودة إلى المساحة'),h('h1',{},'محادثات المساحة'),h('p',{},'تتحدث الرسائل تلقائيًا عند الاتصال. لا تصل رسائل الغرفة إلا إلى المشاركين المخولين.'),status,rooms,feed,manage);
  if(owner){
    const name=field('اسم المحادثة','text','',{required:true,maxlength:160}),members=data.members.map(m=>({id:m.user_id,input:h('input',{type:'checkbox',checked:m.user_id===userId}),name:m.name}));
    const creation=h('section',{class:'access-form'},h('h2',{},'محادثة جديدة'),name.node,...members.map(m=>h('label',{},m.input,m.name)));
    let roomKey=newRequestKey();creation.addEventListener('input',()=>{roomKey=newRequestKey();});
    creation.append(button('إنشاء المحادثة',async()=>{try{if(!name.input.reportValidity())return;await api(base+'/chat/rooms',{name:name.input.value,participant_ids:members.filter(m=>m.input.checked).map(m=>m.id),request_key:roomKey});roomKey=newRequestKey();await list();}catch(e){status.textContent=msg(e);}}));main.append(creation);
    const channels=await api(base+'/channels'),section=h('section',{class:'access-form'},h('h2',{},'قنوات الإرسال'),h('p',{},'إعداد القناة لا يثبت التسليم. مزود الإرسال غير مفعل حاليًا؛ لا تدخل مفاتيح أو أسرارًا في مرجع المزود.'));
    for(const [channel,label] of [['email','البريد'],['sms','الرسائل النصية'],['whatsapp','واتساب']]){
      const existing=channels.channels.find(c=>c.channel===channel),ref=field('مرجع مزود '+label,'text',existing?.provider_ref||''),enabled=h('input',{type:'checkbox',checked:!!existing?.enabled});
      section.append(h('div',{},h('h3',{},label),ref.node,h('label',{},enabled,'تجهيز الإرسال لهذه القناة'),button('حفظ '+label,async()=>{try{await api(base+'/channels/'+channel,{enabled:enabled.checked,provider_ref:ref.input.value||null},'PUT');status.textContent='حُفظ إعداد القناة؛ التسليم يحتاج مزودًا مفعّلًا.';}catch(e){status.textContent=msg(e);}},'btn secondary')));
    }main.append(section);
  }
  await list();const timer=setInterval(()=>{if(document.visibilityState==='visible')poll();},3000);window.addEventListener('pagehide',()=>clearInterval(timer),{once:true});
}
