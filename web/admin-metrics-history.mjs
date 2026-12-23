import {api,field,h,msg,selectField} from './ui.mjs';
import {renderMetricsDetails} from './admin-metrics-details.mjs';
import {renderAnalyticsSchedule,renderScheduleMonitor,SCHEDULE_ERRORS} from './admin-metrics-schedule.mjs';

const FILTER_KEYS=['received_from','received_until','kind','source','bucket','comparison','group_by','cohort'];
const KINDS={visit:'زيارات الصفحات',survey:'الاستبيانات',poll:'الأصوات',feedback:'التقييمات',follow:'طلبات المتابعة',profile:'البيانات الاختيارية',ad_view:'الظهور الإعلاني',ad_click:'النقرات الإعلانية'};
const OPERATORS={gt:'أكبر من',gte:'أكبر من أو يساوي',lt:'أقل من',lte:'أقل من أو يساوي'};
const STATES={triggered:'تحقق الحد وسُجل تنبيه محلي',cooldown:'تحقق الحد؛ فترة التهدئة تمنع تنبيهًا جديدًا',clear:'لم يتحقق شرط التنبيه',insufficient_data:'إجابات صالحة أقل من الحد الأدنى',metric_unavailable:'لا توجد قيمة صالحة لهذا المؤشر والنسخة في النافذة',disabled:'القاعدة متوقفة'};
const ERRORS={...SCHEDULE_ERRORS,ANALYTICS_INPUT_INVALID:'راجع حقول اللقطة أو قاعدة التنبيه.',ANALYTICS_LABEL_INVALID:'أدخل اسمًا من 1 إلى 100 حرف.',
  ANALYTICS_REQUEST_KEY_INVALID:'تعذر إنشاء مرجع العملية. أعد فتح التقرير.',ANALYTICS_REQUEST_KEY_REUSED:'مرجع العملية مستخدم بمحتوى مختلف؛ أعد فتح التقرير.',
  ANALYTICS_SNAPSHOT_TOO_LARGE:'حجم اللقطة يتجاوز 512 كيلوبايت. ضيّق الفترة أو نطاق التقرير ثم احفظها.',
  ANALYTICS_SNAPSHOT_EXPIRED:'انتهت صلاحية هذه اللقطة. يمكنك حفظ لقطة جديدة من التقرير الحالي.',
  ANALYTICS_SNAPSHOT_LEGAL_HOLD:'هذه اللقطة محفوظة تحت تحفظ قانوني ولا يمكن حذفها. تواصل مع مالك المساحة لمراجعة التحفظ.',
  ANALYTICS_SNAPSHOT_HOLD_CAPACITY:'بلغت اللقطات المحفوظة حد 20 مع وجود تحفظ قانوني. لا تُحذف اللقطات المحمية لتوفير السعة؛ تواصل مع مالك المساحة لمراجعة التحفظ قبل الحفظ مجددًا.',
  ANALYTICS_DELIVERY_CONSENT_REQUIRED:'تحتاج إحالة مرجع التنبيه إلى موافقة صريحة.',
  ANALYTICS_EVENT_UNAVAILABLE:'لم يعد التنبيه متاحًا. حدّث السجل ثم أعد الاختيار.',
  ANALYTICS_REVIEW_CHANGED:'تغيّرت حالة التنبيه في جلسة أخرى. راجع الحالة الحالية قبل تعديلها.',
  ANALYTICS_REVIEW_EXPIRES:'ينتهي الاحتفاظ بالتنبيه قبل موعد التذكير. اختر مدة أقصر.',
  ANALYTICS_ITEM_NOT_FOUND:'اللقطة أو القاعدة أو التنبيه غير متاحة في نطاق صلاحياتك الحالي.',
  ANALYTICS_SCOPE_CHANGED:'تغير نطاق الصلاحيات أثناء العملية. حدّث التقرير ثم أعد المحاولة.',
  ANALYTICS_RULE_CHANGED:'تغيرت القاعدة بعد عرضها. حُمّلت النسخة الحالية؛ راجعها قبل حفظ تغيير جديد.',
  ANALYTICS_RULE_LIMIT:'وصلت إلى 20 قاعدة في هذه المساحة. احذف قاعدة غير مطلوبة قبل إضافة أخرى.',
  ANALYTICS_THRESHOLD_INVALID:'أدخل حدًا رقميًا صالحًا وطريقة مقارنة متاحة.',
  ANALYTICS_METRIC_INVALID:'اختر مؤشرًا متاحًا في التقرير.',ANALYTICS_METRIC_UNAVAILABLE:'المؤشر أو نسخته غير متاحين في نافذة التنبيه. وسّع عدد الساعات أو اختر مؤشرًا من البيانات الحديثة.',
  UNSUBSCRIBED_GRACE_ENDED:'انتهت مهلة العمليات الجديدة حسب سياسة المساحة. يبقى عرض السجل وإيقاف القواعد أو حذفها وحذف اللقطات غير المشمولة بتحفظ قانوني متاحًا.',
  ANALYTICS_SNAPSHOT_SCHEMA_UNSUPPORTED:'نسخة اللقطة غير مدعومة في هذا الإصدار.',ANALYTICS_SNAPSHOT_INVALID:'تعذر قراءة اللقطة المحفوظة.'};
