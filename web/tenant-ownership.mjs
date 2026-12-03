import {api,button,h,msg,newRequestKey,selectField} from './ui.mjs';

const errors={TENANT_TRANSFER_NOT_FOUND:'طلب نقل الملكية غير متاح. حدّث بيانات المساحة.',TENANT_TRANSFER_CONFLICT:'تغيرت حالة الطلب أو انتهت صلاحيته، أو يوجد طلب نقل معلّق. حدّث حالة الملكية قبل المحاولة.',TENANT_TRANSFER_NOMINEE_REQUIRED:'قبول النقل متاح للعضو المرشح فقط.'};

export function ownershipPanel(tenantId,data,viewer,refresh){
  const owner=data.tenant.role==='owner',offer=data.ownership_transfer,suspended=data.tenant.state==='suspended';
  if(!owner&&!offer)return null;
  const url='/api/account/tenants/'+encodeURIComponent(tenantId)+'/ownership-transfers';
  const storageKey=JSON.stringify(['tenant-ownership',tenantId,viewer]);
  const retire=()=>{try{sessionStorage.removeItem(storageKey);}catch{}};
  // A pending offer in fresh server state reconciles a previously lost ACK.
  if(owner&&offer)retire();
  const panel=h('section',{class:'access-form'},h('h2',{},'نقل ملكية المساحة'));
  const feedback=h('p',{role:'status','aria-live':'polite','data-ownership-status':''});
  let busy=false;
  async function act(run){
    if(busy)return;
    busy=true;feedback.textContent='';
    const controls=Array.from(panel.querySelectorAll('button,select')).filter(c=>!c.disabled);
    controls.forEach(c=>c.disabled=true);
    try{await run();}catch(error){feedback.textContent=errors[error.message]||msg(error);}
    finally{busy=false;controls.forEach(c=>c.disabled=false);}
  }
  if(suspended)panel.append(h('p',{},'نقل الملكية متوقف أثناء تعليق المساحة. يمكن للمالك إلغاء الطلب المعلّق.'));
  if(offer){
    panel.append(h('p',{},'طلب نقل ملكية معلّق حتى '+new Date(offer.expires_at).toLocaleString('ar')),
      h('p',{},'لا تنتقل الملكية إلا بقبول العضو المرشح. يبقى المالك السابق عضوًا، وتنتقل صلاحيات إدارة هذه المساحة إلى المالك الجديد.'));
    if(offer.to_user_id===viewer&&!suspended){
      panel.append(button('قبول نقل الملكية',()=>act(async()=>{
        if(!confirm('هل تقبل أن تصبح مالك هذه المساحة؟ ستنتقل إليك إدارتها ويبقى المالك السابق عضوًا.'))return;
        await api(url+'/'+encodeURIComponent(offer.id)+'/accept',{});
        await refresh();
      })));
    }
    if(owner){
      const nominee=data.members.find(m=>m.user_id===offer.to_user_id);
      panel.append(h('p',{},'العضو المرشح: '+(nominee?.name||'عضو لم تعد عضويته متاحة')),
        button('إلغاء طلب النقل',()=>act(async()=>{
          if(!confirm('هل تريد إلغاء طلب نقل الملكية؟'))return;
          await api(url+'/'+encodeURIComponent(offer.id),undefined,'DELETE');retire();await refresh();
        })));
    }
  }else if(owner&&!suspended){
    const candidates=data.members.filter(m=>m.user_id!==viewer);
    panel.append(h('p',{},'اختر عضوًا قائمًا لترشيحه للملكية. الطلب صالح لمدة 24 ساعة ويحتاج قبوله الصريح. لا يمنحه صلاحيات إدارة المنصة.'));
    if(candidates.length){
      const target=selectField('المالك الجديد المقترح',[['','اختر عضوًا'],...candidates.map(m=>[m.user_id,m.name])],'');
      target.input.required=true;
      const action=h('button',{type:'submit',class:'btn'},'طلب نقل الملكية');
      const form=h('form',{},target.node,action);
      let request=null;
      try{request=JSON.parse(sessionStorage.getItem(storageKey));}catch{}
      form.addEventListener('submit',event=>{
        event.preventDefault();act(async()=>{
          if(!confirm('هل تريد ترشيح هذا العضو لملكية المساحة؟ لن تنتقل الملكية قبل قبوله.'))return;
          if(request?.target!==target.input.value){
            request={target:target.input.value,key:newRequestKey()};
            try{sessionStorage.setItem(storageKey,JSON.stringify(request));}catch{}
          }
          const result=await api(url,{target_user_id:request.target,request_key:request.key});
          if(result.transfer.status!=='pending'){
            retire();request=null;
            if(result.transfer.status==='accepted'){await refresh();return;}
            feedback.textContent='الطلب السابق ملغى أو منتهٍ. اضغط طلب نقل الملكية مجددًا لإنشاء طلب جديد.';
            return;
          }
          await refresh();retire();request=null;
        });
      });
      panel.append(form);
    }else panel.append(h('p',{},'أضف عضوًا إلى المساحة أولًا لتتمكن من ترشيحه.'));
  }
  panel.append(feedback,button('تحديث حالة الملكية',()=>act(refresh),'text-btn'));
  return panel;
}
