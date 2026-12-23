import {api,button,h,msg} from './ui.mjs';

export const usageLabels={chat_messages:'رسائل الشات',export_jobs:'مهام التصدير الخلفية',storage_bytes:'التخزين المحتفظ به بالبايت',export_bytes:'بايتات ملفات التصدير الخلفية المُنجزة'};
export const storageScopeLabels={'chat_files-v1':'ملفات الشات فقط — نطاق الإصدار السابق','registered-v2':'ملفات الشات والوسائط المسجلة والتصدير المحتفظ به ولقطات التحليل المملوكة'};
const inventoryLabels={chat_files:'ملفات الشات',public_media:'وسائط عامة مسجلة باسم المستأجر',audit_exports:'ملفات تصدير خاصة محتفظ بها',analytics_snapshots:'لقطات تحليل مملوكة للمستأجر',export_reservations:'حجوزات ملفات التصدير قبل الإتاحة'};
const quotaErrors={
  TENANT_USAGE_STORAGE_BYTES_EXCEEDED:'الحجم يتجاوز حصة التخزين في إصدار العقد النافذ. بقيت البيانات الحالية محفوظة؛ راجع المخزون والحجوزات قبل إعادة المحاولة.',
  TENANT_USAGE_EXPORT_BYTES_EXCEEDED:'حجم ملف التصدير يتجاوز البايتات المتبقية في الفترة. ضيّق مرشحات التصدير أو راجع الباقة ثم أعد التجهيز.',
  TENANT_USAGE_EXPORT_JOBS_EXCEEDED:'وصل عدد مهام التصدير المحتسبة والمحجوزة إلى حد الفترة. يمكنك إلغاء مهمة منتظرة أو مراجعة الباقة.',
  SUBSCRIPTION_INACTIVE:'الاشتراك لا يمنح استخدامًا جديدًا الآن. تبقى البيانات والسجلات السابقة متاحة بحسب صلاحياتك.',
  UNSUBSCRIBED_GRACE_ENDED:'انتهت مهلة العمليات الجديدة المعلنة للمساحة غير المشتركة. راجع حالة الوصول أو الاشتراك؛ السجل السابق محفوظ.',
  AUDIT_EXPORT_QUOTA:'بلغت المهام المحتفظ بها حد التشغيل الآمن للمساحة أو الخادم. انتظر انتهاء صلاحية المهام وتنظيفها ثم أعد المحاولة.',
  AUDIT_EXPORT_EXPIRED:'انتهت صلاحية هذه المهمة. اطلب مهمة جديدة بمرشحات مناسبة إذا كنت تحتاج ملفًا جديدًا.',
  AUDIT_EXPORT_STORAGE_LOW:'المساحة التشغيلية المتاحة للملفات المؤقتة منخفضة. أعد المحاولة بعد استعادة سعة القرص.',
  TENANT_SUSPENDED:'المساحة موقوفة حاليًا. لا يمكن إضافة تخزين أو تجهيز تصدير جديد.',
  USAGE_OPERATION_CONFLICT:'مرجع العملية مرتبط بحجم سابق مختلف. حدّث حالة المهمة قبل المحاولة.'
};
export const usageError=error=>quotaErrors[error?.message]||msg(error);
const amount=value=>new Intl.NumberFormat('ar-YE').format(value);

export function usagePolicyTerms(definition){
  const p=definition.usage_policy,scope=p?.storage_scope||'chat_files-v1';
  return h('section',{},h('h3',{},'حصص الاستخدام'),
    h('p',{},p?.enabled?Object.entries(usageLabels).map(([key,label])=>label+': '+(Object.prototype.hasOwnProperty.call(p.limits,key)?p.limits[key]??'غير محدود':'غير مقاس؛ لا سجل كامل للفترات السابقة')).join(' · '):'حصص الاستخدام الاختيارية غير مفعلة.'),
    h('p',{},'نطاق التخزين في هذا الإصدار: '+storageScopeLabels[scope]+'.'),
    p?.enabled?h('p',{},'الرسائل ومهام التصدير وبايتات الملفات المُنجزة لكل فترة. التخزين لا يُصفّر عند التجديد. البايتات تمثل حجم الملف المُجهز، ولا تقيس مرات التنزيل أو حركة الشبكة. لا رسوم إضافية ولا حذف عند خفض الحد.'):null);
}