const show=value=>value===null||value===undefined?'—':String(value);
const when=value=>value?new Date(value).toLocaleString('ar-YE'):'—';
const utc=value=>value?new Date(value).toISOString().replace('T',' ').replace('.000Z',' UTC'):'—';
const errorText=error=>ERRORS[error?.message]||msg(error);
const newUseDenied=error=>['UNSUBSCRIBED_GRACE_ENDED','SUBSCRIPTION_INACTIVE','TENANT_FEATURE_DISABLED','ANALYTICS_SCHEDULE_OWNER_UNAVAILABLE'].includes(error?.message);
function table(headers,rows){return h('div',{class:'table-wrap'},h('table',{},h('thead',{},h('tr',{},headers.map(value=>h('th',{scope:'col'},value)))),h('tbody',{},rows.map(row=>h('tr',{},row.map(value=>h('td',{},value)))))));}
function metricTitle(metric){
  if(metric.section==='counts')return'عدد '+(KINDS[metric.metric]||metric.metric);
  if(metric.section==='overview')return({page_sessions:'جلسات الصفحات',browser_ids_estimate:'معرّفات المتصفح التقريبية',kiosk_sessions:'جلسات الأجهزة المشتركة'})[metric.metric]||metric.metric;
  return[metric.label||({nps:'نقاط NPS',scales:'متوسط المقياس',matrix:'متوسط صف المصفوفة',allocations:'متوسط نقاط التوزيع',rankings:'متوسط المرتبة',ratings:'متوسط التقييم'})[metric.section],metric.question||metric.dimension,metric.metric==='weighted_average'?'موزون':''].filter(Boolean).join(' · ');
}
function requestId(){return globalThis.crypto?.randomUUID?.()||'analytics-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);}

export function renderMetricsHistory({host,site,isActive=()=>true,title=id=>id}){
  let disposed=false,blocked=false,busy=false,sequence=0,lastReport=null,ready=false,previewId=null,holdCapacity=false;
  const base='/api/admin/sites/'+encodeURIComponent(site.id)+'/metrics/history',requests=new Map(),opened=new Set();
  const status=h('p',{class:'notice small',role:'status','aria-live':'polite'},'جارٍ تحميل سجل التقارير والتنبيهات المحلية…');
  const retention=h('p',{class:'notice small'},'صلاحية كل لقطة 30 يومًا، وتُحتفظ أحدث 20 لقطة لحسابك في هذه المساحة. حفظ لقطة إضافية يحذف الأقدم، واللقطات المنتهية تُنظف عند استخدام السجل، ما لم يوجد تحفظ قانوني. اللقطات المشمولة بالتحفظ تبقى مخزنة وتحتسب ضمن السعة بعد انتهاء صلاحية عرضها؛ يتوقف الحفظ عند بلوغ الحد حتى زوال التحفظ أو توفر سعة من اللقطات غير المحمية. تنظيف نسخ التقارير لا يغيّر الإرسالات الأصلية أو السجلات المالية وسجلات الإثبات. الحد الأقصى للّقطة 512 كيلوبايت.');
  const holdNotice=h('p',{class:'notice small',hidden:true});
  const snapshotName=field('اسم اللقطة','text','',{maxlength:100,required:true});
  const saveSnapshot=h('button',{type:'submit',class:'btn'},'حفظ لقطة جديدة للفلاتر المطبقة');
  const snapshotForm=h('form',{class:'card form-card'},h('h3',{},'حفظ تقرير مجمّع'),retention,holdNotice,snapshotName.node,h('p',{class:'muted small'},'تُحفظ المجاميع ونسخ الأسئلة والفترة المطبقة. بيانات الاتصال والملاحظات المكتوبة لا تدخل اللقطة. عند تغير الصلاحيات قد تصبح اللقطات السابقة غير متاحة.'),saveSnapshot);
  const ruleName=field('اسم قاعدة التنبيه','text','',{maxlength:100,required:true});
  const metric=selectField('المؤشر المحفوظ',[['','اختر مؤشرًا من التقرير']]);metric.input.required=true;
  const operator=selectField('شرط المقارنة',Object.entries(OPERATORS),'gte');
  const threshold=field('قيمة الحد','number','',{required:true,step:'any'});
  const hours=field('نافذة الاستلام — آخر عدد من الساعات','number','24',{min:1,max:720,step:1,required:true});
  const cooldown=field('فترة التهدئة بين تنبيهين — دقائق','number','60',{min:1,max:10080,step:1,required:true});
  const minimum=field('أقل إجابات صالحة لمؤشر درجات','number','5',{min:5,max:1000000,step:1,required:true});
  const ruleScope=h('p',{class:'muted small'}),saveRule=h('button',{type:'submit',class:'btn'},'إضافة قاعدة محلية');
  const ruleForm=h('form',{class:'card form-card'},h('h3',{},'تنبيه محلي عند حد رقمي'),h('p',{class:'notice small'},'تبدأ القاعدة يدويًا عند الضغط على «تقييم الآن»، وتظهر النتيجة في هذا السجل. يمكنك اختيار جدولة محلية بموافقة مستقلة داخل القاعدة؛ حفظها لا يبدأ مشغّلًا أو جدولًا على الخادم. النافذة هي آخر عدد الساعات المحدد بتوقيت UTC، مستقلة عن بداية ونهاية التقرير. فترة التهدئة محفوظة على الخادم. لا تُرسل رسائل تلقائيًا. تتطلب إحالة مرجع تنبيه واحد موافقة منفصلة وموصلًا مهيّأً.'),h('div',{class:'grid'},ruleName.node,metric.node,operator.node,threshold.node,hours.node,cooldown.node,minimum.node),ruleScope,h('p',{class:'muted small'},'حد الإجابات الصالحة يخص متوسطات الدرجات وNPS؛ عدادات السجلات يمكن أن تطلق تنبيهًا عند الصفر. النسخ المختلفة لا تُجمع في مؤشر درجات واحد.'),saveRule);
  const saved=h('div'),ruleList=h('div'),events=h('div'),preview=h('div');
  const refresh=h('button',{type:'button',class:'btn secondary',onclick:()=>void load()},'تحديث سجل التقارير والتنبيهات');
  const panel=h('section',{class:'metrics-history'},h('h2',{},'لقطات التقارير والتنبيهات المحلية'),status,refresh,snapshotForm,saved,ruleForm,ruleList,events,preview);
  host.append(panel);
  const active=()=>!disposed&&!blocked&&panel.isConnected&&isActive();
  function buttons(){for(const button of panel.querySelectorAll('button'))button.disabled=busy||blocked;saveSnapshot.disabled=busy||blocked||!ready||holdCapacity;saveRule.disabled=busy||blocked||!ready;}
  function keyFor(kind,body){const key=kind+JSON.stringify(body);if(!requests.has(key))requests.set(key,requestId());return{key,id:requests.get(key)};}
  function action(label,task){return h('button',{type:'button',class:'btn secondary',onclick:()=>void task()},label);}
  function block(){blocked=true;sequence++;lastReport=null;ready=false;previewId=null;requests.clear();panel.replaceChildren(h('p',{class:'notice'},'توقف سجل التقارير لأن الدخول أو صلاحية هذا النطاق لم يعودا متاحين.'));}
  async function perform(task,success='تم تحديث السجل.'){
    if(!active()||busy)return;
    const generation=++sequence;busy=true;buttons();status.textContent='جارٍ تنفيذ العملية…';
    try{
      const result=await task();
      if(!active()||generation!==sequence)return;
      if(result.history)renderHistory(result.history);
      if(result.saved)renderSnapshot(result.saved);
      if(result.deletedPreview){preview.replaceChildren();previewId=null;}
      status.textContent=result.message||success;
    }catch(error){
      if(!active()||generation!==sequence)return;
      if(!newUseDenied(error)){preview.replaceChildren();previewId=null;}
      if(error.status===401||(error.status===403&&!newUseDenied(error))){block();return;}
      status.textContent=errorText(error);
      if(error.status===409){try{const value=await api(base);if(active()&&generation===sequence)renderHistory(value);}catch(refreshError){if(active()&&generation===sequence){
        if(refreshError.status===401||refreshError.status===403){block();return;}
        status.textContent+=' '+errorText(refreshError);
      }}}
    }finally{if(generation===sequence){busy=false;if(active())buttons();}}
  }
  function load(){return perform(async()=>({history:await api(base)}));}
  function mutation(path,body,method='POST',message,resultHook,errorHook){
    return perform(async()=>{
      const result=await api(base+path,body,method).catch(error=>{if(errorHook)errorHook(error);throw error;});
      if(!active())return{};
      if(resultHook)resultHook(result);
      const messageText=typeof message==='function'?message(result):message;
      try{return{history:await api(base),message:messageText,deletedPreview:method==='DELETE'&&path==='/snapshots/'+previewId};}
      catch(error){if(error.status===401||error.status===403)throw error;return{message:(messageText||'اكتملت العملية.')+' تعذر تحديث السجل بعدها: '+errorText(error)};}
    });
  }
  snapshotForm.addEventListener('submit',event=>{
    event.preventDefault();if(!active()||!ready||!lastReport||holdCapacity)return;
    const filters=Object.fromEntries(FILTER_KEYS.map(key=>[key,lastReport.filters?.[key]??null]));
    if(!filters.received_until)filters.received_until=lastReport.generated_at;
    const body={title:snapshotName.input.value.trim(),filters},request=keyFor('snapshot',body);
    void mutation('/snapshots',{...body,request_key:request.id},'POST',result=>'حُفظت اللقطة. تنتهي صلاحية عرضها '+when(result.snapshot.expires_at)+(result.snapshot.legal_hold?'، وتبقى مخزنة تحت التحفظ القانوني.':'. تُحذف الأقدم عند تجاوز 20 لقطة ما لم يوجد تحفظ قانوني.'),()=>requests.delete(request.key));
  });
  ruleForm.addEventListener('submit',event=>{
    event.preventDefault();if(!active()||!ready||!lastReport)return;
    const body={title:ruleName.input.value.trim(),metric_id:metric.input.value,operator:operator.input.value,threshold:Number(threshold.input.value),window_hours:Number(hours.input.value),cooldown_minutes:Number(cooldown.input.value),minimum_count:Number(minimum.input.value),filters:{kind:lastReport.filters?.kind||null,source:lastReport.filters?.source||null}};
    const request=keyFor('rule',body);
    void mutation('/rules',{...body,request_key:request.id},'POST','أُضيفت القاعدة. اضغط «تقييم الآن» لحساب نتيجتها الحالية.',()=>requests.delete(request.key));
  });
  function changeSchedule(ruleId,body){
    const request=keyFor('schedule:'+ruleId,body);
    const message=result=>body.mode==='enable'?(result.schedule.state==='active'?'حُفظت موافقتك وموعد الأهلية التالي. التنفيذ يحتاج دفعة محلية صريحة من المشغّل.':'استُعيد إيصال العملية السابقة، وحالة الجدولة الحالية غير نشطة. راجع إعداداتها وأكّد اختيارًا جديدًا إذا أردت تفعيلها.'):body.mode==='pause'?'أُوقفت الجدولة؛ بقيت القاعدة متاحة للتقييم اليدوي.':'أُلغيت الجدولة؛ لم تُحذف القاعدة أو سجل نتائجها.';
    return mutation('/rules/'+ruleId+'/schedule',{...body,request_key:request.id},'PUT',message,()=>requests.delete(request.key),error=>{if(error.status>=400&&error.status<500)requests.delete(request.key);});
  }
  function ruleCard(rule){
    const item=h('section',{class:'card mini'},h('h4',{},rule.title),h('p',{},metricTitle(rule.definition)+' · '+OPERATORS[rule.operator]+' '+show(rule.threshold)),h('p',{class:'muted small'},'آخر '+rule.window_hours+' ساعة UTC · تهدئة '+rule.cooldown_minutes+' دقيقة · '+(rule.enabled?'القاعدة مفعّلة':'متوقفة')+' · آخر تنبيه '+when(rule.last_triggered_at)));
    if(rule.last_evaluation)item.append(h('p',{class:'notice small'},(STATES[rule.last_evaluation.status]||rule.last_evaluation.status)+' · القيمة '+show(rule.last_evaluation.value)+' · مقام '+show(rule.last_evaluation.denominator)+' · '+when(rule.last_evaluation.at)+(rule.last_evaluation.next_eligible_at?' · نهاية التهدئة '+when(rule.last_evaluation.next_eligible_at):'')));
    item.append(h('div',{class:'actions'},action('تقييم الآن',()=>mutation('/rules/'+rule.id+'/evaluate',{},'POST',result=>STATES[result.evaluation.status]||'تم تقييم القاعدة.')),action(rule.enabled?'إيقاف القاعدة':'تفعيل القاعدة',()=>mutation('/rules/'+rule.id,{revision:rule.revision,enabled:!rule.enabled},'PATCH','حُدثت حالة القاعدة مع الحفاظ على فترة التهدئة.')),action('حذف القاعدة',()=>{if(window.confirm('حذف قاعدة التنبيه هذه؟ يبقى سجل التنبيهات السابقة حتى انتهاء مدة الاحتفاظ.'))return mutation('/rules/'+rule.id,{revision:rule.revision},'DELETE','حُذفت القاعدة.');})));
    const name=field('اسم القاعدة','text',rule.title,{required:true,maxlength:100}),op=selectField('الشرط',Object.entries(OPERATORS),rule.operator),value=field('الحد','number',rule.threshold,{required:true,step:'any'}),windowHours=field('عدد الساعات','number',rule.window_hours,{required:true,min:1,max:720,step:1}),quiet=field('التهدئة بالدقائق','number',rule.cooldown_minutes,{required:true,min:1,max:10080,step:1}),min=field('الحد الأدنى لعدد الدرجات','number',rule.minimum_count,{required:true,min:5,max:1000000,step:1});
    const form=h('form',{},h('div',{class:'grid'},name.node,op.node,value.node,windowHours.node,quiet.node,min.node),h('p',{class:'muted small'},'حفظ التعديل لا يصفر وقت آخر تنبيه. المؤشر ونسخته وفلاتر النوع والمصدر ثابتة لهذه القاعدة.'),h('button',{type:'submit',class:'btn secondary'},'حفظ إعدادات القاعدة'));
    form.addEventListener('submit',event=>{event.preventDefault();void mutation('/rules/'+rule.id,{revision:rule.revision,title:name.input.value.trim(),operator:op.input.value,threshold:Number(value.input.value),window_hours:Number(windowHours.input.value),cooldown_minutes:Number(quiet.input.value),minimum_count:Number(min.input.value)},'PATCH','حُفظت إعدادات القاعدة.');});
    item.append(h('details',{},h('summary',{},'تعديل إعدادات القاعدة'),form),renderAnalyticsSchedule({rule,onChange:body=>changeSchedule(rule.id,body)}));return item;
  }
  function renderHistory(value){
    holdCapacity=Boolean(value.snapshot_retention?.creation_blocked);
    holdNotice.hidden=!value.snapshot_retention?.legal_hold;
    holdNotice.textContent=holdNotice.hidden?'':'يوجد تحفظ قانوني: '+show(value.snapshot_retention.held_count)+' لقطة محمية من الحذف، من '+show(value.snapshot_retention.retained_count)+' لقطة مخزنة لحسابك في هذه المساحة. قد لا تظهر اللقطات المنتهية أو القديمة خارج الصلاحيات في القائمة.'+(holdCapacity?' بلغ حد الحفظ 20؛ راجع مالك المساحة بشأن التحفظ.':'');
    saved.replaceChildren(h('h3',{},'اللقطات المتاحة لحسابك'));
    const storage=value.visible_storage;
    if(storage&&value.snapshots.length)saved.append(h('p',{class:'muted small'},
      'حجم اللقطات المعروضة فقط '+show(storage.bytes)+' بايت. منها '+show(storage.unmapped_count)+
      ' لقطة غير مسندة إلى مستأجر بحجم '+show(storage.unmapped_bytes)+' بايت خارج الحصص.'));
    if(!value.snapshots.length)saved.append(h('p',{class:'muted'},'لا توجد لقطات متاحة ضمن صلاحياتك الحالية.'));
    for(const row of value.snapshots)saved.append(h('section',{class:'card mini'},h('strong',{},row.title),h('p',{class:'muted small'},'حُفظت '+when(row.created_at)+' · تنتهي صلاحية العرض '+when(row.expires_at)+' · '+Math.ceil(row.size_bytes/1024)+' كيلوبايت'),h('div',{class:'actions'},action('عرض اللقطة',()=>perform(async()=>({saved:await api(base+'/snapshots/'+row.id)}),'تُعرض لقطة محفوظة بتاريخها، ولا تتغير مع التحديث الدوري.')),h('a',{class:'btn secondary',href:base+'/snapshots/'+encodeURIComponent(row.id)+'.csv'},'تنزيل CSV للّقطة'),row.legal_hold?h('span',{class:'notice small'},'محفوظة تحت تحفظ قانوني — الحذف غير متاح'):action('حذف اللقطة',()=>{if(window.confirm('حذف نسخة التقرير المحفوظة هذه؟ تبقى الإرسالات الأصلية كما هي.'))return mutation('/snapshots/'+row.id,undefined,'DELETE','حُذفت نسخة التقرير.');}))));
    if(previewId&&!value.snapshots.some(row=>row.id===previewId)){preview.replaceChildren();previewId=null;}
    ruleList.replaceChildren(h('h3',{},'قواعد التنبيه المحلية'),...(value.schedule_monitor&&value.rules.length?renderScheduleMonitor(value.schedule_monitor,value.rules,ruleCard):value.rules.map(ruleCard)));
    if(!value.rules.length)ruleList.append(h('p',{class:'muted'},'لا توجد قواعد محلية متاحة.'));
    for(const row of value.unavailable_rules||[])ruleList.append(h('div',{class:'notice small'},'قاعدة قديمة غير متاحة بسبب تغير نطاق الصلاحيات. يمكنك إلغاء جدولتها أو حذفها دون عرض تعريفها السابق.',row.schedule_revision?action('إلغاء جدولة القاعدة غير المتاحة',()=>changeSchedule(row.id,{mode:'cancel',revision:row.schedule_revision})):null,action('حذف القاعدة غير المتاحة',()=>mutation('/rules/'+row.id,{revision:row.revision},'DELETE','حُذفت القاعدة القديمة.'))));
    renderEvents(value);
  }
  let eventFilter='all',deliveryFilter='all',attemptFilter='all',targetText='',percentText='',timingFilter='all';
  function renderEvents({events:rows,limits,generated_at,handoff_configured,receipt_sync}){
    const states={none:'دون طلب',accepted:'قبله الموصل',sending:'بانتظار تأكيد الموصل',retry_required:'يحتاج إعادة محاولة'};
    const delivery=selectField('حالة إحالة التنبيه',[['all','كل حالات الإحالة'],...Object.entries(states),['due','حان موعد إعادة المحاولة']],deliveryFilter);
    const attempts=selectField('عدد محاولات الإحالة',[['all','جميع المحاولات'],['first','محاولة واحدة'],['repeated','محاولتان أو أكثر']],attemptFilter);
    const target=field('حد قبول الموصل بالثواني','text',targetText,{inputmode:'numeric',maxlength:7,dir:'ltr'});
    const bands={all:'كل الأزمنة',within:'قُبل ضمن الحد',late:'قُبل بعد الحد',waiting:'ينتظر ضمن الحد',overdue:'انتظار تجاوز الحد',none:'دون طلب إحالة',inconsistent:'توقيت غير متسق'};
    const timing=selectField('زمن قبول الموصل',Object.entries(bands),timingFilter);
    const percent=field('نسبة القبول المطلوبة ضمن الحد (%)','text',percentText,{inputmode:'decimal',dir:'ltr'});
    const objective=h('div',{'aria-live':'polite'});
    const analysis=h('div',{'aria-live':'polite'});
    const timingPanel=h('details',{class:'card mini'},h('summary',{},'قياس زمن قبول الموصل'),
      h('p',{},'يبدأ القياس من إنشاء التنبيه ويشمل انتظار الموافقة والمحاولات. ينتهي عند تسجيل قبول الموصل أو آخر تحديث للعرض إذا بقي الطلب معلقًا. لا يقيس وصول الرسالة للمستلم.'),
      h('p',{},'أدخل حدًا للمقارنة من 1 إلى '+limits.event_days*86400+' ثانية. لا يغير الحد مواعيد الإرسال أو السياسة. إفراغ الحقل يلغي المقارنة.'),
      target.node,percent.node,objective,
      h('p',{class:'muted small'},'يُحسب الهدف على كامل نافذة التنبيهات الخاصة قبل الترشيح. يُحتسب القبول المتأخر والانتظار المتجاوز ضمن الإخفاقات. المقارنة مؤقتة وتُعاد عند التنزيل.'),
      timing.node,analysis);
    function band(row,seconds){
      if(!row.handoff)return 'none';
      if(!Number.isSafeInteger(row.event_to_connector_ms))return 'inconsistent';
      const late=row.event_to_connector_ms>seconds*1000;
      return row.handoff.status==='accepted'?(late?'late':'within'):(late?'overdue':'waiting');
    }
    function assess(seconds){
      objective.replaceChildren();
      percent.input.removeAttribute('aria-invalid');
      const raw=percentText.trim().replace(/[٠-٩۰-۹]/g,c=>String(c.charCodeAt(0)%16)).replace('٫','.');
      if(!raw)return;
      const parts=/^([0-9]{1,3})(?:[.]([0-9]{1,2}))?$/.exec(raw);
      const minimum=parts?Number(parts[1])*100+Number((parts[2]||'').padEnd(2,'0')):0;
      if(!minimum||minimum>10000){
        percent.input.setAttribute('aria-invalid','true');
        objective.append(h('p',{role:'alert'},'أدخل نسبة من 0.01 إلى 100 بمنزلتين عشريتين كحد أقصى.'));
        return;
      }
      if(!seconds){
        objective.append(h('p',{},'أدخل حدًا زمنيًا صالحًا لحساب النسبة.'));
        return;
      }
      const totals={within:0,late:0,waiting:0,overdue:0,none:0,inconsistent:0};
      for(const row of rows)totals[band(row,seconds)]++;
      const decided=totals.within+totals.late+totals.overdue;
      const scaled=totals.within*10000;
      const verdict=totals.inconsistent?'يتعذر الحكم لوجود توقيت غير متسق':
        !decided?'لا توجد حالات محسومة':scaled>=decided*minimum?'تحقق الهدف':'لم يتحقق الهدف';
      const label=decided?' · '+(Math.floor(scaled/decided)/100).toFixed(2)+'%':'';
      const params=new URLSearchParams({target_seconds:String(seconds),minimum_bps:String(minimum)});
      objective.append(h('strong',{},verdict+label),
        h('p',{},'ضمن الحد '+totals.within+' من '+decided+' حالة محسومة · قبول متأخر '+totals.late+' · انتظار متجاوز '+totals.overdue),
        h('p',{},'خارج الحساب · انتظار ضمن الحد '+totals.waiting+' · دون إحالة '+totals.none+' · توقيت غير متسق '+totals.inconsistent),
        h('a',{class:'btn secondary',href:base+'/events.csv?'+params},'تنزيل ملخص الهدف CSV'));
    }
    function measure(visible,query){
      analysis.replaceChildren();
      const raw=targetText.trim().replace(/[٠-٩۰-۹]/g,c=>String(c.charCodeAt(0)%16));
      const seconds=Number(raw);
      const valid=/^[1-9][0-9]{0,6}$/.test(raw)&&seconds<=limits.event_days*86400;
      assess(valid?seconds:null);
      timing.input.disabled=!valid;
      target.input.setAttribute('aria-invalid',String(!!raw&&!valid));
      if(!valid){
        timingFilter=timing.input.value='all';
        if(raw)analysis.append(h('p',{role:'alert'},'حد غير صالح. يعرض السجل جميع الأزمنة دون مقارنة.'));
        return visible;
      }
      query.set('target_seconds',String(seconds));query.set('timing',timingFilter);
      const filtered=visible.filter(r=>timingFilter==='all'||band(r,seconds)===timingFilter);
      const count=key=>filtered.filter(r=>band(r,seconds)===key).length;
      const times=filtered.filter(r=>r.handoff?.status==='accepted'&&Number.isSafeInteger(r.event_to_connector_ms))
        .map(r=>r.event_to_connector_ms).sort((a,b)=>a-b);
      const rank=p=>times[Math.ceil(p*times.length/100)-1];
      analysis.append(h('p',{},'ضمن الحد '+count('within')+' · قبول متأخر '+count('late')+' · انتظار متجاوز '+count('overdue')+' · توقيت غير متسق '+count('inconsistent')),
        h('p',{},times.length?'القبول المؤكد في النتائج '+times.length+' · المئين 50 بالمللي ثانية '+rank(50)+' · المئين 95 '+rank(95):'لا توجد أزمنة قبول مؤكدة في النتائج.'));
      if(filtered.length)analysis.append(h('a',{class:'btn secondary',href:base+'/events.csv?'+query},'تنزيل قياس زمن القبول CSV'));
      return filtered;
    }
    const summary=h('div',{'aria-live':'polite'});
    const due=rows.filter(row=>row.handoff?.retry_due).length;
    const labels={open:'بانتظار المراجعة',snoozed:'مؤجل',acknowledged:'تمت المراجعة'};
    const filter=selectField('حالة مراجعة التنبيهات',[['all','الكل'],...Object.entries(labels)],eventFilter);
    const results=h('div'),pending=rows.filter(row=>row.review?.state==='open').length;
    events.replaceChildren(h('h3',{},'أحدث التنبيهات المحلية'),
      h('p',{class:'muted small'},'تُعرض أحدث '+limits.event_count+' نتيجة حققت الحد خلال '+limits.event_days+' يومًا. التقييمات الأخرى تظهر في حالة القاعدة.'),
      h('p',{},'بانتظار المراجعة عند آخر تحديث ('+when(generated_at)+'): '+pending),
      h('p',{class:'muted small'},'المراجعة خاصة بك. يظهر المؤجل ضمن المنتظر عند تحديث السجل بعد موعده ما دام التنبيه محفوظًا. لا يُرسل تذكير خارجي ولا تتغير فترة التهدئة.'),
      h('p',{class:'muted small'},handoff_configured?
        'مسار الإحالة مهيأ لحسابك في هذا الموقع. يلزم تأكيدك لكل محاولة. قبول الموصل لا يثبت وصول التنبيه للمستلم.':
        'لا يوجد مسار إحالة مهيأ لحسابك في هذا الموقع. يمكنك مراجعة التنبيهات محليًا.'),
      h('p',{},'حان موعد إعادة المحاولة عند آخر تحديث · '+due+' من '+rows.length),
      ...(receipt_sync&&due?[action('مطابقة إيصالات الإحالة المحلية',()=>perform(async()=>{
        const r=await api(base+'/receipts/reconcile',{});
        return {history:await api(base),message:'فُحص '+r.eligible+' · تأكد قبول '+r.accepted+' · تعذّر فحص '+r.failed+
          ' · تغيّرت الحالة '+r.superseded+' · لم تُرسَل إحالات جديدة.'};
      }))]:[]),
      filter.node,delivery.node,attempts.node,timingPanel,
      h('p',{class:'muted small'},'يُعاد تطبيق المرشحات عند التنزيل. يعرض الملف آخر حالة لكل تنبيه دون قيم التقرير. البصمة المتوقعة لطلب الصندوق المحلي تساعد على المطابقة ولا تثبت الاستلام.'),
      summary,results);
    function card(row){
      const review=row.review, path='/events/'+encodeURIComponent(row.id)+'/review';
      const change=(state,extra={})=>mutation(path,{state,revision:review.revision,...extra},'PUT','حُفظت حالة التنبيه.');
      const controls=h('div',{class:'actions'});
      if(row.handoff){
        controls.append(h('p',{},states[row.handoff.status]+' · المحاولة '+row.handoff.attempt+' · '+when(row.handoff.updated_at)));
        const elapsed=row.event_to_connector_ms;
        controls.append(h('p',{},Number.isSafeInteger(elapsed)?
          (row.handoff.status==='accepted'?'من الإنشاء حتى قبول الموصل ':'مدة الانتظار من الإنشاء ')+elapsed+' مللي ثانية':'تعذر القياس لاختلاف التوقيت.'));
        if(row.local_request_sha256)controls.append(h('details',{},
          h('summary',{},'بصمة الطلب المحلي المتوقعة'),
          h('code',{dir:'ltr',style:'overflow-wrap:anywhere'},row.local_request_sha256)));
        if(row.handoff.status!=='accepted'){
          const receipt=row.handoff;
          controls.append(h('p',{class:'muted small'},receipt.retry_due?'حان موعد إعادة المحاولة. يتطلب الطلب موافقة جديدة.':
            receipt.retry_at?'أقرب موعد لإعادة المحاولة '+when(receipt.retry_at)+'، حدّث السجل عند الموعد.':
            'تنتهي صلاحية التنبيه قبل توفر محاولة أخرى.'));
        }
      }else controls.append(h('p',{},'دون طلب إحالة'));
      if(handoff_configured&&(!row.handoff||row.handoff.retry_due))controls.append(action(row.handoff?'إعادة طلب تسليم المرجع':'طلب تسليم مرجع التنبيه',()=>{
        if(!confirm('هل توافق على إحالة مرجع التنبيه المحدد وحده إلى الموصل المعتمد؟ لا تُرسل قيم التقرير أو نصه.'))return;
        perform(async()=>{
          const answer=await api(base+'/events/'+encodeURIComponent(row.id)+'/handoff',{consent:true,purpose:'rule_trigger_v1'});
          return {history:await api(base),message:({sending:'طلب التسليم قيد المعالجة.',superseded:'انتهت مهلة المحاولة. راجع النتيجة الحالية.',accepted:'قبل الموصل الطلب. تحقق من إيصال المستلم.',unconfigured:'لم يهيّأ موصل تسليم. بقي التنبيه محليًا.'})[answer.status]||'تعذر تأكيد الاستلام. يمكنك إعادة الطلب بالمرجع نفسه.'};
        });
      }));
      if(review.state!=='open')controls.append(action('إعادة فتح التنبيه',()=>change('open')));
      if(review.state!=='acknowledged'){
        const minutes=field('مدة التأجيل بالدقائق','number','60',{required:true,min:limits.snooze_min,max:limits.snooze_max,step:1});
        const form=h('form',{class:'actions'},minutes.node,h('button',{type:'submit',class:'btn secondary'},'تأجيل التنبيه'));
        form.addEventListener('submit',event=>{event.preventDefault();void change('snoozed',{minutes:Number(minutes.input.value)});});
        controls.append(action('تأكيد مراجعة التنبيه',()=>change('acknowledged')),form);
      }
      return h('section',{class:'card mini'},h('strong',{},row.title+' · '+when(row.created_at)),
        h('p',{class:'muted small',style:'overflow-wrap:anywhere'},'مرجع التنبيه ',h('bdi',{dir:'ltr'},row.id),' · حد الاحتفاظ الزمني '+when(row.retention_until)),
        h('p',{},labels[review.state]+(review.remind_at?' حتى '+when(review.remind_at):review.updated_at?' · آخر تعديل '+when(review.updated_at):'')),
        h('p',{class:'muted small'},'القيمة / المقام: '+show(row.evaluation.value)+' / '+show(row.evaluation.denominator)),
        h('p',{class:'muted small'},'نافذة الاستلام UTC: '+utc(row.evaluation.received_from)+' → '+utc(row.evaluation.received_until)),controls);
    }
    function draw(){
      const matching=rows.filter(row=>(eventFilter==='all'||row.review.state===eventFilter)&&
        (attemptFilter==='all'||(attemptFilter==='first'?row.handoff?.attempt===1:row.handoff?.attempt>=2))&&
        (deliveryFilter==='all'||(deliveryFilter==='due'?row.handoff?.retry_due:(row.handoff?.status||'none')===deliveryFilter)));
      const query=new URLSearchParams({review:eventFilter,delivery:deliveryFilter,attempts:attemptFilter});
      const visible=measure(matching,query);
      const accepted=visible.filter(row=>row.handoff?.status==='accepted').length;
      summary.replaceChildren(h('p',{},'المعروض '+visible.length+' من '+rows.length+' · قبول الموصل '+accepted));
      if(visible.length&&!query.has("target_seconds"))summary.append(h('a',{class:'btn secondary',href:base+'/events.csv?'+query},'تنزيل حالات التنبيهات المصفاة CSV'));
      results.replaceChildren(...visible.map(card));
      if(!visible.length)results.append(h('p',{class:'muted'},rows.length?'لا توجد تنبيهات بهذه الحالة.':'لا توجد تنبيهات مسجلة.'));
    }
    percent.input.addEventListener('input',()=>{percentText=percent.input.value;draw();});
    target.input.addEventListener('input',()=>{targetText=target.input.value;draw();buttons();});
    timing.input.addEventListener('change',()=>{timingFilter=timing.input.value;draw();buttons();});
    attempts.input.addEventListener('change',()=>{attemptFilter=attempts.input.value;draw();buttons();});
    delivery.input.addEventListener('change',()=>{deliveryFilter=delivery.input.value;draw();buttons();});
    filter.input.addEventListener('change',()=>{eventFilter=filter.input.value;draw();buttons();});
    draw();
  }
  function renderSnapshot(savedReport){
    const report=savedReport.report;previewId=savedReport.snapshot.id;
    preview.replaceChildren(h('h3',{},'لقطة محفوظة · '+savedReport.snapshot.title),h('p',{class:'notice'},'تاريخ التقرير '+when(report.generated_at)+' · تنتهي اللقطة '+when(savedReport.snapshot.expires_at)),table(['نوع السجل','العدد'],Object.entries(report.counts||{}).map(([key,count])=>[KINDS[key]||key,count])),h('p',{class:'muted small'},'جلسات الصفحات '+show(report.page_sessions)+' · معرّفات متصفح تقريبية '+show(report.browser_ids_estimate)+' · جلسات أجهزة مشتركة '+show(report.kiosk_sessions)+' · الأشخاص الفريدون الموثقون غير متاحين.'));
    preview.prepend(h('p',{class:'muted'},'النطاق: '+title(report.scope?.site_id||site.id)+' · من '+(report.filters?.received_from?utc(report.filters.received_from):'بداية السجل')+' إلى ما قبل '+utc(report.filters?.received_until)+' · '+(KINDS[report.filters?.kind]||'كل الأنواع')+' · '+(report.filters?.source||'كل المصادر')));
    preview.append(h('div',{class:'notice small'},(report.notes||[]).map(note=>h('p',{},note))));
    if(Object.keys(report.source_counts||{}).length)preview.append(h('section',{class:'card mini'},h('h4',{},'مصادر السجلات'),table(['المصدر المعلن من العميل','عدد السجلات'],Object.entries(report.source_counts))));
    if(report.site_visit_breakdown?.length)preview.append(h('section',{class:'card mini'},h('h4',{},'الزيارات حسب الصفحة'),table(['الصفحة','جلسات الصفحات','معرّفات المتصفح التقريبية','جلسات الأجهزة المشتركة'],report.site_visit_breakdown.map(row=>[title(row.site_id),row.page_sessions,row.browser_ids_estimate,row.kiosk_sessions]))));
    for(const [key,result]of Object.entries(report.nps||{}))preview.append(h('p',{},(report.question_labels?.[key]?.title||key)+' · NPS '+show(result.score)+' · إجابات صالحة '+result.count+' · غير مجاب '+result.missing_count+' · غير صالح '+result.invalid_count));
    for(const [key,result]of Object.entries(report.rating_versions||{}))preview.append(h('section',{class:'card mini'},h('h4',{},'التقييم · '+key),h('p',{},'المتوسط '+show(result.rating?.average)+' / 5 · العدد '+show(result.rating?.count)),h('p',{},'المتوسط الموزون '+show(result.weighted_average)+' / 5 · العدد '+show(result.weighted_count)),table(['المعيار المحفوظ','المتوسط','العدد'],Object.entries(result.criteria||{}).map(([code,score])=>[result.criteria_labels?.[code]||code,show(score.average),score.count]))));
    for(const [key,counts]of Object.entries(report.questions||{})){
      const label=report.question_labels?.[key]||{};if(['ranking','rating','emoji','slider'].includes(label.type))continue;
      const statistics=report.question_statistics?.[key]||{};
      preview.append(h('section',{class:'card mini'},h('h4',{},label.title||key),h('p',{class:'muted small'},key+' · إجابات مستلمة '+show(statistics.response_count)+' · مجموع العناصر المعروضة '+show(statistics.counted_item_count)+'. قد تتضمن الإجابة أكثر من خيار.'),table(['الخيار','عدد العناصر المختارة'],Object.entries(counts).map(([option,count])=>[label.options?.[option]||option,count]))));
    }
    for(const [key,count]of Object.entries(report.text_answer_counts||{}))preview.append(h('p',{class:'notice small'},(report.question_labels?.[key]?.title||key)+' · '+count+' إجابات محفوظة دون قيمها النصية أو غير الصالحة.'));
    preview.append(renderMetricsDetails(report,title,opened),h('a',{class:'btn secondary',href:base+'/snapshots/'+encodeURIComponent(previewId)+'.csv'},'تنزيل كامل مجاميع اللقطة CSV'));
  }
  function updateReport(report){
    if(disposed||!panel.isConnected||!isActive())return;
    if(blocked){blocked=false;busy=false;sequence++;saved.replaceChildren();ruleList.replaceChildren();events.replaceChildren();preview.replaceChildren();panel.replaceChildren(h('h2',{},'لقطات التقارير والتنبيهات المحلية'),status,refresh,snapshotForm,saved,ruleForm,ruleList,events,preview);void load();}
    lastReport=report;ready=true;
    const selected=metric.input.value,items=report.local_alert_options||[];
    metric.input.replaceChildren(h('option',{value:''},'اختر مؤشرًا من التقرير'),...items.map(item=>h('option',{value:item.id},metricTitle(item))));
    if(items.some(item=>item.id===selected))metric.input.value=selected;
    ruleScope.textContent='تستخدم القاعدة فلاتر النوع والمصدر المطبقة: '+(KINDS[report.filters?.kind]||'كل الأنواع')+' · '+(report.filters?.source||'كل المصادر')+'.'+(report.local_alert_options_omitted_count?' تعرض القائمة أول 300 مؤشر؛ ضيّق الفترة أو الصفحة للخيارات الأخرى.':'');
    buttons();
  }
  buttons();void load();
  return{updateReport,invalidate(){ready=false;if(active())buttons();},block,
    dispose(){disposed=true;sequence++;lastReport=null;requests.clear();opened.clear();panel.replaceChildren();}};
}
