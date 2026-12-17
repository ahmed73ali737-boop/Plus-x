import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';

const kinds={complaint:'شكوى',suggestion:'اقتراح',request:'طلب'};
const states={open:'مفتوحة',pending:'قيد المتابعة',closed:'مغلقة'};
const priorities={low:'منخفضة',normal:'عادية',high:'عالية',urgent:'عاجلة'};
function deadlineLabel(ticket){
  if(!ticket.due_at)return 'بلا موعد';
  const date=new Date(ticket.due_at);
  return (ticket.overdue?'متأخرة منذ ':'موعد المتابعة ')+date.toLocaleString('ar');
}
const options=labels=>Object.entries(labels).map(([value,label])=>[value,label]);
const errors={GUEST_LOSS_REFERENCE_INVALID:'راجع مرجع البلاغ وتأكيد المراجعة.',TENANT_SUSPENDED:'المساحة معلقة مؤقتًا. يمكن قراءة البيانات؛ يلزم إعادة تفعيلها للكتابة.',SUPPORT_RATING_ALREADY_RECORDED:'سبق تسجيل تقييم مختلف لهذه التذكرة. حدّث المحادثة لعرضه.',
  SUPPORT_RATING_REQUIRES_CLOSED:'يمكن تقييم الخدمة بعد إغلاق التذكرة. حدّث المحادثة.',
  SUPPORT_REQUESTER_REQUIRED:'التقييم متاح لصاحب الطلب فقط.',
  SUPPORT_TICKET_CLOSED:'المحادثة مغلقة. يمكن لمالك المساحة إعادة فتحها.',
  SUPPORT_REVISION_CONFLICT:'تغيّرت التذكرة. حدّث المحادثة قبل تعديلها.',
  SUPPORT_REQUEST_KEY_CONFLICT:'تعارض الطلب مع محاولة سابقة. حدّث المحادثة قبل إعادة الإرسال.'};

