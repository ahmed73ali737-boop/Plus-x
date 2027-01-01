import {closurePanel} from './tenant-closure.mjs';
import {tenantContextPanel} from './tenant-context.mjs';
import {tenantAccessPolicyPanel} from './access-policy.mjs';
import {lifecyclePanel} from './tenant-lifecycle.mjs';
import {ownershipPanel} from './tenant-ownership.mjs';
import {api,button,field,h,modal,msg,newRequestKey,setCSRF} from './ui.mjs';

const base='/account/tenants';
const endpoint='/api/account/tenants';
const tenantLink=id=>base+'/'+encodeURIComponent(id);
const actionLink=(href,label)=>h('a',{href,class:'text-btn'},label);

export async function tenantPage(main){
  const path=location.pathname.slice(base.length).split('/').filter(Boolean);
  const fragment=new URLSearchParams(location.hash.slice(1));
  let token=fragment.get('join');
  if(fragment.has('join'))history.replaceState(null,'',location.pathname+location.search);
  document.title='مساحات العمل | إيفنتنا';
  async function draw(){
    main.replaceChildren(h('p',{role:'status',class:'muted'},'جارٍ التحقق من صلاحيات المساحة…'));
    try{
      const me=await api('/api/auth/me');
      if(me.user.must_change_password){location.replace('/admin');return;}
      setCSRF(me.csrf,me.idle_timeout_seconds);
      main.replaceChildren();
      if(token!==null){
        const preview=await api(endpoint+'/invitations/inspect',{token});
        main.append(h('section',{class:'access-form'},h('h1',{},'دعوة إلى مساحة عمل'),h('p',{},preview.name),
          button('قبول الدعوة والانضمام',async()=>{
            const tenant=await api(endpoint+'/invitations/accept',{token});
            token=null;location.replace(tenantLink(tenant.id));
          }),actionLink(base,'العودة إلى مساحاتي')));
      }else if(path.length===0){
        await directory(main);
      }else if(path.length===1){
        await detail(main,path[0],me.user.id);
      }else if(path.length===2 && ['workbench','departments-roles','owner-recovery','overview','support-policy','renewal','notifications','chat','billing','billing-party','exports','service-settings','faqs','channel-operations'].includes(path[1])){
        if(path[1]==='workbench'){const {renderMetadataWorkbench}=await import('./metadata-workbench.mjs');await renderMetadataWorkbench(main,path[0]);}
        if(path[1]==='departments-roles'){const {tenantDepartmentsRolesPage}=await import('./tenant-departments-roles.mjs');await tenantDepartmentsRolesPage(main,path[0]);}
        if(path[1]==='owner-recovery'){const {tenantOwnerRecoveryPage}=await import('./tenant-owner-recovery.mjs');await tenantOwnerRecoveryPage(main,path[0]);}
        if(path[1]==='overview'){const {tenantOverviewPage}=await import('./tenant-overview.mjs');await tenantOverviewPage(main,path[0]);}
        if(path[1]==='support-policy'){const {tenantSupportPolicyPage}=await import('./tenant-support-policy.mjs');await tenantSupportPolicyPage(main,path[0]);}
        if(path[1]==='renewal'){const {tenantRenewalPage}=await import('./tenant-renewal.mjs');await tenantRenewalPage(main,path[0]);}
        if(path[1]==='notifications'){const {tenantNotificationsPage}=await import('./tenant-notifications.mjs');await tenantNotificationsPage(main,path[0]);}
        if(path[1]==='service-settings'){const {tenantServiceSettingsPage}=await import('./tenant-service-settings.mjs');await tenantServiceSettingsPage(main,path[0]);}
        if(path[1]==='channel-operations'){const {tenantChannelOperationsPage}=await import('./tenant-channel-operations.mjs');await tenantChannelOperationsPage(main,path[0]);}
        if(path[1]==='faqs'){const {tenantFaqPage}=await import('./tenant-faq.mjs');await tenantFaqPage(main,path[0]);}
        if(path[1]==='chat'){const {tenantChatPage}=await import('./tenant-chat.mjs');await tenantChatPage(main,path[0],me.user.id);}
        if(path[1]==='billing-party'){const {billingPartyPage}=await import('./billing-party.mjs');await billingPartyPage(main,path[0]);}
        if(path[1]==='billing'){const {tenantBillingPage}=await import('./tenant-billing.mjs');await tenantBillingPage(main,path[0]);}
        if(path[1]==='exports'){const {tenantExportsPage}=await import('./tenant-exports.mjs');await tenantExportsPage(main,path[0]);}
      }else if(path.length===2 && path[1]==='audit'){
        const {tenantAuditPage}=await import('./tenant-audit.mjs');
        await tenantAuditPage(main,path[0]);
      }else if(path.length===2 && path[1]==='support'){
        const {tenantSupportPage}=await import('./tenant-support.mjs');
        await tenantSupportPage(path[0]);
      }else{
        main.append(h('p',{role:'alert'},'تعذر العثور على الصفحة.'),actionLink(base,'مساحات العمل'));
      }
      const heading=main.querySelector('h1');
      if(heading)document.title=heading.textContent+' | إيفنتنا';
      if(path.length===2&&token===null){
        const back=tenantLink(path[0]);
        if(!main.querySelector('a[href="'+back+'"]'))main.prepend(actionLink(back,'العودة إلى المساحة'));
        const target=document.getElementById(location.hash.slice(1));
        if(target&&main.contains(target))target.scrollIntoView({block:'start'});
      }
    }catch(error){
      main.replaceChildren();
      if(error.status===401 && token!==null){
        main.append(h('section',{class:'access-form'},h('h1',{},'دعوة إلى مساحة عمل'),
          h('p',{},'سجّل الدخول في نافذة جديدة، ثم عد إلى هذه الصفحة لمراجعة الدعوة.'),
          h('a',{href:'/admin',target:'_blank',rel:'noopener noreferrer',class:'btn'},'تسجيل الدخول'),
          button('متابعة بعد تسجيل الدخول',draw)));
      }else if(error.status===401){
        location.replace('/admin');
      }else if(token===null&&[403,404].includes(error.status)){
        document.title='الوصول إلى المساحة | إيفنتنا';
        main.append(h('section',{class:'access-form'},h('h1',{},'هذا القسم غير متاح'),
          h('p',{role:'alert'},'قد تكون صلاحياتك تغيّرت أو أن الرابط لم يعد متاحًا. اختر مساحة من قائمة مساحاتك.'),
          actionLink(base,'مساحات العمل'),actionLink('/account','حسابي')));
      }else{
        main.replaceChildren(h('p',{role:'alert'},msg(error)),button('إعادة المحاولة',draw),actionLink(base,'مساحات العمل'));
      }
    }
  }
  await draw();
}

