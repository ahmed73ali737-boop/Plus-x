import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';
const labels={legal_name:'الاسم القانوني',registration_number:'رقم التسجيل',tax_number:'الرقم الضريبي',country:'رمز الدولة بحرفين لاتينيين كبيرين',billing_address:'عنوان الفوترة',contact_name:'اسم مسؤول التواصل',billing_email:'بريد الفوترة',phone:'هاتف التواصل'};
function explain(e){return ({BILLING_PARTY_REVISION_CONFLICT:'تغير السجل؛ أعد تحميل الصفحة قبل المحاولة.',BILLING_VIEW_PERMISSION_REQUIRED:'لا يوجد تفويض فوترة ساري لحسابك.',BILLING_DELEGATE_MEMBER_REQUIRED:'اختر عضوًا نشطًا في المساحة.'})[e.message]||msg(e);}
export async function billingPartyPage(main,id){
 const home='/account/tenants/'+encodeURIComponent(id),base='/api'+home+'/billing-party',data=await api(base),notice=h('p',{role:'status'}),profile=data.profile;
 main.replaceChildren(h('a',{href:home+'/billing'},'الاشتراك والفواتير'),h('h1',{},'الطرف المشترك وتفويض الفوترة'),h('p',{},'الاشتراك مملوك للمساحة. بيانات الشخص أو المنشأة مستقلة عن هوية تسجيل الدخول، وهي إقرار من المالك دون تحقق قانوني. تُحفظ نسخة في الفواتير الجديدة فقط.'),notice);
 const refresh=()=>billingPartyPage(main,id);
 if(!data.billing_permissions.manage){
  main.append(h('p',{},'تفويض قراءة فقط؛ لا يسمح بتعديل الاشتراك أو الدفع أو هوية المستخدم.'));
  if(!profile)main.append(h('p',{},'لم يحدد المالك الطرف المشترك.'));
  else main.append(h('section',{class:'access-form'},h('p',{},profile.data.kind==='organization'?'منشأة':'شخص'),...Object.entries(labels).map(([key,label])=>h('p',{},label+': '+(profile.data[key]||'غير محدد')))));
  return;
 }
 const kind=selectField('نوع الطرف',[['person','شخص'],['organization','منشأة']],profile?.data.kind||'organization'),controls={};
 const form=h('section',{class:'access-form'},h('h2',{},'بيانات الطرف المشترك'),kind.node);
 const max={legal_name:160,registration_number:80,tax_number:80,country:2,billing_address:500,contact_name:160,billing_email:254,phone:40};
 for(const [name,label]of Object.entries(labels)){controls[name]=field(label,name==='billing_address'?'textarea':name==='billing_email'?'email':'text',profile?.data[name]||'',{maxlength:max[name],required:name==='legal_name',...(name==='country'?{pattern:'[A-Z]{2}'}:{})});form.append(controls[name].node);}
 let key=newRequestKey(),busy=false;form.addEventListener('input',()=>{key=newRequestKey();});form.addEventListener('change',()=>{key=newRequestKey();});
 form.append(button('حفظ بيانات الطرف',async()=>{if(busy||Object.values(controls).some(c=>!c.input.reportValidity()))return;busy=true;for(const el of form.querySelectorAll('input,select,textarea,button'))el.disabled=true;
  try{await api(base,{request_key:key,revision:profile?.revision||0,profile:{kind:kind.input.value,...Object.fromEntries(Object.entries(controls).map(([n,c])=>[n,c.input.value]))}},'PUT');await refresh();}catch(e){notice.textContent=explain(e);}finally{busy=false;for(const el of form.querySelectorAll('input,select,textarea,button'))el.disabled=false;}}));main.append(form);
 const space=await api('/api'+home),members=space.members.filter(m=>m.role!=='owner'),names=new Map(space.members.map(m=>[m.user_id,m.name]));
 const panel=h('section',{class:'access-form'},h('h2',{},'تفويض قراءة الفوترة'),h('p',{},'لعضو نشط فقط. ينتهي أثر التفويض عند سحبه أو تغيير الملكية أو إزالة العضوية وإعادتها. تعطيل الحساب يمنع الوصول. لا يشمل التسوية أو التجديد أو نقل الملكية.'));
 if(members.length){const member=selectField('العضو المخوّل',members.map(m=>[m.user_id,m.name]),members[0].user_id);let grantKey=newRequestKey(),pendingGrant=null;member.input.addEventListener('change',()=>{grantKey=newRequestKey();pendingGrant=null;});
 panel.append(member.node,button('منح قراءة الفوترة',async()=>{member.input.disabled=true;try{const target=member.input.value;if(!pendingGrant){const current=await api(base+'/delegations/'+encodeURIComponent(target));pendingGrant={user_id:target,enabled:true,revision:current.delegation?.revision||0,request_key:grantKey};}await api(base+'/delegations',pendingGrant);await refresh();}catch(e){notice.textContent=explain(e);}finally{member.input.disabled=false;}}));}else panel.append(h('p',{},'أضف عضوًا للمساحة قبل منحه التفويض.'));
 const list=h('div',{});panel.append(list);main.append(panel);
 function draw(rows){for(const row of rows){const revokeKey=newRequestKey(),card=h('article',{class:'card'},h('strong',{},names.get(row.user_id)||row.user_id),h('p',{},row.effective?'تفويض ساري':'تفويض غير ساري'));
  if(!row.revoked_at)card.append(button('سحب تفويض '+(names.get(row.user_id)||row.user_id),async()=>{try{await api(base+'/delegations',{user_id:row.user_id,enabled:false,revision:row.revision,request_key:revokeKey});await refresh();}catch(e){notice.textContent=explain(e);}},'btn secondary'));list.append(card);}}
 draw(data.delegations);let cursor=data.next_after;if(!data.delegations.length)list.append(h('p',{},'لا توجد تفويضات.'));
 const more=button('المزيد من التفويضات',async()=>{try{const page=await api(base+'?after='+encodeURIComponent(cursor));draw(page.delegations);cursor=page.next_after;more.hidden=!cursor;}catch(e){notice.textContent=explain(e);}},'btn secondary');more.hidden=!cursor;panel.append(more);
}
