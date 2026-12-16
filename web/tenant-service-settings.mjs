import {decisionPanel} from './tenant-decisions.mjs';
import {taxDraftPanel} from './tax-drafts.mjs';
import {subscriptionRemindersPanel} from './subscription-reminders.mjs';
import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';
export async function tenantServiceSettingsPage(main,id){
  const base='/api/account/tenants/'+encodeURIComponent(id);
  const data=await api(base+'/service-settings'),row=data.settings;
  const status=h('p',{role:'status'});
  const mode=selectField('طريقة الدفع المطلوبة',[['manual','تسوية يدوية بواسطة مسؤول مخول'],['external_draft','إعداد مزود خارجي — مسودة غير مفعلة']],row.payment_mode);
  const provider=field('معرف مزود الدفع (اختياري)','text',row.provider_id||'',{maxlength:64,pattern:'[a-z][a-z0-9_-]{0,63}'});
  const credential=field('مرجع الاعتماد الاختياري (secret://reference)','text',row.credential_ref||'',{maxlength:64,pattern:'secret://[a-z][a-z0-9_-]{0,54}',autocomplete:'off'});
  const state=h('p',{'aria-live':'polite'});
  let previous=provider.input.value;
  function refresh(){
    const draft=mode.input.value==='external_draft';
    if(previous!==provider.input.value){
      credential.input.value='';
      previous=provider.input.value;
    }
    provider.node.hidden=credential.node.hidden=!draft;
    provider.input.disabled=!data.writable||!draft;
    credential.input.disabled=!data.writable||!draft||!provider.input.value;
    state.textContent=!draft?'التسوية اليدوية. بيانات المزوّد المحفوظة تبقى غير مفعّلة.':
      !provider.input.value?'يمكن حفظ المسودة الآن واختيار المزوّد لاحقًا.':
      !credential.input.value?'المزوّد محدّد. يمكن إضافة مرجع الاعتماد لاحقًا.':
      'البيانات مسودة فقط. تغيير المزوّد يمسح المرجع من النموذج ولا يفعّل الدفع.';
  }
  refresh();
  mode.input.addEventListener('change',refresh);
  provider.input.addEventListener('input',refresh);
  credential.input.addEventListener('input',refresh);
  const currency=selectField('العملة المطلوبة',[['','اختر العملة'],...data.currencies.map(c=>[c,c])],row.desired_currency||'');
  currency.input.required=true;
  const days=field('مدة الاحتفاظ الافتراضية بعد الإغلاق بالأيام','number',row.default_retention_days??'',{min:1,max:36500,required:true});
  let revision=row.revision,key=newRequestKey();
  const form=h('form',{class:'access-form'},h('h2',{},'الخدمات والاحتفاظ'),mode.node,provider.node,credential.node,state,currency.node,days.node);
  form.addEventListener('input',()=>{key=newRequestKey();});
  const save=h('button',{type:'submit',class:'btn'},'حفظ إعدادات الخدمات');form.append(save);
  form.addEventListener('submit',async e=>{
    e.preventDefault();if(!data.writable||save.disabled)return;
    refresh();if(!form.reportValidity())return;
    const sentKey=key;
    save.disabled=true;
    try{
      const result=await api(base+'/service-settings',{revision,request_key:key,payment_mode:mode.input.value,provider_id:provider.input.value||null,credential_ref:credential.input.value||null,desired_currency:currency.input.value,default_retention_days:Number(days.input.value)},'PUT');
      if(result.replayed && result.applied_revision!==result.settings.revision){
        if(sentKey!==key){
          status.textContent='تغيّرت الإعدادات في جلسة أخرى. احتفظ بتعديلاتك وراجع النسخة الحالية قبل الحفظ.';
          return;
        }
        await tenantServiceSettingsPage(main,id);
        main.querySelector('[role="status"]').textContent='حُفظ طلبك السابق، ثم تغيرت الإعدادات في جلسة أخرى. عُرضت القيم الحالية؛ راجعها قبل أي تعديل.';
        return;
      }
      revision=result.settings.revision;
      status.textContent=sentKey===key?'حُفظت الإعدادات. الدفع الخارجي غير مفعل.':'حُفظت النسخة السابقة. لديك تعديلات أحدث لم تُحفظ.';
      key=newRequestKey();
    }catch(e){status.textContent=msg(e);}finally{save.disabled=!data.writable;}
  });
  main.replaceChildren(h('a',{href:'/account/tenants/'+encodeURIComponent(id)},'العودة إلى المساحة'),h('h1',{},'إعدادات خدمات المساحة'),
    h('p',{},'التسوية اليدوية متاحة للمسؤول المخول فقط. إعداد مزود خارجي يسجل رغبتك ولا يفعّل الدفع أو ينشئ صفحة دفع.'),
    h('p',{},'أدخل معرفات ومراجع فقط، ولا تدخل أسرارًا أو مفاتيح وصول. مرجع الاعتماد اسم يشير إلى سر محفوظ خارج هذه الشاشة ولا يُقرأ أو يُتحقق منه هنا.'),
    h('p',{},'العملة المطلوبة لا تعدل عملة الخطط والعقود والفواتير المسجلة. مدة الاحتفاظ تُحفظ قبل الإغلاق ولا تمنح إذنًا لحذف البيانات.'),status,form);
  main.append(h('a',{href:'/account/tenants/'+encodeURIComponent(id)+'/channel-operations'},'إعداد القنوات ومتابعة الإشعارات'));
  await Promise.all([subscriptionRemindersPanel(main,id),taxDraftPanel(main,base,data)]);
  if(!data.writable){
    status.textContent='الإعدادات للقراءة فقط لأن المساحة معلقة أو مغلقة.';
    for(const input of main.querySelectorAll('input,select,button'))input.disabled=true;
  }
  await decisionPanel(main,base,data);
}