async function directory(main){
  const result=await api(endpoint);
  const list=h('section',{class:'access-form workspace-list'},h('h1',{},'مساحات العمل'));
  for(const tenant of result.tenants){
    list.append(h('div',{class:'workspace-row'},actionLink(tenantLink(tenant.id),tenant.name),
      h('span',{class:'muted'},tenant.role==='owner'?'مالك':'عضو'),
      h('span',{class:tenant.state==='suspended'?'tag suspended':'tag'},tenant.state==='suspended'?'معلقة مؤقتًا':'نشطة')));
  }
  if(!result.tenants.length)list.append(h('p',{class:'empty-content'},'لا توجد مساحات مرتبطة بحسابك بعد.'));
  const name=field('اسم المساحة','text','',{required:true,maxlength:160});
  const create=h('button',{type:'submit',class:'btn'},'إنشاء مساحة');
  const status=h('p',{role:'status'});
  const form=h('form',{class:'access-form'},h('h2',{},'مساحة جديدة'),name.node,create,status);
  let requestKey=newRequestKey();
  name.input.addEventListener('input',()=>{requestKey=newRequestKey();});
  form.addEventListener('submit',async event=>{
    event.preventDefault();
    if(create.disabled || !form.reportValidity())return;
    create.disabled=true;name.input.disabled=true;
    try{
      const tenant=await api(endpoint,{name:name.input.value.trim(),request_key:requestKey});
      location.assign(tenantLink(tenant.id));
    }catch(error){status.textContent=msg(error);}
    finally{create.disabled=false;name.input.disabled=false;}
  });
  main.append(list,form,actionLink('/account','حسابي'));
  await tenantContextPanel(main);
}