export async function tenantSupportPage(tenantId){
  const main=document.getElementById('main-content');
  const path='/api/account/tenants/'+encodeURIComponent(tenantId);
  const endpoint=path+'/support';
  const nav=h('a',{href:'/account/tenants/'+encodeURIComponent(tenantId)},'العودة إلى المساحة');
  let [space,account]=await Promise.all([api(path),api('/api/auth/me')]);
  const title=h('h1',{},'الدعم والمتابعة · '+space.tenant.name);
  const content=h('section',{class:'card'});
  const notice=h('p',{role:'note'});
  const suspended=()=>space.tenant.state==='suspended';
  async function refreshSpace(){
    space=await api(path);
    notice.textContent=suspended()?errors.TENANT_SUSPENDED:'';
    notice.hidden=!suspended();
  }
  main.replaceChildren(nav,title,notice,content);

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
  function guestLoss(){
    const ref=field('مرجع بلاغ الفقد','text','',{required:true,maxlength:26,dir:'ltr',autocomplete:'off',placeholder:'GL1-XXXX-XXXX-XXXX-XXXX-00'});
    const consent=h('input',{type:'checkbox',required:true});
    const form=submit('تسجيل البلاغ أو فتحه',[ref.node,h('label',{},consent,'أؤكد أن الطلب للمراجعة فقط ولا يثبت الهوية')],async()=>{
      const reference=ref.input.value.trim().toUpperCase().replace(/[٠-٩۰-۹]/g,c=>String(c.charCodeAt(0)%16));
      if(!/^GL1-([A-F0-9]{4}-){4}[0-9]{2}$/.test(reference))throw Error('GUEST_LOSS_REFERENCE_INVALID');
      const data=await api(endpoint+'/guest-loss',{reference,confirm_review_only:consent.checked});
      await open(data.id);
    });
    return h('details',{},h('summary',{},'بلاغ فقد البطاقتين دون رمز سحب'),
      h('p',{},'أدخل مرجع GL1 المعروض للضيف فقط. لا تدخل بيانات شخصية. يعيد المرجع نفسه فتح عرض الطلب المسجل بهذا الحساب في هذه المساحة دون تغيير حالته.'),form);
  }
  let filters={};
  async function list(offset=0){
    await refreshSpace();
    const params=new URLSearchParams({offset:String(offset),...filters});
    const view=await api(endpoint+'?'+params);
    const filterFields=[
      ['state','تصفية حسب الحالة',states],['kind','تصفية حسب النوع',kinds],
      ['priority','تصفية حسب الأولوية',priorities],['overdue','تصفية حسب التأخر',{true:'متأخرة',false:'غير متأخرة'}]
    ].map(([key,label,choices])=>[key,selectField(label,[['','الكل'],...options(choices)],filters[key]||'')]);
    const filterForm=submit('تطبيق التصفية',filterFields.map(([,control])=>control.node),async()=>{
      filters=Object.fromEntries(filterFields.map(([key,f])=>[key,f.input.value]).filter(([,value])=>value));
      await list();
    });
    const kind=selectField('نوع التذكرة',options(kinds),'request');
    const subject=field('موضوع التذكرة','text','',{required:true,maxlength:160});
    const body=field('تفاصيل التذكرة','textarea','',{required:true,maxlength:5000});
    const request=pendingOperation('create');
    const create=submit('فتح تذكرة',[kind.node,subject.node,body.node],async()=>{
      const payload={kind:kind.input.value,subject:subject.input.value,body:body.input.value};
      const added=await api(endpoint,{...payload,request_key:await request.key(payload)});
      await open(added.id);request.clear();
    });
    content.replaceChildren(...(suspended()?[]:[h('h2',{},'تذكرة جديدة'),create]),h('h2',{},'التذاكر المتاحة لك'),filterForm);
    if(view.can_triage&&!suspended())content.prepend(guestLoss());
    if(!view.tickets.length)content.append(h('p',{},'لا توجد تذاكر للعرض.'));
    for(const ticket of view.tickets){
      content.append(h('article',{},button(ticket.subject,()=>open(ticket.id),'btn secondary'),
        h('span',{},' · '+kinds[ticket.kind]+' · '+states[ticket.state]+' · أولوية '+priorities[ticket.priority]+' · '+deadlineLabel(ticket))));
    }
    if(offset)content.append(button('التذاكر السابقة',()=>list(Math.max(0,offset-30))));
    if(view.has_more)content.append(button('التذاكر التالية',()=>list(offset+30)));
  }
  async function open(id,offset=0){
    const dest=endpoint+'/'+encodeURIComponent(id);
    let view;
    try{await refreshSpace();view=await api(dest+'?offset='+offset);}catch(error){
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
      h('p',{},kinds[ticket.kind]+' · '+states[ticket.state]+' · أولوية '+priorities[ticket.priority]+' · '+deadlineLabel(ticket)),conversation);
    if(offset)content.append(button('الرسائل السابقة',()=>open(id,Math.max(0,offset-50))));
    if(view.has_more)content.append(button('الرسائل التالية',()=>open(id,offset+50)));
    if(ticket.guest_loss_review)content.prepend(h('p',{class:'notice'},'مراجعة فقد فقط. لا تعتمد المرجع لإثبات الهوية. لا يغيّر إغلاق الطلب أي بطاقة أو موافقة.'));
    if(ticket.state==='closed')content.append(h('p',{},errors.SUPPORT_TICKET_CLOSED));
    else if(!suspended()){
      const body=field('نص الرد','textarea','',{required:true,maxlength:5000});
      const request=pendingOperation('reply:'+id);
      content.append(submit('إرسال الرد',[body.node],async()=>{
        const payload={body:body.input.value};
        await api(dest+'/messages',{...payload,request_key:await request.key(payload)});await open(id,offset);request.clear();
      }));
    }
    if(view.rating){
      content.append(h('section',{'aria-label':'تقييم الخدمة المسجل'},h('h3',{},'تقييم الخدمة'),
        h('p',{},view.rating.score+' / 5'),h('p',{style:'white-space:pre-wrap'},view.rating.comment),
        h('p',{},'تقييم محفوظ عند إغلاق سابق للتذكرة؛ لا يتغير عند إعادة فتحها.'),
        h('time',{datetime:view.rating.created_at},new Date(view.rating.created_at).toLocaleString('ar'))));
    }else if(!suspended() && ticket.state==='closed' && ticket.requester_id===account.user.id){
      const score=selectField('درجة تقييم الخدمة',[['','اختر الدرجة'],['1','1 — ضعيفة جدًا'],['2','2 — ضعيفة'],['3','3 — مقبولة'],['4','4 — جيدة'],['5','5 — ممتازة']],'');
      score.input.required=true;
      const comment=field('تعليق التقييم (اختياري)','textarea','',{maxlength:1000});
      content.append(h('h3',{},'تقييم الخدمة'),h('p',{},'تقييم واحد لكل تذكرة، لا يمكن تعديله بعد الإرسال.'),
        submit('إرسال التقييم',[score.node,comment.node],async()=>{
          await api(dest+'/rating',{revision:ticket.revision,score:Number(score.input.value),comment:comment.input.value});
          await open(id,offset);
        }));
    }
    if(space.tenant.role==='owner'&&!suspended()){
      const state=selectField('حالة التذكرة',options(states),ticket.state);
      const choices=[['','غير مسندة'],...space.members.map(m=>[m.user_id,m.name])];
      const assignee=selectField('المكلّف بالمتابعة',choices,ticket.assignee_id||'');
      const priority=selectField('أولوية التذكرة',options(priorities),ticket.priority);
      const due=field('موعد المتابعة بتوقيت UTC','datetime-local',ticket.due_at?.slice(0,19)||'',{step:1});
      const originalDue=due.input.value;
      content.append(h('h3',{},'إدارة التذكرة لمالك المساحة'),submit('حفظ الإسناد والحالة',[state.node,assignee.node,priority.node,due.node],async()=>{
        const body={revision:ticket.revision,state:state.input.value,priority:priority.input.value};
        if((assignee.input.value||null)!==ticket.assignee_id)body.assignee_id=assignee.input.value||null;
        if(due.input.value!==originalDue)body.due_at=due.input.value?due.input.value+'Z':null;
        await api(dest,body,'PATCH');
        await open(id,offset);
      }));
    }
    content.append(button('تحديث المحادثة',()=>open(id,offset),'btn secondary'));
    if(view.recent_transitions.length>1){
      const history=h('ul');
      const name=id=>space.members.find(m=>m.user_id===id)?.name||(id?'عضو':'غير مسندة');
      for(const item of view.recent_transitions){
        const changes=[states[item.to_state],name(item.to_assignee)];
        if(item.to_priority&&item.to_priority!==item.from_priority)changes.push('الأولوية '+(priorities[item.from_priority]||'—')+' ← '+priorities[item.to_priority]);
        if(item.from_due_at!==item.to_due_at){
          const when=value=>value?new Date(value).toLocaleString('ar'):'بلا موعد';
          changes.push('موعد المتابعة '+when(item.from_due_at)+' ← '+when(item.to_due_at));
        }
        history.append(h('li',{},changes.join(' · ')+' · '+new Date(item.at).toLocaleString('ar')));
      }
      content.append(h('details',{},h('summary',{},'سجل متابعة التذكرة'),history));
    }
  }
  const selected=new URLSearchParams(location.search).get('ticket');if(selected)await open(selected,0);else await list();
}