const thresholdLabels={ok:'طبيعي',near_limit:'قريب من الحد',exhausted:'نفدت الحصة',over_limit:'تجاوز الحد',unlimited:'غير محدود',unmetered:'غير مقاس',inactive:'غير نافذ'};

function metricLine(data,key,value){
  if(key==='export_bytes'&&!value.metered)return h('p',{},usageLabels[key]+': غير مقاس في هذا الإصدار؛ إجمالي التاريخ السابق غير معروف. لا يعني ذلك صفر بايت أو حصة غير محدودة.');
  const cap=value.metered?(value.limit===null?'غير محدود':amount(value.limit)):'غير محدد بسياسة قياس';
  const remaining=!data.allowance_available||!value.metered?'لا يوجد استحقاق استخدام مقاس نافذ':value.remaining===null?'غير محدود':amount(value.remaining);
  const breakdown=value.metered&&value.reserved!=null&&value.committed!=null?
    ' · '+(key==='storage_bytes'?'المحتفظ به':'المستهلك')+': '+amount(value.committed)+' · المحجوز: '+amount(value.reserved):'';
  const utilization=value.utilization_pct!=null?' · الاستخدام: '+amount(value.utilization_pct)+'%':'';
  const stateLabel=value.threshold_state&&thresholdLabels[value.threshold_state]?' · الحالة: '+thresholdLabels[value.threshold_state]:'';
  const exhausted=value.remaining===0&&!value.over_limit;
  return h('p',{},usageLabels[key]+': '+amount(value.used)+' / '+cap+' · المتبقي: '+remaining+breakdown+
    (exhausted?' · نفدت الحصة. '+(value.reserved?'راجع حجوزات التصدير المعلّقة.':key==='storage_bytes'?'راجع المخزون أو حدود الباقة.':'انتظر التجديد أو راجع حدود الباقة.'):'')+
    (value.over_limit?' · تجاوز الحد بمقدار '+amount(value.used-value.limit)+'. البيانات الحالية محفوظة. راجع حدود الباقة قبل إضافة استخدام جديد.':'')+
    utilization+stateLabel+
    (value.reset_at?' · الفترة حتى '+new Date(value.reset_at).toLocaleString('ar'):key==='storage_bytes'?' · لا إعادة ضبط عند التجديد':' · لا موعد إعادة ضبط نشط'));
}

