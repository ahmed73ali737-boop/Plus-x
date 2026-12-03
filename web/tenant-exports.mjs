import {api,button,field,h,msg,newRequestKey} from './ui.mjs';
export async function tenantExportsPage(main,id){
  const base='/api/account/tenants/'+encodeURIComponent(id)+'/audit/exports';
  const status=h('p',{role:'status'}),rows=h('div'),action=field('نوع الحدث — اختياري'),actor=field('معرّف الفاعل — اختياري');
  let key=newRequestKey(),busy=false;
  const refresh=async()=>{
    if(busy)return;busy=true;
    try{
      const data=await api(base);rows.replaceChildren();
      if(!data.jobs.length)rows.append(h('p',{},'لا توجد مهام تصدير.'));
      for(const job of data.jobs){
        const labels={queued:'في الانتظار',running:'قيد التجهيز',complete:'جاهز',failed:'تعذر التجهيز',cancelled:'ملغى',expired:'منتهي'};
        const row=h('article',{class:'card'},h('strong',{},labels[job.state]||job.state),h('p',{},'تنتهي: '+new Date(job.expires_at).toLocaleString('ar')));
        if(job.state==='complete')row.append(h('p',{},String(job.count)+' حدث · '+String(job.size_bytes)+' بايت'),h('a',{href:base+'/'+encodeURIComponent(job.id)+'/download',class:'btn'},'تنزيل الملف الخاص'));
        if(['queued','running'].includes(job.state))row.append(button('إلغاء المهمة',async()=>{await api(base+'/'+job.id+'/cancel',{});await refresh();},'btn secondary'));
        if(['failed','cancelled'].includes(job.state))row.append(button('إعادة التجهيز',async()=>{await api(base+'/'+job.id+'/retry',{});await refresh();},'btn secondary'));
        if(job.error)row.append(h('p',{role:'alert'},msg(new Error(job.error))));rows.append(row);
      }
      status.textContent='';
    }catch(e){status.textContent=msg(e);}finally{busy=false;}
  };
  const form=h('section',{class:'access-form'},h('h1',{},'التصدير الكبير'),h('p',{},'يُجهز ملف خاص في الخلفية من لقطة متسقة، ثم يُنزّل مباشرة. الصلاحية الافتراضية يوم واحد، ولا يُعرض ملف جزئي.'),action.node,actor.node);
  form.addEventListener('input',()=>{key=newRequestKey();});
  form.append(button('طلب تصدير جديد',async()=>{try{await api(base,{request_key:key,...(action.input.value?{action:action.input.value}:{}),...(actor.input.value?{actor_id:actor.input.value}:{})});key=newRequestKey();await refresh();}catch(e){status.textContent=msg(e);}}),button('تحديث المهام',refresh,'btn secondary'));
  main.replaceChildren(h('a',{href:'/account/tenants/'+encodeURIComponent(id)},'العودة إلى المساحة'),form,status,rows);
  await refresh();
  const timer=setInterval(()=>{if(document.visibilityState==='visible')refresh();},4000);
  window.addEventListener('pagehide',()=>clearInterval(timer),{once:true});
}
