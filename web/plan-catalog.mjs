import {usagePolicyTerms,usageLabels,storageScopeLabels} from './tenant-usage.mjs';
import {policyTerms} from './subscription-access.mjs';
import {tenantDirectoryPanel} from './tenant-directory.mjs';
import {reconciliationPanel} from './tenant-reconciliation.mjs';
import {api, button, check, field, h, selectField, toast} from './ui.mjs';

const base='/api/admin/commercial/plans';
const limits={sites:'المواقع', devices:'الأجهزة', users:'المستخدمون'};
const features={certificates:'الشهادات', invitations:'الدعوات', reports:'التقارير'};

export async function planCatalog(host, selected=''){
  const catalog=await api(base);
  const row=catalog.plans.find(plan=>plan.code===selected);
  const draft=row?.draft;
  const heading=h('div',{class:'admin-heading'},h('h1',{},'دليل الباقات'));
  const chooser=selectField('الباقة',[['','إنشاء باقة جديدة'],...catalog.plans.map(plan=>[plan.code,plan.draft.name+' · '+plan.code])],row?.code);
  chooser.input.addEventListener('change',()=>planCatalog(host,chooser.input.value).catch(e=>toast(e.message,true)));
  const code=field('رمز الباقة','text',row?.code,{required:true,pattern:'[a-z0-9][a-z0-9-]{0,47}',maxlength:48,disabled:!!row,dir:'ltr'});
  const name=field('اسم الباقة','text',draft?.name,{required:true,maxlength:160});
  const interval=selectField('فترة السعر',[['','اختر الفترة'],['month','شهري'],['year','سنوي']],draft?.price.interval);
  const currency=selectField('عملة السعر',[['','اختر العملة'],...Object.keys(catalog.currencies)],draft?.price.currency);
  interval.input.required=true;
  currency.input.required=true;
  const amount=field('السعر بأصغر وحدة نقدية','text',draft?.price.amount_minor,{required:true,pattern:'[0-9]+',inputmode:'numeric',dir:'ltr'});
  const hint=h('p',{class:'muted small'});
  function updateUnit(){
    hint.textContent=currency.input.value?'كل وحدة من '+currency.input.value+' تساوي '+(10**catalog.currencies[currency.input.value])+' من الوحدات الصغرى.':'';
  }
  currency.input.addEventListener('change',updateUnit);
  updateUnit();
  const quotas=Object.fromEntries(Object.keys(limits).map(key=>[key,field('حد '+limits[key],'number',draft?.limits[key],{min:0,max:2147483647,step:1})]));
  const flags=Object.fromEntries(catalog.features.map(key=>[key,check(features[key],draft?.features[key])]));
  const grace=field('فترة السماح بالأيام','number',draft?.access_policy?.grace_days??0,{min:0,max:365,step:1,required:true});
  const pendingAccess=selectField('الوصول أثناء انتظار تسوية البديل',[['deny','إيقاف الوصول حتى تفعيل البديل'],['previous_contract','استمرار العقد السابق ضمن موعده وحدوده']],draft?.access_policy?.pending_access||'deny');
  const usageEnabled=check('تفعيل حصص الاستخدام لهذا الإصدار',draft?.usage_policy?.enabled??false);
  const usageLimits=Object.fromEntries(Object.entries(usageLabels).map(([key,label])=>[key,field(label,'number',draft?.usage_policy?.limits[key],{min:0,max:Number.MAX_SAFE_INTEGER,step:1})]));
  const storageScope=selectField('الأصناف الداخلة في حد التخزين',Object.entries(storageScopeLabels),draft?.usage_policy?.storage_scope||(row?'chat_files-v1':'registered-v2'));
  const exportBytesEnabled=check('قياس بايتات ملفات التصدير الخلفية في هذا الإصدار',draft?.usage_policy?Object.prototype.hasOwnProperty.call(draft.usage_policy.limits,'export_bytes'):!row);
  usageLimits.export_bytes.input.disabled=!exportBytesEnabled.input.checked;
  exportBytesEnabled.input.addEventListener('change',()=>{usageLimits.export_bytes.input.disabled=!exportBytesEnabled.input.checked;});
  const previewEnabled=check('إتاحة محاكاة الاحتساب النسبي فقط',draft?.proration_preview?.enabled??false);
  const previewBasis=selectField('أساس المحاكاة',[['seconds','الزمن الدقيق'],['days','أيام كاملة وحدود منتصف الليل UTC']],draft?.proration_preview?.basis||'seconds');
  const previewRounding=selectField('تقريب كل قيمة جزئية',[['half_up','النصف لأعلى'],['down','لأسفل']],draft?.proration_preview?.rounding||'half_up');
  const save=h('button',{type:'submit',class:'btn'},'حفظ مسودة الباقة');
  const form=h('form',{class:'card form-card'},code.node,name.node,currency.node,amount.node,hint,interval.node,
    h('h3',{},'حدود الباقة'),h('p',{class:'muted small'},'اترك الحد فارغًا لعدد غير محدود.'),
    Object.values(quotas).map(x=>x.node),h('h3',{},'الميزات المضمّنة'),Object.values(flags).map(x=>x.node),h('h3',{},'سياسة الوصول بعد انتهاء الفترة'),grace.node,pendingAccess.node,
    h('p',{},'من ٠ إلى ٣٦٥ يومًا؛ الصفر يعطل السماح. السياسة تثبت في الإصدار والعقد ولا تغير العقود القائمة. الاستمرار لا يمنح ميزات بديل غير مسوّى.'),h('h3',{},'حصص الاستخدام الاختيارية'),usageEnabled.node,storageScope.node,
    h('p',{},'اختيار المخزون المسجل يشمل الوسائط المرفوعة بملكية صريحة والصادرات المحتفظ بها ولقطات التحليل المملوكة، مع ملفات الشات والحجوزات. الإصدارات القديمة تظل على ملفات الشات وحدها حتى اختيار نطاق جديد في إصدار جديد.'),
    usageLimits.chat_messages.node,usageLimits.export_jobs.node,usageLimits.storage_bytes.node,exportBytesEnabled.node,usageLimits.export_bytes.node,
    h('p',{},'الرسائل ومهام التصدير وبايتات الملفات المُنجزة لكل فترة اشتراك. تعطيل قياس البايتات يعني أن التاريخ السابق غير معروف؛ لا يعني صفرًا. التخزين المحتفظ به لا يتجدد مع الفترة. الفارغ في مقياس مفعّل غير محدود والصفر يمنع الإضافة. لا حذف للبيانات ولا رسوم إضافية.'),h('h3',{},'سياسة المحاكاة المالية'),previewEnabled.node,previewBasis.node,previewRounding.node,h('p',{},'محاكاة محفوظة فقط؛ لا تمنح رصيدًا ولا تغير الفاتورة أو الاشتراك. السعر الكامل يبقى مطبقًا على التغيير الفعلي.'),save);
  function lockEditor(){
    const controls=[chooser.input,...form.elements].filter(input=>!input.disabled);
    for(const input of controls)input.disabled=true;
    return ()=>{for(const input of controls)input.disabled=false;};
  }
  const history=row?(await api(base+'/'+encodeURIComponent(row.code)+'/versions')).versions:[];
  const publish=button('نشر المسودة المحفوظة',async()=>{
    const unlock=lockEditor();
    try{
      await api(base+'/'+encodeURIComponent(row.code)+'/publish',{revision:row.revision});
      await planCatalog(host,row.code);toast('نُشر إصدار الباقة.');
    }finally{unlock();}
  });
  publish.disabled=!row||history.some(x=>x.source_revision===row.revision);
  form.addEventListener('input',()=>{publish.disabled=true;});
  form.addEventListener('submit',async event=>{
    event.preventDefault();
    if(save.disabled||!form.reportValidity())return;
    const minor=Number(amount.input.value);
    if(!Number.isSafeInteger(minor)){toast('السعر يتجاوز حد الأعداد الصحيحة المدعومة.',true);return;}
    const usageValues=Object.fromEntries(Object.entries(usageLimits).map(([key,x])=>[key,x.input.value===''?null:Number(x.input.value)]));
    if(!exportBytesEnabled.input.checked)delete usageValues.export_bytes;
    if(Object.values(usageValues).some(x=>x!==null&&!Number.isSafeInteger(x))){toast('حد الاستخدام يجب أن يكون عددًا صحيحًا آمنًا.',true);return;}
    const definition={usage_policy:{enabled:usageEnabled.input.checked,limits:usageValues,storage_scope:storageScope.input.value},name:name.input.value,proration_preview:{enabled:previewEnabled.input.checked,basis:previewBasis.input.value,rounding:previewRounding.input.value},access_policy:{grace_days:Number(grace.input.value),pending_access:pendingAccess.input.value},price:{interval:interval.input.value,currency:currency.input.value,amount_minor:minor},
      limits:Object.fromEntries(Object.entries(quotas).map(([key,x])=>[key,x.input.value===''?null:Number(x.input.value)])),
      features:Object.fromEntries(Object.entries(flags).map(([key,x])=>[key,x.input.checked]))};
    const unlock=lockEditor();
    try{
      const saved=await api(base+'/'+encodeURIComponent(code.input.value),{revision:row?.revision??0,definition},'PUT');
      await planCatalog(host,saved.code);toast('حُفظت مسودة الباقة.');
    }catch(e){
      toast(e.status===409?'تغيرت المسودة في جلسة أخرى. أعد تحميل الباقة قبل الحفظ.':e.message,true);
    }finally{unlock();}
  });
  host.replaceChildren(heading,h('p',{class:'notice'},'نشر سعر في الدليل يحفظ إصدارًا ثابتًا. تفعيل اشتراك المستأجر وتحصيل المبلغ عمليتان منفصلتان.'),chooser.node,form);
  const reconciliation=h('div',{},reconciliationPanel());
  host.append(tenantDirectoryPanel(id=>{reconciliation.replaceChildren(reconciliationPanel(id));reconciliation.scrollIntoView({block:'start'});}),reconciliation);
  if(row)host.append(publish,h('h2',{},'الإصدارات المنشورة'));
  for(const version of history){
    const snapshot=version.definition,p=snapshot.price;
    host.append(h('details',{class:'card mini'},h('summary',{},'الإصدار '+version.version+' · '+snapshot.name),
      h('p',{},p.amount_minor+' '+p.currency+' بالوحدات الصغرى · '+(p.interval==='month'?'شهري':'سنوي')),
      h('p',{},Object.entries(snapshot.limits).map(([key,v])=>limits[key]+' '+(v??'غير محدود')).join(' · ')),
      h('p',{},Object.keys(features).filter(key=>snapshot.features[key]).map(key=>features[key]).join(' · ')||'لا توجد ميزات اختيارية'),policyTerms(snapshot),usagePolicyTerms(snapshot),
      h('p',{},snapshot.proration_preview?.enabled?'محاكاة فقط: '+snapshot.proration_preview.basis+' · '+snapshot.proration_preview.rounding+'؛ التقريب لكل قيمة قبل الفرق.':'محاكاة الاحتساب النسبي معطلة.'),
      h('time',{datetime:version.published_at},new Date(version.published_at).toLocaleString('ar'))));
  }
}