function csvCell(value){
  const text=value==null?'':String(value);
  const safe=/^[=+\-@\t\r]/.test(text)?"'"+text:text;
  return /[",\r\n]/.test(safe)?'"'+safe.replace(/"/g,'""')+'"':safe;
}

function exportUsageCsv(data){
  const rows=[['metric','used','committed','reserved','limit','remaining','utilization_pct','threshold_state','storage_scope','period_start','period_end','as_of']];
  for(const [key,value] of Object.entries(data.metrics)){
    rows.push([key,value.used,value.committed,value.reserved,value.limit,value.remaining,value.utilization_pct,value.threshold_state,
      value.storage_scope||'',data.period?.period_start||'',data.period?.period_end||'',data.as_of||''].map(csvCell));
  }
  const url=URL.createObjectURL(new Blob(['\ufeff'+rows.map(r=>r.join(',')).join('\r\n')+'\r\n'],{type:'text/csv;charset=utf-8'}));
  h('a',{href:url,download:'tenant-usage.csv'}).click();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
}

function inventoryPanel(data){
  const inventory=data.storage_inventory;if(!inventory)return null;
  const scope=inventory.quota_scope,wide=scope==='registered-v2';
  return h('section',{class:'card mini'},h('h3',{},'المخزون المسجل المعروف'),
    data.category_limits?h('section',{},h('h4',{},'حدود الأصناف · إصدار '+data.category_limits.revision),
      ...Object.entries(data.category_limits.categories).map(([k,row])=>h('p',{},
        inventoryLabels[k]+' · مستخدم '+amount(row.used)+' من '+amount(row.limit)+' بايت · متبقٍ '+amount(row.remaining)+
        (row.over_limit?' · تجاوز السقف، أُوقفت الزيادة':''))),
      h('small',{},'تشمل الصادرات حجوزاتها. قد يكون الحد المتاح بموجب الخطة أصغر.')):null,
    h('p',{},'مقام حد التخزين: '+storageScopeLabels[scope]+'. '+(wide?'يشمل الحجوزات قبل نشر ملفات التصدير.':'لا تُضاف الوسائط أو الصادرات إلى مقام حد هذا الإصدار القديم.')),
    h('table',{},h('thead',{},h('tr',{},h('th',{scope:'col'},'الصنف'),h('th',{scope:'col'},'بايت'),h('th',{scope:'col'},'ضمن حد هذا الإصدار'))),
      h('tbody',{},Object.entries(inventoryLabels).map(([key,label])=>h('tr',{},h('th',{scope:'row'},label),h('td',{},amount(inventory[key])),h('td',{},wide||key==='chat_files'?'نعم':'خارج نطاق الحد'))))),
    h('p',{},'المحتفظ به فعليًا في السجلات: '+amount(inventory.retained_bytes)+' بايت. الحجوزات: '+amount(inventory.export_reservations)+' بايت. مجموع السعة المسجلة والحجوزات: '+amount(inventory.capacity_bytes)+' بايت.'),
    inventory.expired_export_bytes==null?null:h('p',{},'ضمن المخزون المحتفظ به، ملفات منتهية الصلاحية للتصدير بحجم '+amount(inventory.expired_export_bytes)+' بايت ولقطات تحليل منتهية بحجم '+amount(inventory.expired_snapshot_bytes)+' بايت. لا تُضاف هذه الأحجام مرتين. '+(inventory.legal_hold?'الحجز القانوني مفعّل ويمنع تنظيف هذه الملفات.':'الحجز القانوني غير مفعّل. يبقى الحجم محسوبًا حتى التنظيف الفعلي.')),
    h('p',{},'تُحسب الوسائط مرة لكل مستأجر وبصمة ملف، ولو استُخدمت في أكثر من صفحة. الملف نفسه لدى مستأجر آخر له احتساب مستقل. انتهاء صلاحية تصدير أو لقطة لا يخفض المخزون حتى التنظيف الفعلي.'),
    h('p',{},'راجع ',h('a',{href:'/certificates',target:'_blank',rel:'noopener'},'مساحة ملفات الشهادات في حسابي'),' للجرد الخاص بحساب الدخول. وتظهر أحجام اللقطات غير المسندة ضمن سجل التقارير المتاح لك.'),
    h('p',{class:'muted small'},'لا تشمل هذه الأرقام وسائط قديمة بلا تسجيل ملكية، أو أصول الشهادات، أو روابط خارجية، أو لقطات المنصة غير المسندة لمستأجر، أو قاعدة البيانات وملفات التشغيل والتجهيز المؤقتة. أحجام هذه الأصناف غير معروفة هنا، وليست صفرًا.'));
}

export function tenantUsagePanel(tenantId){
  const host=h('section',{class:'access-form',dir:'rtl','aria-label':'حصص الاستخدام'}),summary=h('div',{}),history=h('div',{}),feedback=h('p',{role:'status'}),actions=h('div',{});
  host.append(h('h2',{},'حصص الاستخدام'),summary,feedback,history,actions);
  let loading=false;
  function clearUsage(error){
    summary.replaceChildren();history.replaceChildren();
    feedback.textContent=usageError(error);actions.replaceChildren(button('إعادة تحميل الاستخدام',()=>load()));
  }
  async function load(after=''){
    if(loading)return;loading=true;
    host.setAttribute('aria-busy','true');feedback.textContent='جارٍ تحميل الاستخدام…';actions.replaceChildren();
    try{
      const data=await api('/api/account/tenants/'+encodeURIComponent(tenantId)+'/usage?limit=20&after='+encodeURIComponent(after));
      const inv=inventoryPanel(data);
      summary.replaceChildren(data.period?h('p',{},'الخطة '+data.period.plan_code+' · الإصدار '+data.period.version+' · '+(data.period_source==='effective'?'الفترة النافذة':'فترة سابقة أو غير نافذة')+' من '+new Date(data.period.period_start).toLocaleString('ar')+' إلى '+new Date(data.period.period_end).toLocaleString('ar')):'',
        h('p',{},!data.service_available?'الخدمة غير متاحة حاليًا؛ الأرقام سجل للفترة السابقة وليست استحقاقًا جديدًا.':data.enabled?'الحدود من إصدار العقد النافذ، وتشمل حجوزات التصدير غير المنجزة.':'لا توجد حصص استخدام مفعلة على عقد نافذ.'),
        ...Object.entries(data.metrics).map(([key,value])=>metricLine(data,key,value)),...(inv?[inv]:[]),storageCheck(tenantId,clearUsage),
        ...(data.download_limit?.limit!=null?[h('p',{},'سقف التنزيل اليومي '+data.download_limit.limit+' بايت · المتبقي '+data.download_limit.remaining+' بايت · يُعاد عند منتصف الليل UTC')]:[]),
        ...(data.downloads_today||[]).map(r=>h('p',{},'تنزيلات اليوم بتوقيت UTC · '+(r.source==='chat'?'مرفقات المحادثة':'تصدير التدقيق')+' · '+r.requests+' طلب · '+r.bytes_admitted+' بايت مصرح بها · أرسل الخادم '+(r.sent_bytes??'غير مقاس')+' بايت · مكتملة '+(r.completed??0)+' · منقطعة '+(r.interrupted??0)+' · دون قياس '+(r.requests-(r.completed??0)-(r.interrupted??0))+' · أكد المتصفح '+(r.confirmed??0)+' تنزيلات بإجمالي '+(r.confirmed_bytes??0)+' بايت. لا يثبت ذلك الحفظ على القرص.')),
        h('p',{},'تبدأ العدادات الزمنية عند تفعيل كل مقياس فقط؛ لا تُختلق أرقام قديمة. تُحرر حجوزات المهمة عند الفشل أو الإلغاء أو انتهاء الصلاحية. يبقى حجم التصدير الناجح محسوبًا في فترة إنجازه، بينما تزول سعته المحتفظ بها عند تنظيف الملف. لا رسوم تلقائية من هذا السجل.'));
      if(!after)history.replaceChildren(h('h3',{},'سجل احتساب الاستخدام'));
      for(const row of data.history)history.append(h('details',{class:'card mini'},
        h('summary',{},usageLabels[row.metric]+' · '+amount(row.amount)+' · '+({reserved:'محجوز',consumed:'محتسب',released:'محرر'}[row.state])),
        h('p',{},row.snapshot.plan_code+' · الإصدار '+row.snapshot.plan_version),h('p',{},row.snapshot.period_start+' — '+row.snapshot.period_end),
        ...(row.snapshot.reservation_history||[]).map((item,index)=>h('p',{},'حجز '+(index+1)+': '+item.plan_code+' · الإصدار '+item.plan_version+' · الحد '+(item.limit??'غير محدود')+(item.amount!==undefined?' · الحجم '+amount(item.amount):'')+' · '+new Date(item.at).toLocaleString('ar'))),
        h('p',{},'آخر تحديث: '+new Date(row.updated_at).toLocaleString('ar'))));
      feedback.textContent=data.history.length?'':'لا توجد عمليات محتسبة في هذه الصفحة. المخزون المعروف يظهر أعلاه مستقلًا عن تاريخ تفعيل العدادات.';
      if(data.next_after)actions.append(button('المزيد من الاستخدام',()=>load(data.next_after)));
      actions.append(button('تنزيل تقرير الاستخدام CSV',()=>exportUsageCsv(data),'btn secondary'));
      actions.append(button('تحديث الاستخدام',()=>load()));
    }catch(error){
      // A failed refresh can follow revoked access. Clear the previous account data.
      clearUsage(error);
    }
    finally{loading=false;host.setAttribute('aria-busy','false');}
  }
  load();return host;
}

function storageCheck(tenantId,clearUsage){
  const label='مطابقة الملفات المسجلة';
  const statuses={verified:'تطابق الحجم والبصمة',size_only:'تطابق الحجم فقط، لم تُفحص البصمة',
    size_mismatch:'الحجم مختلف',digest_mismatch:'البصمة مختلفة',missing:'الملف مفقود',
    unavailable:'تعذّر فتح الملف بأمان',invalid_record:'بيانات التسجيل غير صالحة'};
  const category=h('select',{'aria-label':'صنف الملفات'},
    ...['public_media','chat_files','audit_exports'].map(key=>h('option',{value:key},inventoryLabels[key])));
  const limit=h('select',{'aria-label':'عدد الملفات في الدفعة'},...[5,1,10].map(n=>h('option',{value:n},amount(n))));
  const info=h('p',{role:'status'}), rows=h('div',{}), controls=h('div',{});
  const section=h('section',{class:'card mini','aria-label':label},h('h3',{},label),
    h('p',{},'للمالك في المساحة النشطة. يشمل الوسائط المسجلة ومرفقات الرسائل الظاهرة لك وصادراتك المكتملة السارية. لا يحذف الفحص ملفات ولا يغيّر الحصص أو الفواتير.'),
    h('p',{},'للملفات الأكبر من ٤ ميبيبايت يُفحص الحجم فقط. عند اختلاف البيانات أرسل مرجع السجل للدعم.'),
    h('label',{},'صنف الملفات',category),h('label',{},'عدد الملفات في الدفعة',limit),controls,info,rows);
  function reset(){
    info.textContent='';rows.replaceChildren();
    controls.replaceChildren(button('بدء المطابقة',()=>scan('')));
  }
  async function scan(after){
    category.disabled=limit.disabled=true;section.setAttribute('aria-busy','true');
    controls.replaceChildren();rows.replaceChildren();info.textContent='جارٍ مطابقة الملفات…';
    try{
      const query=new URLSearchParams({category:category.value,limit:limit.value,after});
      const data=await api('/api/account/tenants/'+encodeURIComponent(tenantId)+'/usage/reconciliation?'+query);
      const verified=data.items.filter(row=>row.status==='verified').length;
      info.textContent=data.items.length?'تطابق الحجم والبصمة في هذه الدفعة: '+amount(verified)+' من '+amount(data.items.length)+
        ' · '+new Date(data.checked_at).toLocaleString('ar')+(data.next_after?' · توجد دفعة أخرى':' · نهاية النتائج'):'لا توجد ملفات متاحة للفحص في هذه الدفعة.';
      for(const row of data.items)rows.append(h('div',{class:'card mini'},
        h('strong',{},statuses[row.status]),h('p',{},'المسجّل بالبايت: '+(row.registered_bytes==null?'غير معروف':amount(row.registered_bytes))+
          ' · على القرص: '+(row.observed_bytes==null?'غير معروف':amount(row.observed_bytes))),
        h('p',{},'مرجع السجل: ',h('bdi',{dir:'ltr',style:'overflow-wrap:anywhere'},row.reference))));
      if(data.next_after)controls.append(button('فحص الدفعة التالية',()=>scan(data.next_after)));
    }catch(error){
      if(section.isConnected&&[401,403,404].includes(error.status)){clearUsage(error);return;}
      rows.replaceChildren();info.textContent=usageError(error);
      controls.append(button('إعادة فحص الدفعة',()=>scan(after)));
    }finally{
      controls.append(button('بدء المطابقة من جديد',()=>scan('')));
      category.disabled=limit.disabled=false;section.setAttribute('aria-busy','false');
    }
  }
  category.onchange=limit.onchange=reset;reset();return section;
}
