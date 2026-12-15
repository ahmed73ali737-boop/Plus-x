import {scheduledPlanChangePanel,planChangeMessage} from './scheduled-plan-change.mjs';
import {policyTerms} from './subscription-access.mjs';
import {api,button,field,h,msg,newRequestKey,selectField,setCSRF} from './ui.mjs';
function price(p){const n=p.minor_unit_exponent??2,s=String(p.amount_minor).padStart(n+1,'0');return (n?s.slice(0,-n)+'.'+s.slice(-n):s)+' '+p.currency;}
function endOf(start,interval){const d=new Date(start),day=d.getUTCDate();d.setUTCDate(1);d.setUTCMonth(d.getUTCMonth()+(interval==='year'?12:1));d.setUTCDate(Math.min(day,new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+1,0)).getUTCDate()));return d.toISOString();}
const seriesErrors={RENEWAL_SERIES_INVALID:'إعدادات السلسلة غير صالحة؛ راجع عدد الدورات والسقف وسياسة التأخر.',RENEWAL_SERIES_CONSENT_REQUIRED:'يلزم تأكيد الموافقة المستقلة على السلسلة.',RENEWAL_SERIES_CYCLES_INVALID:'اختر عدد دورات من 2 إلى 24.',RENEWAL_SERIES_CAP_INVALID:'أدخل سقف مبلغ صحيحًا غير سالب ضمن الحد المسموح.',RENEWAL_SERIES_CAP_EXCEEDED:'السقف لا يغطي سعر الدورات المطلوبة؛ ارفع السقف أو قلل عدد الدورات.',RENEWAL_SERIES_LATE_POLICY_REQUIRED:'اختر سياسة التعامل مع الفترات المنتهية قبل التأكيد.',RENEWAL_SERIES_WORKER_CONSENT_REQUIRED:'فعّل موافقة العامل أيضًا لتنفيذ السلسلة المحدودة.',RENEWAL_SERIES_ANCHOR_MISMATCH:'بداية السلسلة يجب أن تطابق نهاية الاشتراك ومرجع دورته؛ حدّث الصفحة وراجع الباقة.',RENEWAL_SERIES_PERIOD_CHANGED:'الفترة لا تطابق مرجع الدورة؛ حدّث الصفحة وأعد المعاينة.',RENEWAL_SERIES_DATE_INVALID:'تواريخ السلسلة تتجاوز النطاق المدعوم؛ قلل عدد الدورات.',RENEWAL_SERIES_CONTRACT_CHANGED:'الاشتراك تغير أو ينتظر التسوية؛ سوّ الفاتورة المعلقة أو ألغِ السلسلة وأكد إعدادًا جديدًا.'};
const renewalMessage=e=>seriesErrors[e.message]||planChangeMessage(e);
const query=()=>{const p=new URLSearchParams(location.search);return {code:p.get('plan'),version:Number(p.get('version'))};};
export async function planSelectionPage(main){
  main.replaceChildren(h('h1',{},'اختيار مساحة لتأكيد الباقة'));
  try{const state=await api('/api/auth/me');setCSRF(state.csrf,state.idle_timeout_seconds);}
  catch(e){if(e.status!==401)throw e;main.append(h('p',{},'سجّل الدخول في تبويب آخر، ثم ارجع هنا لمتابعة اختيار المساحة. لا يتم الاشتراك تلقائيًا.'),h('a',{href:'/account/login',target:'_blank',rel:'noopener',class:'btn'},'تسجيل الدخول'),button('متابعة بعد تسجيل الدخول',()=>planSelectionPage(main)));return;}
  const {tenants}=await api('/api/account/tenants'),selection=query();
  const owned=tenants.filter(t=>t.role==='owner'&&t.state==='active');
  for(const tenant of owned)main.append(h('a',{class:'btn secondary',href:'/account/tenants/'+encodeURIComponent(tenant.id)+'/renewal?'+new URLSearchParams({plan:selection.code||'',version:String(selection.version||'')})},tenant.name));
  if(!owned.length)main.append(h('p',{},'يلزم امتلاك مساحة نشطة لتأكيد الاشتراك.'),h('a',{href:'/account/tenants'},'مساحات العمل'));
}
export async function tenantRenewalPage(main,id){
  const base='/api/account/tenants/'+encodeURIComponent(id),billing=await api(base+'/billing'),data=await api(base+'/renewals'),s=billing.subscription;
  const status=h('p',{role:'status','aria-live':'polite'}),refresh=()=>tenantRenewalPage(main,id);
  main.replaceChildren(h('a',{href:base.replace('/api','')+'/billing'},'الاشتراك والفواتير'),h('h1',{},'تأكيد الباقة والتجديد المجدول'),h('p',{},'جدولة طلب واحد أو سلسلة محدودة بموافقة مستقلة وسقف مبلغ. لا يتغير الاشتراك الحالي قبل الموعد. التطبيق يدوي، أو بعامل محدود لهذا الطلب فقط عند اختيار الموافقة المنفصلة. تشغيل العامل يحتاج تهيئة المشغل. الباقة المدفوعة تبقى بانتظار المصالحة اليدوية، دون تحصيل تلقائي أو رصيد نسبي. تغيير الملكية أو حالة المساحة أو الاشتراك يبطل صلاحية الطلب السابق؛ ألغِه ثم أكد طلبًا جديدًا.'),status);
  const pending=data.renewals.find(r=>r.status==='scheduled');
  for(const r of data.renewals){
    const card=h('section',{class:'access-form'},h('h2',{},r.definition.name+' · إصدار '+r.request.version),h('p',{},r.progress?.completed_without_invoice?'انتهت السلسلة دون إصدار فاتورة':({scheduled:'مجدول',cancelled:'ملغى',applied:'تم تطبيق الطلب'})[r.status]),h('p',{},price(r.definition.price)),policyTerms(r.definition),h('p',{dir:'ltr'},r.request.period_start+' — '+r.request.period_end));
    if(r.kind==='plan_change'){card.append(h('p',{},'تغيير باقة مجدول عند نهاية الدورة — سعر كامل دون رصيد نسبي'),h('p',{},'من '+r.preview.current_subscription.plan_code+' إصدار '+r.preview.current_subscription.version+' إلى '+r.request.plan_code+' إصدار '+r.request.version));if(r.replaces)card.append(h('p',{},'استبدل الطلب '+r.replaces));if(r.result)card.append(h('p',{},'نتيجة التطبيق: '+(r.result.subscription.status==='pending'?'بانتظار المصالحة اليدوية':'مفعّل')+' · فاتورة '+r.result.invoice.id));}
    if(r.replaced_by)card.append(h('p',{},'استُبدل بالطلب '+r.replaced_by));
    if(r.recurrence){card.append(h('p',{},'سلسلة محدودة: '+r.recurrence.cycles+' دورات · المنفذ/المتجاوز: '+(r.cycles||[]).length+' · سقف '+price({...r.definition.price,amount_minor:r.recurrence.amount_cap_minor})),h('p',{},r.recurrence.late_policy==='skip_expired'?'تجاوز الفترات المنتهية دون فواتير':'إيقاف التنفيذ عند انتهاء الفترة المطلوبة'));for(const c of r.cycles||[])card.append(h('p',{},'الدورة '+(c.index+1)+' · '+(c.status==='applied'?'فاتورة '+c.result.invoice.id:'فترة متجاوزة دون فاتورة')));}
    card.append(h('p',{},r.worker_consent?(r.recurrence?'مسموح للعامل تنفيذ الدورات المحدودة المعتمدة':'مسموح للعامل تطبيق هذا الطلب مرة واحدة'):'تطبيق يدوي فقط'));
    if(r.recurrence&&r.progress)card.append(h('p',{},'دورات مفوترة '+r.progress.issued_cycles+' · متجاوزة '+r.progress.skipped_cycles));
    if(r.status==='scheduled'&&r.progress){
      const p=r.progress;
      card.append(h('p',{class:'renewal-progress'},(p.due?'حان موعد التنفيذ':'موعد التنفيذ القادم')+' · '+new Date(r.due_at).toLocaleString('ar-YE')+(p.attempts_remaining==null?'':' · المحاولات الآلية المتبقية لهذه الدورة '+p.attempts_remaining)),
        h('p',{class:'muted small'},'بحسب وقت الخادم عند '+new Date(p.observed_at).toLocaleString('ar-YE')),
        button('تحديث حالة التجديد',async()=>{try{await refresh();}catch(e){status.textContent=renewalMessage(e);}},'btn secondary'));
    }
    if(r.progress?.attempts_remaining===0)card.append(h('p',{},'توقفت المحاولات الآلية بعد خمس محاولات. راجع السبب ثم ألغِ الطلب وأكد طلبًا جديدًا أو طبقه يدويًا.'));
    for(const attempt of r.worker_attempts||[])card.append(h('p',{},attempt.at+' · '+(attempt.code==='applied'?'طُبق التجديد':({completed_without_application:'اكتملت السلسلة بتجاوز الفترات المنتهية دون إصدار فاتورة جديدة.',RENEWAL_PERIOD_EXPIRED:'انتهت الفترة المحددة؛ ألغِ الطلب وحدد فترة جديدة.',RENEWAL_AUTHORITY_CHANGED:'تغير التفويض؛ ألغِ الطلب وأكد طلبًا جديدًا.',RENEWAL_WORKER_ACTOR_INACTIVE:'حساب صاحب الموافقة غير نشط.',RENEWAL_WORKER_FAILED:'تعذر التنفيذ؛ راجع المشغل.',RENEWAL_WORKER_STORAGE_FAILED:'تعذر حفظ النتيجة؛ راجع حالة الاشتراك.'}[attempt.code]||renewalMessage({message:attempt.code})))));
    if(r.status==='scheduled'){
      card.append(button('إلغاء التجديد المجدول',async()=>{try{await api(base+'/renewals/'+r.id+'/cancel',{});await refresh();}catch(e){status.textContent=renewalMessage(e);}},'btn secondary'));
      if(r.progress?.due)card.append(button('تطبيق التجديد المستحق',async()=>{if(!confirm('تطبيق الفترة المحددة الآن؟ الباقة المدفوعة تحتاج تسوية يدوية لاحقًا.'))return;try{await api(base+'/renewals/'+r.id+'/apply',{});await refresh();}catch(e){status.textContent=renewalMessage(e);}}));
    }
    main.append(card);
  }
  await scheduledPlanChangePanel(main,base,billing,pending,refresh,data.observed_at);
  if(pending)return;
  if(s&&!['active','cancelled'].includes(s.status)){main.append(h('p',{},'يلزم إنهاء معالجة الاشتراك الحالي قبل جدولة التجديد.'));return;}
  // URL supplies identifiers only. The authenticated endpoint supplies immutable terms.
  const selected=query();let plans=[];
  if(selected.code&&Number.isInteger(selected.version)&&selected.version>0){
    try{plans.push((await api(base+'/renewals/plans/'+encodeURIComponent(selected.code)+'/'+selected.version)).plan);}
    catch(e){status.textContent=renewalMessage(e);return;}
  }else{let after='';do{const page=await api('/api/public/commercial/plans?limit=100&after='+encodeURIComponent(after));plans.push(...page.plans);after=page.next_after;}while(after);}
  if(!plans.length){main.append(h('p',{},'لا توجد باقات منشورة.'));return;}
  const choice=selectField('الإصدار المنشور',plans.map((p,i)=>[String(i),p.definition.name+' · إصدار '+p.version+' · '+price(p.definition.price)]),'0');
  const start=field('بداية الفترة — UTC','datetime-local',s?s.period_end.slice(0,19):new Date().toISOString().slice(0,19),{required:true,step:1}),terms=h('div'),consent=h('input',{type:'checkbox'}),form=h('section',{class:'access-form'},choice.node,start.node,terms,h('label',{},consent,' أوافق على الباقة والسعر والفترة الموضحة؛ لا تحصيل تلقائي.'));
  const worker=h('input',{type:'checkbox'});if(s)form.append(h('label',{},worker,' أوافق على تطبيق هذا التجديد الواحد بعامل عند الاستحقاق، حتى خمس محاولات؛ دون تحصيل أو تجديد لاحق.'));
  const recurring=h('input',{type:'checkbox'}),cycles=field('عدد الدورات — من 2 إلى 24','number','2',{min:2,max:24,step:1}),cap=field('سقف المبلغ الإجمالي بأصغر وحدة للعملة','number','0',{min:0,step:1}),late=selectField('التعامل مع الفترات المنتهية',[['','اختر سياسة التأخر'],['reject_expired','إيقاف التنفيذ عند فترة منتهية'],['skip_expired','تجاوز الفترات المنتهية دون فواتير']],'');
  if(s)form.append(h('label',{},recurring,' أوافق مستقلًا على سلسلة تجديد محدودة بنفس إصدار الباقة والسعر؛ دون تحصيل تلقائي.'),cycles.node,cap.node,late.node);
  let key=newRequestKey(),busy=false;
  const getPeriod=()=>{const from=new Date(start.input.value+'Z').toISOString();const interval=plans[Number(choice.input.value)].definition.price.interval;if(recurring.checked&&s){const anchor=new Date(s.cycle_anchor||s.period_start),day=anchor.getUTCDate();anchor.setUTCDate(1);anchor.setUTCMonth(anchor.getUTCMonth()+(interval==='year'?12:1)*((s.cycle_index||0)+2));anchor.setUTCDate(Math.min(day,new Date(Date.UTC(anchor.getUTCFullYear(),anchor.getUTCMonth()+1,0)).getUTCDate()));return [from,anchor.toISOString()];}return [from,endOf(from,interval)];};
  function draw(){key=newRequestKey();consent.checked=false;worker.checked=false;const p=plans[Number(choice.input.value)];try{const [from,until]=getPeriod();terms.replaceChildren(policyTerms(p.definition),h('p',{},'تستند استمرارية الوصول أثناء انتظار البديل إلى سياسة العقد السابق. لا تُمنح مزايا البديل قبل التسوية وبدء فترته.'),h('p',{},price(p.definition.price)+' / '+(p.definition.price.interval==='year'?'سنة':'شهر')),h('p',{dir:'ltr'},from+' — '+until),h('p',{},'الأعضاء: '+(p.definition.limits.users??'غير محدود')+' · المواقع: '+(p.definition.limits.sites??'غير محدود')+' · الأجهزة: '+(p.definition.limits.devices??'غير محدود')),h('p',{},Object.entries({certificates:'الشهادات',invitations:'الدعوات',reports:'التقارير'}).map(([k,v])=>v+': '+(p.definition.features[k]?'متاح':'غير مشمول')).join(' · ')));}catch{terms.replaceChildren(h('p',{},'حدد تاريخًا صالحًا.'));}}
  for(const node of [recurring,cycles.input,cap.input,late.input])node.addEventListener('change',()=>{key=newRequestKey();consent.checked=false;});
  recurring.addEventListener('change',()=>{draw();});
  worker.addEventListener('change',()=>{key=newRequestKey();consent.checked=false;});
  choice.input.addEventListener('change',draw);start.input.addEventListener('input',draw);draw();
  const submit=button(s?'تأكيد جدولة تجديد واحد':'تأكيد الاشتراك الجديد',async()=>{
    if(busy)return;
    if(!start.input.reportValidity()||!consent.checked){status.textContent='حدد الفترة ووافق على الشروط المعروضة.';return;}
    busy=true;submit.disabled=true;choice.input.disabled=true;start.input.disabled=true;consent.disabled=true;worker.disabled=true;for(const n of [recurring,cycles.input,cap.input,late.input])n.disabled=true;
    try{const p=plans[Number(choice.input.value)],[from,until]=getPeriod();await api(base+(s?'/renewals':'/billing/enroll'),{plan_code:p.plan_code,version:p.version,revision:s?.revision||0,request_key:key,period_start:from,period_end:until,consent:true,worker_consent:worker.checked,...(recurring.checked?{recurrence:{consent:true,cycles:Number(cycles.input.value),amount_cap_minor:Number(cap.input.value),late_policy:late.input.value}}:{})});await refresh();}catch(e){status.textContent=renewalMessage(e);}finally{busy=false;submit.disabled=false;choice.input.disabled=false;start.input.disabled=false;consent.disabled=false;worker.disabled=false;for(const n of [recurring,cycles.input,cap.input,late.input])n.disabled=false;}
  });form.append(submit);main.append(form);
}
