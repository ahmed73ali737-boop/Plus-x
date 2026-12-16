import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';

const groups={
  storage:{chat_files:'ملفات المحادثة',public_media:'الوسائط المسجلة',audit_exports:'صادرات التدقيق وحجوزاتها',analytics_snapshots:'لقطات التحليلات'},
  retention_classes:{chat_days:'المحادثات',media_days:'الوسائط',support_days:'الدعم',export_days:'التصدير من تاريخ الطلب'}
};
const areas={storage:'سقوف التخزين حسب الصنف',retention_classes:'مدد الاحتفاظ حسب الصنف',download:'سقف التنزيل اليومي',proration:'رصيد فرق السعر',payment:'مراجعة رد المدفوعات',tax:'ترقيم وتقريب المسودات الضريبية',retention:'حد الاحتفاظ عند الإغلاق'};
const modes={carry:'ترحيل الرصيد',refund_review:'مراجعة الاسترداد',offset:'مقاصة بسقف محدد'};
const rounding={down:'حذف الكسر',half_up:'إلى الأقرب مع رفع النصف'};
const help={
  storage:'أدخل حد كل صنف بالبايت. يمنع الصفر زيادة الحجم. تسري الحدود مع قيود الخطة الحالية، ولا تحذف الملفات الموجودة.',
  retention_classes:'بالأيام. يأخذ الإغلاق الموحد أطول مدة للمحادثات والوسائط والدعم مع الحد العام. تحتفظ الصادرات الجديدة بمدة مستقلة لا تمدّد التنزيل، وتشغل حصة التخزين حتى تنظيفها.',
  download:'يسري فورًا على مجموع البايتات المصرح بتنزيلها لمرفقات المحادثة وصادرات التدقيق في يوم UTC. تحتسب المحاولات المنقطعة. يمنع الصفر أي تنزيل جديد بحجم موجب.',
  proration:'اختر طريقة معالجة الرصيد التجريبي والعملة. أدخل سقف المقاصة بأصغر وحدة نقدية عند اختيارها.',
  payment:'تُطلب المراجعة عند تجاوز نسبة المبلغ المسترد هذا الحد. كل 100 نقطة أساس تساوي 1٪. تبقى مراجعات المطابقة الإلزامية سارية.',
  tax:'تخص الضوابط المسودات الجديدة فقط. عند التقييد أدخل حتى 100 معدل أو مرجع إعفاء مسبوق بعلامة # دون تكرار، وافصل بفواصل. كل 100 نقطة أساس تعادل 1%. يشمل النطاق يومي البداية والنهاية. يلزم إجراء معاينة قبل الحفظ ولا تُصدر فاتورة قانونية.',
  retention:'يسري الحد الأدنى فعليًا عند الإغلاق. اختر مدة إغلاق تساويه أو تتجاوزه. لا يصرّح هذا الإعداد بمحو البيانات.'
};
export function scopeLabel(v){
  return v.treatments?' · '+v.jurisdiction+' · '+v.currency+' · '+v.starts_on+' — '+v.ends_on+' · '+v.treatments:'';
}
function describe(area,v){
  if(!v)return 'غير مفعّلة';
  if(groups[area])return Object.entries(groups[area]).map(([k,label])=>label+' '+v[k]+(area==='storage'?' بايت':' يوم')).join(' · ');
  if(area==='download')return 'السقف اليومي '+v.daily_bytes+' بايت';
  if(area==='payment')return 'حد المراجعة '+v.refund_limit_bps+' نقطة أساس';
  if(area==='tax')return v.prefix+' · '+rounding[v.rounding]+scopeLabel(v);
  if(area==='retention')return 'الحد الأدنى بالأيام '+v.minimum_days;
  return modes[v.credit_mode]+' · '+v.currency+(v.credit_mode==='offset'?' · السقف '+v.offset_cap_minor:'');
}

