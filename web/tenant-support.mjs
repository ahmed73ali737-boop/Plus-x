import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';

const kinds={complaint:'شكوى',suggestion:'اقتراح',request:'طلب'};
const states={open:'مفتوحة',pending:'قيد المتابعة',closed:'مغلقة'};
const options=labels=>Object.entries(labels).map(([value,label])=>[value,label]);
const errors={SUPPORT_TICKET_CLOSED:'المحادثة مغلقة. يمكن لمالك المساحة إعادة فتحها.',
  SUPPORT_REVISION_CONFLICT:'تغيّرت التذكرة. حدّث المحادثة قبل تعديلها.',
  SUPPORT_REQUEST_KEY_CONFLICT:'تعارض الطلب مع محاولة سابقة. حدّث المحادثة قبل إعادة الإرسال.'};

export async function tenantSupportPage(tenantId){
  const main=document.getElementById('main-content');
  const path='/api/account/tenants/'+encodeURIComponent(tenantId);
  const endpoint=path+'/support';
  const nav=h('a',{href:'/account/tenants/'+encodeURIComponent(tenantId)},'العودة إلى المساحة');
  const [space,account]=await Promise.all([api(path),api('/api/auth/me')]);
  const title=h('h1',{},'الدعم والمتابعة · '+space.tenant.name);
  const content=h('section',{class:'card'});
  main.replaceChildren(nav,title,content);

  // Keep the key after a lost acknowledgement. A changed draft is a new operation.
  function pendingOperation(operation){
    const storageKey=JSON.stringify(['support',account.user.id,tenantId,operation]);
    let memory=null;
    try{memory=JSON.parse(sessionStorage.getItem(storageKey));}catch{}
    return {
      async key(payload){
        const bytes=new TextEncoder().encode(JSON.stringify(payload));
        const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
        if(memory?.hash!==hash){
          memory={hash,key:newRequestKey()};
          try{sessionStorage.setItem(storageKey,JSON.stringify(memory));}catch{}
        }
        return memory.key;
      },
      clear(){memory=null;try{sessionStorage.removeItem(storageKey);}catch{}}
    };
  }
  function submit(label,inputs,run){
    const feedback=h('p',{role:'status','aria-live':'polite'});
    const action=h('button',{type:'submit',class:'btn'},label);
    return h('form',{class:'form',onsubmit:async e=>{
      e.preventDefault();
      if(action.disabled)return;
      const controls=Array.from(e.currentTarget.elements).filter(control=>!control.disabled);
      for(const control of controls)control.disabled=true;
      feedback.textContent='';
      try{await run();}catch(error){feedback.textContent=errors[error.message]||msg(error);}
      finally{for(const control of controls)control.disabled=false;}
    }},...inputs,action,feedback);
  }
  async function list(offset=0){
    const view=await api(endpoint+'?offset='+offset);
    const kind=selectField('نوع التذكرة',options(kinds),'request');
    const subject=field('موضوع التذكرة','text','',{required:true,maxlength:160});
    const body=field('تفاصيل التذكرة','textarea','',{required:true,maxlength:5000});
    const request=pendingOperation('create');
    const create=submit('فتح تذكرة',[kind.node,subject.node,body.node],async()=>{
      const payload={kind:kind.input.value,subject:subject.input.value,body:body.input.value};
      const added=await api(endpoint,{...payload,request_key:await request.key(payload)});
      await open(added.id);request.clear();
    });
    content.replaceChildren(h('h2',{},'تذكرة جديدة'),create,h('h2',{},'التذاكر المتاحة لك'));
    if(!view.tickets.length)content.append(h('p',{},'لا توجد تذاكر للعرض.'));
    for(const ticket of view.tickets){
      content.append(h('article',{},button(ticket.subject,()=>open(ticket.id),'btn secondary'),
        h('span',{},' · '+kinds[ticket.kind]+' · '+states[ticket.state])));
    }
    if(offset)content.append(button('التذاكر السابقة',()=>list(Math.max(0,offset-30))));
    if(view.has_more)content.append(button('التذاكر التالية',()=>list(offset+30)));
  }
  async function open(id,offset=0){
    const dest=endpoint+'/'+encodeURIComponent(id);
    let view;
    try{view=await api(dest+'?offset='+offset);}catch(error){
      if(error.status===404 || error.status===403){
        content.replaceChildren(h('p',{role:'alert'},'هذه المحادثة غير متاحة لحسابك.'));
        return;
      }
      throw error;
    }
    const ticket=view.ticket;
    const conversation=h('ol',{'aria-label':'رسائل التذكرة'});
    const author=id=>id===account.user.id?'أنت':space.members.find(member=>member.user_id===id)?.name||'عضو في المحادثة';
    for(const item of view.messages)conversation.append(h('li',{},h('strong',{},author(item.author_id)),h('p',{style:'white-space:pre-wrap'},item.body),h('time',{datetime:item.created_at},new Date(item.created_at).toLocaleString('ar'))));
    content.replaceChildren(button('قائمة التذاكر',()=>list(),'btn secondary'),h('h2',{},ticket.subject),
      h('p',{},kinds[ticket.kind]+' · '+states[ticket.state]),conversation);
    if(offset)content.append(button('الرسائل السابقة',()=>open(id,Math.max(0,offset-50))));
    if(view.has_more)content.append(button('الرسائل التالية',()=>open(id,offset+50)));
    if(ticket.state==='closed')content.append(h('p',{},errors.SUPPORT_TICKET_CLOSED));
    else{
      const body=field('نص الرد','textarea','',{required:true,maxlength:5000});
      const request=pendingOperation('reply:'+id);
      content.append(submit('إرسال الرد',[body.node],async()=>{
        const payload={body:body.input.value};
        await api(dest+'/messages',{...payload,request_key:await request.key(payload)});await open(id,offset);request.clear();
      }));
    }
    if(space.tenant.role==='owner'){
      const state=selectField('حالة التذكرة',options(states),ticket.state);
      const choices=[['','غير مسندة'],...space.members.map(m=>[m.user_id,m.name])];
      const assignee=selectField('المكلّف بالمتابعة',choices,ticket.assignee_id||'');
      content.append(h('h3',{},'إدارة التذكرة لمالك المساحة'),submit('حفظ الإسناد والحالة',[state.node,assignee.node],async()=>{
        await api(dest,{state:state.input.value,assignee_id:assignee.input.value||null,revision:ticket.revision},'PATCH');
        await open(id,offset);
      }));
    }
    content.append(button('تحديث المحادثة',()=>open(id,offset),'btn secondary'));
    if(view.recent_transitions.length>1){
      const history=h('ul');
      const name=id=>space.members.find(m=>m.user_id===id)?.name||(id?'عضو':'غير مسندة');
      for(const item of view.recent_transitions)history.append(h('li',{},states[item.to_state]+' · '+name(item.to_assignee)+' · '+new Date(item.at).toLocaleString('ar')));
      content.append(h('details',{},h('summary',{},'آخر تحديثات الحالة والإسناد'),history));
    }
  }
  await list();
}