async function detail(main,id,viewer){
  const url=endpoint+'/'+encodeURIComponent(id);
  const data=await api(url);
  const owner=data.tenant.role==='owner';
  function tools(title,links){
    return h('section',{class:'workspace-group'},h('h2',{},title),
      h('div',{},links.map(([route,label])=>actionLink(tenantLink(id)+'/'+route,label))));
  }
  const overview=h('section',{class:'access-form workspace-tools'},actionLink(base,'جميع المساحات'),
    h('h1',{},data.tenant.name),h('span',{class:'tag'},owner?'أنت مالك المساحة.':'أنت عضو في المساحة.'),
    h('p',{},'تدير هنا عضويات المساحة وخدماتها. ربط الموارد القديمة يتطلب خريطة ملكية صريحة وترحيلًا معتمدًا.'),
    tools('التطبيقات والفريق',[
      ...(owner?[['overview','لوحة المساحة']]:[]),
      ['workbench','التعريفات والسجلات والإجراءات'],['departments-roles','الأقسام والأدوار المخصصة']]),
    tools('التواصل والدعم',[
      ['notifications','مركز الإشعارات'],['channel-operations','القنوات وموافقة الإشعارات'],
      ['chat','المحادثات والقنوات'],['faqs','الأسئلة الشائعة'],['support','دعم المساحة'],
      ...(owner?[['support-policy','مواعيد الدعم والتصعيد']]:[])]),
    tools('الملكية والخدمات',[
      ['owner-recovery','استعادة الملكية والاعتراض'],
      ...(owner?[['service-settings','إعدادات الخدمات والاحتفاظ'],['exports','التصدير الكبير'],
        ['audit','سجل نشاط المساحة'],['billing','الاشتراك والفواتير'],['renewal','جدولة التجديد']]:[])]));
  const roster=h('section',{class:'access-form workspace-members'},h('h2',{},owner?'أعضاء المساحة':'عضويتي'));
  for(const member of data.members){
    const row=h('div',{},h('span',{},member.name+' · '+(member.role==='owner'?'مالك':'عضو')));
    if(member.role!=='owner'&&(owner||viewer===member.user_id)){
      const self=viewer===member.user_id;
      row.append(button(self?'مغادرة المساحة':'إزالة العضو',async()=>{
        if(!confirm(self?'هل ترغب في مغادرة هذه المساحة؟':'هل تريد إزالة هذا العضو من المساحة؟'))return;
        await api(url+'/members/'+encodeURIComponent(member.user_id),undefined,'DELETE');
        if(self)location.replace(base);else await detail(main,id,viewer);
      },'text-btn'));
    }
    roster.append(row);
  }
  main.replaceChildren(overview,lifecyclePanel(id,data.tenant,()=>detail(main,id,viewer)),roster);
  const ownership=ownershipPanel(id,data,viewer,()=>detail(main,id,viewer));
  if(ownership)main.append(ownership);
  await tenantAccessPolicyPanel(main,id);
  if(!owner)return;
  main.append(closurePanel(id,data,()=>detail(main,id,viewer)));
  const invitations=h('section',{class:'access-form'},h('h2',{},'دعوات الانضمام'),
    h('p',{},'من يستلم الرابط ويسجّل الدخول يستطيع الانضمام. كل رابط صالح لمرة واحدة لمدة 24 ساعة.'));
  if(data.tenant.state==='active')invitations.append(button('إنشاء رابط دعوة',async()=>{
    const invite=await api(url+'/invitations',{});
    const link=new URL(base,location.origin);
    link.hash=new URLSearchParams({join:invite.token}).toString();
    const secret=field('رابط الدعوة الخاص','text',link.href,{readonly:true,dir:'ltr',autocomplete:'off'});
    modal('تسليم الدعوة',h('div',{},h('p',{},'انسخ الرابط الآن وأرسله للشخص المقصود.'),secret.node));
    await detail(main,id,viewer);
  }));
  for(const invite of data.invitations){
    invitations.append(h('p',{},'تنتهي '+new Date(invite.expires_at).toLocaleString('ar-YE')+' ',
      button('إبطال الدعوة',async()=>{
        if(!confirm('هل تريد إبطال هذا الرابط؟'))return;
        await api(url+'/invitations/'+encodeURIComponent(invite.id),undefined,'DELETE');
        await detail(main,id,viewer);
      },'text-btn')));
  }
  main.append(invitations);
}