function inputs(area,currencies,v){
  const fields={};
  function choice(key,label,options){
    const item=selectField(label,[['','اختر'],...Object.entries(options)],v[key]);
    item.input.required=true;
    fields[key]=item;
  }
  function integer(key,label,min,max){
    fields[key]=field(label,'number',v[key],{min,max,step:1,required:true});
  }
  if(groups[area]){
    const bytes=area==='storage';
    for(const [key,label] of Object.entries(groups[area]))
      integer(key,label+(bytes?' بالبايت':' بالأيام'),bytes?0:1,bytes?Number.MAX_SAFE_INTEGER:36500);
  }else if(area==='proration'){
    choice('credit_mode','معالجة الرصيد',modes);
    choice('currency','عملة سياسة الرصيد',Object.fromEntries(currencies.map(c=>[c,c])));
    integer('offset_cap_minor','سقف المقاصة بأصغر وحدة',1,Number.MAX_SAFE_INTEGER);
    const update=()=>{
      const hidden=fields.credit_mode.input.value!=='offset';
      fields.offset_cap_minor.node.hidden=hidden;
      fields.offset_cap_minor.input.disabled=hidden;
    };
    fields.credit_mode.input.addEventListener('change',update);
    update();
  }else if(area==='tax'){
    fields.prefix=field('بادئة المسودة من حرف إلى ثمانية أحرف إنجليزية كبيرة','text',v.prefix,
      {required:true,maxlength:8,pattern:'[A-Z]{1,8}',dir:'ltr'});
    choice('rounding','تقريب سياسة المسودات',rounding);
    fields.scope=selectField('نطاق مسودات الضريبة',[['open','البادئة والتقريب فقط'],['restricted','تقييد الولاية والفترة والمعاملات']],v.treatments?'restricted':'open');
    fields.jurisdiction=field('ولاية سياسة المسودات','text',v.jurisdiction,{required:true,maxlength:11,dir:'ltr',pattern:'[A-Z]{2}(-[A-Z0-9]{1,8})?',placeholder:'US-CA'});
    choice('currency','عملة سياسة المسودات',Object.fromEntries(currencies.map(c=>[c,c])));
    fields.starts_on=field('بداية نطاق المسودات','date',v.starts_on,{required:true});
    fields.ends_on=field('نهاية نطاق المسودات','date',v.ends_on,{required:true});
    fields.treatments=field('المعدلات بنقاط الأساس ومراجع الإعفاء المسموحة','text',v.treatments,{required:true,dir:'ltr',maxlength:5000,placeholder:'500,1500,#EX1'});
    const update=()=>{
      for(const k of ['jurisdiction','currency','starts_on','ends_on','treatments']){
        fields[k].node.hidden=fields[k].input.disabled=fields.scope.input.value!=='restricted';
      }
      fields.ends_on.input.min=fields.starts_on.input.value;
    };
    fields.scope.input.addEventListener('change',update);
    fields.starts_on.input.addEventListener('input',update);
    update();
  }else if(area==='download'){
    integer('daily_bytes','سقف التنزيل اليومي بالبايت',0,Number.MAX_SAFE_INTEGER);
  }else if(area==='payment'){
    integer('refund_limit_bps','حد الرد بنقاط الأساس من 0 إلى 10000',0,10000);
  }else integer('minimum_days','الحد الأدنى للاحتفاظ بالأيام',1,36500);
  return {
    nodes:Object.values(fields).map(f=>f.node),
    read:()=>{
      const values=Object.fromEntries(Object.entries(fields).filter(([key,f])=>
        area!=='tax'||(key!=='scope'&&!f.input.disabled)).map(([key,{input}])=>
        [key,input.disabled?0:input.type==='number'?input.valueAsNumber:input.value]));
      if(area==='tax'&&values.treatments)values.treatments=values.treatments.split(/[,،]/)
        .map(x=>x.trim().replace(/[٠-٩۰-۹]/g,d=>String(d.charCodeAt(0)%16))).join(',');
      return values;
    }
  };
}

