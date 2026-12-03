import {api,apiFile,button,field,h,msg} from './ui.mjs';

const actions={tenant_suspended:'تعليق المساحة',tenant_resumed:'إعادة تفعيل المساحة',tenant_ownership_proposed:'ترشيح مالك جديد',tenant_ownership_accepted:'قبول نقل الملكية',tenant_ownership_cancelled:'إلغاء طلب نقل الملكية',tenant_created:'إنشاء المساحة',tenant_invitation_created:'إنشاء دعوة',tenant_invitation_accepted:'قبول دعوة',tenant_invitation_revoked:'إبطال دعوة',tenant_member_removed:'إزالة عضوية',tenant_support_created:'فتح طلب دعم',tenant_support_replied:'رد على طلب دعم',tenant_support_triaged:'تحديث طلب دعم',tenant_support_rated:'تقييم طلب دعم'};

export async function tenantAuditPage(main,id){
  const base='/api/account/tenants/'+encodeURIComponent(id);
  // Refresh authority before drawing controls; the API repeats the check on each page.
  const detail=await api(base);
  if(detail.tenant.role!=='owner'){
    await api(base+'/audit');
    return;
  }
  document.title='سجل نشاط المساحة | إيفنتنا';
  const select=h('select',{id:'audit-action'},h('option',{value:''},'جميع الأنشطة'),
    ...Object.entries(actions).map(([value,label])=>h('option',{value},label)));
  const actor=field('معرّف المنفّذ','text','',{maxlength:64,dir:'ltr'});
  const status=h('p',{role:'status','aria-live':'polite'});
  const list=h('section',{'aria-label':'أنشطة المساحة'});
  const form=h('form',{},h('label',{for:'audit-action'},'نوع النشاط'),select,actor.node,
    h('button',{type:'submit',class:'btn'},'تطبيق المرشحات'));
  let cursor=null, history=[], data=null, filters={}, busy=false, retryRequest=null;
  const retry=button('إعادة محاولة تحميل الصفحة',()=>load(...retryRequest));
  retry.hidden=true;
  const previous=button('الصفحة السابقة',()=>load(history.at(-1),true));
  const next=button('الصفحة التالية',()=>load(data.next_cursor));
  const download=button('تنزيل الصفحة المعروضة JSON',()=>{
    const payload={scope:'current_displayed_page',tenant_id:id,filters,events:data.events};
    const url=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:'application/json'}));
    const link=h('a',{href:url,download:'tenant-audit-page.json'});
    document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  const full=button('تنزيل جميع النتائج المطابقة JSON',async()=>{
    if(busy)return;
    busy=true;previous.disabled=next.disabled=download.disabled=true;
    retry.hidden=true;status.textContent='جارٍ إعداد السجل الكامل المطابق للمرشحات…';
    try{
      const response=await apiFile(base+'/audit/export?'+new URLSearchParams(filters),undefined,false,'GET');
      const blob=await response.blob();
      const url=URL.createObjectURL(blob);
      const link=h('a',{href:url,download:'tenant-audit.json'});
      document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
      status.textContent='تم تنزيل السجل الكامل المطابق للمرشحات من لقطة متسقة.';
    }catch(error){status.textContent=msg(error);}
    finally{busy=false;previous.disabled=!data||!history.length;next.disabled=!data?.next_cursor;download.disabled=!data;}
  });
  async function load(target=null,back=false,reset=false,requestFilters={...filters}){
    if(busy)return;
    busy=true;retry.hidden=true;retryRequest=null;previous.disabled=next.disabled=download.disabled=full.disabled=true;
    status.textContent='جارٍ تحميل الأنشطة…';list.replaceChildren();data=null;
    try{
      const query=new URLSearchParams({...requestFilters,...(target||{}),limit:'30'});
      const result=await api(base+'/audit?'+query);
      if(reset)history=[];
      else if(back)history.pop();
      else if(target)history.push(cursor);
      cursor=target;data=result;filters=requestFilters;
      for(const event of data.events){
        list.append(h('article',{},h('h2',{},actions[event.action]),
          h('p',{},new Date(event.at).toLocaleString('ar-YE')),
          h('p',{},'معرّف المنفّذ: ',event.actor_id||'—'),
          h('pre',{dir:'ltr'},JSON.stringify(event.details,null,2))));
      }
      status.textContent=data.events.length?'عدد الأنشطة في الصفحة: '+data.events.length:'لا توجد أنشطة مطابقة.';
    }catch(error){
      status.textContent=msg(error);
      retryRequest=[target,back,reset,requestFilters];retry.hidden=false;
    }
    finally{busy=false;previous.disabled=!data||!history.length;next.disabled=!data?.next_cursor;download.disabled=full.disabled=!data;}
  }
  form.addEventListener('submit',event=>{
    event.preventDefault();if(busy)return;
    filters={};if(select.value)filters.action=select.value;
    if(actor.input.value.trim())filters.actor_id=actor.input.value.trim();
    load(null,false,true);
  });
  main.replaceChildren(h('section',{class:'access-form'},
    h('a',{href:'/account/tenants/'+encodeURIComponent(id)},'العودة إلى المساحة'),
    h('h1',{},'سجل نشاط المساحة'),h('p',{},detail.tenant.name),
    h('p',{},'يعرض هذا السجل بيانات النشاط فقط. يمكن تنزيل الصفحة المعروضة أو جميع النتائج المطابقة للمرشحات المطبقة. التصدير الكامل لقطة وقت الطلب، ولا يشمل الأنشطة اللاحقة. لا يحدد هذا العرض مدة الاحتفاظ بالسجلات.'),
    form,status,retry,list,h('nav',{'aria-label':'صفحات سجل النشاط'},previous,next),download,full));
  await load();
}
