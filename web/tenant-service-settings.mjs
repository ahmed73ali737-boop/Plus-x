import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';
export async function tenantServiceSettingsPage(main,id){
  const base='/api/account/tenants/'+encodeURIComponent(id);
  const data=await api(base+'/service-settings'),row=data.settings;
  const status=h('p',{role:'status'});
  const mode=selectField('طريقة الدفع المطلوبة',[['manual','تسوية يدوية بواسطة مسؤول مخول'],['external_draft','إعداد مزود خارجي — مسودة غير مفعلة']],row.payment_mode);
  const provider=field('معرف مزود الدفع','text',row.provider_id||'',{maxlength:64,pattern:'[a-z][a-z0-9_-]{0,63}'});
  const credential=field('مرجع الاعتماد فقط (secret://reference)','text',row.credential_ref||'',{maxlength:64,pattern:'secret://[a-z][a-z0-9_-]{0,54}',autocomplete:'off'});
  const currency=selectField('العملة المطلوبة',[['','اختر العملة'],...data.currencies.map(c=>[c,c])],row.desired_currency||'');
  currency.input.required=true;
  const days=field('مدة الاحتفاظ الافتراضية بعد الإغلاق بالأيام','number',row.default_retention_days??'',{min:1,max:36500,required:true});
  let revision=row.revision,key=newRequestKey();
  const form=h('form',{class:'access-form'},h('h2',{},'الخدمات والاحتفاظ'),mode.node,provider.node,credential.node,currency.node,days.node);
  form.addEventListener('input',()=>{key=newRequestKey();});
  const save=h('button',{type:'submit',class:'btn'},'حفظ إعدادات الخدمات');form.append(save);
  form.addEventListener('submit',async e=>{
    e.preventDefault();if(!form.reportValidity())return;
    save.disabled=true;
    try{
      const result=await api(base+'/service-settings',{revision,request_key:key,payment_mode:mode.input.value,provider_id:provider.input.value||null,credential_ref:credential.input.value||null,desired_currency:currency.input.value,default_retention_days:Number(days.input.value)},'PUT');
      if(result.replayed && result.applied_revision!==result.settings.revision){
        await tenantServiceSettingsPage(main,id);
        main.querySelector('[role="status"]').textContent='حُفظ طلبك السابق، ثم تغيرت الإعدادات في جلسة أخرى. عُرضت القيم الحالية؛ راجعها قبل أي تعديل.';
        return;
      }
      revision=result.settings.revision;key=newRequestKey();status.textContent='حُفظت الإعدادات. مزود الدفع الخارجي غير متحقق منه وغير مفعل.';
    }catch(e){status.textContent=msg(e);}finally{save.disabled=!data.writable;}
  });
  main.replaceChildren(h('a',{href:'/account/tenants/'+encodeURIComponent(id)},'العودة إلى المساحة'),h('h1',{},'إعدادات خدمات المساحة'),
    h('p',{},'التسوية اليدوية متاحة للمسؤول المخول فقط. إعداد مزود خارجي يسجل رغبتك ولا يفعّل الدفع أو ينشئ صفحة دفع.'),
    h('p',{},'أدخل معرفات ومراجع فقط، ولا تدخل أسرارًا أو مفاتيح وصول. مرجع الاعتماد اسم يشير إلى سر محفوظ خارج هذه الشاشة ولا يُقرأ أو يُتحقق منه هنا.'),
    h('p',{},'العملة المطلوبة لا تعدل عملة الخطط والعقود والفواتير المسجلة. مدة الاحتفاظ تُحفظ قبل الإغلاق ولا تمنح إذنًا لحذف البيانات.'),status,form);
  const channels=await api(base+'/channels'),section=h('section',{class:'access-form'},h('h2',{},'قنوات الإرسال'),h('p',{},'هذه إعدادات تجهيز فقط. محول الإرسال غير مهيأ ولا يوجد ضمان تسليم. لا تدخل أسرارًا في مرجع المزود.'));
  for(const [channel,label] of [['email','البريد الإلكتروني'],['sms','الرسائل النصية'],['whatsapp','واتساب']]){
    const existing=channels.channels.find(c=>c.channel===channel),ref=field('مرجع مزود '+label,'text',existing?.provider_ref||'',{maxlength:64,pattern:'[a-z][a-z0-9_-]{0,63}'}),enabled=h('input',{type:'checkbox',checked:!!existing?.enabled});
    const part=h('form',{},h('h3',{},label),ref.node,h('label',{},enabled,'تجهيز القناة'),h('button',{type:'submit',class:'btn secondary'},'حفظ '+label));
    part.addEventListener('submit',async e=>{e.preventDefault();try{await api(base+'/channels/'+channel,{enabled:enabled.checked,provider_ref:ref.input.value||null},'PUT');status.textContent='حُفظ إعداد القناة. محول الإرسال غير مهيأ.';}catch(e){status.textContent=msg(e);}});
    section.append(part);
  }
  main.append(section);
  if(!data.writable){
    status.textContent='الإعدادات للقراءة فقط لأن المساحة معلقة أو مغلقة.';
    for(const input of main.querySelectorAll('input,select,button'))input.disabled=true;
  }
}