export async function decisionPanel(main,base,data){
  const title='سياسات المساحة';
  const area=selectField('مجال السياسة',Object.entries(areas),'proration');
  const status=h('p',{role:'status'}),current=h('p',{style:'overflow-wrap:anywhere'}),editor=h('div'),history=h('div'),more=h('div');
  const refresh=button('تحديث السياسة',()=>load());
  const panel=h('section',{'aria-label':title},h('h2',{},title),
    h('p',{},'السياسات المالية للمحاكاة فقط. تُحفظ كل مراجعة دون تغيير السجل السابق.'),
    area.node,refresh,status,current,editor,h('h3',{},'سجل السياسة'),history,more);
  main.append(panel);
  let revision=0,key,resetKey,selected;
  const path=()=>base+'/service-settings/policies/'+selected;
  function busy(value){
    area.input.disabled=refresh.disabled=value;
    for(const el of panel.querySelectorAll('fieldset'))el.disabled=value;
    for(const el of panel.querySelectorAll('button[type=button]'))el.disabled=value;
  }
  function edit(values){
    key=newRequestKey();
    const controls=inputs(selected,data.currencies,values||{});
    const form=h('form',{class:'access-form'},h('p',{},help[selected]),
      h('fieldset',{style:'min-width:0;border:0;padding:0'},controls.nodes,
        h('button',{type:'submit',class:'btn'},'حفظ السياسة'),
        ...(currentEnabled?[button('تعطيل السياسة',()=>save(null,resetKey))]:[])));
    form.addEventListener('input',()=>{key=newRequestKey();});
    form.addEventListener('submit',async e=>{
      e.preventDefault();
      if(form.reportValidity())await save(controls.read(),key);
    });
    editor.replaceChildren(form);
  }
  let currentEnabled=false;
  async function save(values,request_key){
    busy(true);
    status.textContent='جارٍ حفظ السياسة…';
    try{
      const result=await api(path(),{values,revision,request_key},'PUT');
      await load(null,'حُفظ الإصدار '+result.item.revision+' · عُرضت الحالة الحالية.');
    }catch(e){
      status.textContent=e.message==='DECISION_STALE'?'تغيّرت السياسة في جلسة أخرى. حدّث السياسة وراجع القيم قبل الحفظ.':
        e.status===422?'راجع القيم والحدود المطلوبة.':msg(e);
    }finally{busy(false);}
  }
  async function load(before=null,notice=''){
    selected=area.input.value;
    if(!before){
      current.replaceChildren();editor.replaceChildren();history.replaceChildren();more.replaceChildren();
    }
    busy(true);
    status.textContent='جارٍ تحميل السياسة…';
    try{
      const page=await api(path()+(before?'?before='+before:''));
      if(!before){
        const latest=page.items[0];
        revision=latest?.revision||0;
        currentEnabled=!!latest?.values;
        resetKey=newRequestKey();
        current.textContent=latest?'الإصدار الحالي '+revision+' · '+describe(selected,latest.values):'لم تُحفظ سياسة لهذا المجال بعد.';
        if(data.writable)edit(latest?.values);
        else editor.replaceChildren(h('p',{},help[selected]));
      }
      for(const row of page.items){
        const item=h('article',{style:'overflow-wrap:anywhere'},h('p',{},'الإصدار '+row.revision+' · '+describe(selected,row.values)+' · ',h('bdi',{},row.created_at)));
        if(data.writable && row.values)item.append(button('تحميل الإصدار '+row.revision,()=>{
          edit(row.values);
          status.textContent='حُمّلت القيم للمراجعة. احفظ السياسة لإنشاء إصدار جديد.';
          editor.querySelector('select,input').focus();
        }));
        history.append(item);
      }
      more.replaceChildren();
      if(page.next_before)more.append(button('إصدارات أقدم',()=>load(page.next_before)));
      status.textContent=notice;
    }catch(e){status.textContent=(notice?'حُفظ التغيير. ':'')+'تعذّر تحميل السياسة. '+msg(e);}
    finally{busy(false);}
  }
  area.input.addEventListener('change',()=>load());
  await load();
}
