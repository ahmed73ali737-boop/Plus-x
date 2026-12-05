import {tenantChannelCostsPanel} from './tenant-channel-costs.mjs';
import {tenantEventChannelsPanel,tenantEventConsentPanel} from './tenant-event-channels.mjs';
import {api,button,h,msg,selectField} from './ui.mjs';
export async function tenantChannelOperationsPage(main,id){
  const base='/api/account/tenants/'+encodeURIComponent(id),path=base+'/channel-operations';
  const account=await api(base),owner=account.tenant.role==='owner',status=h('p',{role:'status'}),prefs=h('section',{class:'access-form'}),panel=h('section',{class:'access-form'});
  const labels={email:'البريد الإلكتروني',sms:'الرسائل النصية',whatsapp:'واتساب'};
  const states={empty:'لا توجد إشعارات متاحة',lease_lost:'انتهت مهلة المحاولة؛ راجع السجل قبل إعادة الإرسال',pending:'بانتظار الإرسال',claimed:'محاولة جارية',accepted:'قبله المزود — لا يثبت وصوله',unknown:'النتيجة غير معروفة',dead_letter:'توقفت المحاولات؛ النتيجة غير معروفة',cancelled:'ملغى',rejected:'رفضه المزود',unconfigured:'المزود غير مجهز'};
  let offset=0,busy=false;
  async function run(fn){if(busy)return;busy=true;status.textContent='';try{await fn();if(!status.textContent)status.textContent='تم تحديث العملية.';}catch(e){status.textContent=msg(e);}finally{busy=false;}}
  async function preferences(){
    const data=await api(path+'/preferences');prefs.replaceChildren(h('h2',{},'موافقتي على إشعارات الشات'),h('p',{},'اختياري، ومغلق افتراضيًا. يصل إشعار بمعرّف الرسالة دون نص المحادثة إلى عنوان حسابك الموثق فقط. إلغاء الموافقة يلغي الإشعارات السابقة المنتظرة. البريد يحتاج توثيق المشغل؛ الهاتف يحتاج تحقق الحساب.'));
    for(const [channel,label] of Object.entries(labels)){
      const enabled=h('input',{type:'checkbox',checked:!!data.preferences.find(x=>x.channel===channel)?.enabled});
      prefs.append(h('div',{},h('label',{},enabled,label),button('حفظ موافقتي',()=>run(async()=>{await api(path+'/preferences/'+channel,{enabled:enabled.checked},'PUT');await preferences();if(owner)await refresh();}))));
    }
  }
  async function refresh(){
    const data=await api(path+'?offset='+offset+'&limit=30');panel.replaceChildren(h('h2',{},'تشغيل القنوات'),h('p',{},'الحفظ لا يرسل. الإرسال أدناه ينفذ إشعارًا واحدًا للموافقين الحاليين. قبول المزود لا يعني التسليم. لا تدخل أسرارًا؛ المراجع يجهزها المشغل خارج الشاشة.'));
    for(const [channel,label] of Object.entries(labels)){
      const config=data.channels.find(x=>x.channel===channel),providers=data.providers[channel],ref=selectField('مزود '+label,[['','غير مجهز'],...providers.map(x=>[x,x])],providers.includes(config?.provider_ref)?config.provider_ref:'');
      const enabled=h('input',{type:'checkbox',checked:!!config?.enabled});
      panel.append(h('div',{},h('h3',{},label),ref.node,h('label',{},enabled,'تفعيل الإشعارات الجديدة'),button('حفظ الإعداد',()=>run(async()=>{await api(path+'/configuration/'+channel,{enabled:enabled.checked,provider_ref:ref.input.value||null},'PUT');await refresh();}))));
    }
    const confirm=h('input',{type:'checkbox'});
    panel.append(h('label',{},confirm,'أوافق على إرسال إشعار خارجي واحد الآن'),button('تنفيذ الإرسال',()=>run(async()=>{if(!confirm.checked)throw new Error('أكد الإرسال أولًا');const result=await api(path+'/dispatch',{confirm_send:true});await refresh();status.textContent=states[result.status]||'تعذر تحديد نتيجة الإرسال؛ راجع السجل';})));
    if(!data.intents.length)panel.append(h('p',{},'لا توجد إشعارات في هذه الصفحة.'));
    for(const item of data.intents){
      const history=h('div',{}),entry=h('article',{class:'card'},h('strong',{},labels[item.channel]+' — '+(states[item.state]||item.state)),h('p',{},'المستلم: '+item.user_id+' · المحاولات: '+item.attempts),h('small',{},item.message_id),history);
      entry.append(button('سجل المحاولات',()=>run(async()=>{const result=await api(path+'/intents/'+item.id+'/attempts');history.replaceChildren(...result.attempts.map(a=>h('p',{},a.number+' · '+(states[a.outcome]||a.outcome)+' · '+a.started_at)));})));
      if(['pending','unknown','unconfigured','rejected','dead_letter'].includes(item.state)){
        entry.append(button('إلغاء',()=>run(async()=>{await api(path+'/intents/'+item.id,{action:'cancel'});await refresh();})));
        if(item.attempts<5)entry.append(button('إعادة المحاولة بنفس المعرف',()=>run(async()=>{await api(path+'/intents/'+item.id,{action:'retry'});await refresh();})));
      }panel.append(entry);
    }
    if(offset)panel.append(button('السابق',()=>run(async()=>{offset-=30;await refresh();})));
    if(data.has_more)panel.append(button('التالي',()=>run(async()=>{offset+=30;await refresh();})));
  }
  main.replaceChildren(h('a',{href:'/account/tenants/'+encodeURIComponent(id)},'العودة إلى المساحة'),h('h1',{},'القنوات والإشعارات'),status,prefs,panel);
  await preferences();const eventConsent=h('section',{'aria-label':'موافقة أحداث النظام',class:'access-form'});main.append(eventConsent);await tenantEventConsentPanel(eventConsent,path+'/events');if(owner){await refresh();const events=h('section',{'aria-label':'إرسال أحداث النظام',class:'access-form'});main.append(events);await tenantEventChannelsPanel(events,path+'/events');const costs=h('section',{'aria-label':'مصالحة تكلفة القنوات',class:'access-form'});main.append(costs);await tenantChannelCostsPanel(costs,path+'/costs');}
}
