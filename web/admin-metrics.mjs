import {api,button,field,h,isoToLocalInput,localInputToISO,msg,selectField} from './ui.mjs';
import {BUCKET_LABELS,GROUP_LABELS,METRICS_MESSAGES,renderMetricsDetails} from './admin-metrics-details.mjs';
import {renderMetricsHistory} from './admin-metrics-history.mjs';

const KIND_LABELS={visit:'زيارات الصفحات',survey:'استبيانات مستلمة',poll:'أصوات مستلمة',feedback:'تقييمات مستلمة',follow:'طلبات متابعة',profile:'بيانات اختيارية',ad_view:'ظهور إعلاني معلن من العميل',ad_click:'نقرات إعلانية'};
const SOURCE_LABELS={web:'الموقع',qr:'رمز QR',kiosk:'جهاز مشترك',app:'التطبيق',direct:'رابط مباشر'};
const WEIGHT_REASONS={not_configured:'هذه النسخة تستخدم المتوسط العادي.',invalid_weights:'أوزان النسخة المحفوظة غير صالحة لحساب نتيجة مركبة.',no_complete_valid_responses:'لا توجد إجابات مكتملة صالحة لكل المعايير.',legacy_target_version_unknown:'نسخة الجهة المستهدفة غير محفوظة في هذه التقييمات القديمة.',published_version_missing:'تعذر العثور على إعدادات النسخة المنشورة المحفوظة.'};
const showNumber=value=>value===null||value===undefined?'—':String(value);
const reportError=error=>METRICS_MESSAGES[error?.message]||msg(error);
function timeLabel(value){if(!value)return'لا توجد بيانات مستلمة ضمن الاختيار';const date=new Date(value);return Number.isNaN(date.valueOf())?'توقيت غير متاح':date.toLocaleString('ar-YE');}
function metricCard(label,value){return h('div',{class:'kpi compact'},h('span',{},label),h('strong',{},showNumber(value)));}
function table(headers,rows){return h('div',{class:'table-wrap'},h('table',{},h('thead',{},h('tr',{},headers.map(label=>h('th',{scope:'col'},label)))),h('tbody',{},rows.map(cells=>h('tr',{},cells.map(value=>h('td',{},value)))))));}
function optionLabel(answer,labels={}){if(labels[answer])return labels[answer];const match=String(answer).match(/^(.*) \/ rank (\d+)$/);if(match)return(labels[match[1]]||match[1])+' · المرتبة '+match[2];return({yes:'نعم',no:'لا',true:'موافق'})[answer]||answer;}

// The caller disposes this view whenever the workspace or tab changes. Each
// response is also tied to its request generation so old filters cannot win.
export function renderMetricsDashboard({host,site,sites=[],isActive=()=>true}){
  let disposed=false,requestSequence=0,inFlight=false,query='',lastSuccess=null,timer;
  const openedDetails=new Set();
  const status=h('p',{class:'notice small',role:'status','aria-live':'polite'},'جارٍ تحميل التقرير…');
  const summary=h('div',{class:'metrics-summary'}),privateRows=h('div',{class:'metrics-private'}),exports=h('div',{class:'actions'}),historyHost=h('div');
  const from=field('الاستلام من — توقيت جهازك','datetime-local'),until=field('الاستلام قبل — توقيت جهازك','datetime-local');
  const kind=selectField('نوع البيانات',[['','كل الأنواع']]),source=selectField('مصدر البيانات',[['','كل المصادر']]);
  const bucket=selectField('فترات الرسم حسب UTC',Object.entries(BUCKET_LABELS),'auto');
  const comparison=selectField('المقارنة الزمنية',[['none','دون مقارنة'],['previous_period','الفترة السابقة بالطول نفسه']],'none');
  const grouping=selectField('تجميع السجلات',Object.entries(GROUP_LABELS),'none');
  const cohort=selectField('السؤال الفئوي والنسخة',[['','اختر سؤالًا فئويًا محفوظًا']]);
  const updateCohort=()=>{cohort.node.hidden=grouping.input.value!=='question';cohort.input.disabled=cohort.node.hidden;cohort.input.required=!cohort.node.hidden;};
  grouping.input.addEventListener('change',updateCohort);updateCohort();
  const filterForm=h('form',{class:'card form-card'},h('h2',{},'نطاق التقرير'),h('div',{class:'grid'},from.node,until.node,kind.node,source.node,bucket.node,comparison.node,grouping.node,cohort.node),h('p',{class:'muted small'},'تعتمد الفترة على وقت وصول البيانات إلى الخادم: البداية مشمولة والنهاية غير مشمولة. الإرسال المتأخر يدخل عند استلامه. المقارنة تحتاج بداية ونهاية محددتين، وتستخدم مدة مساوية تسبق البداية مباشرة.'),h('button',{type:'submit',class:'btn'},'تطبيق الفلاتر'),button('مسح الفلاتر',()=>{from.input.value='';until.input.value='';kind.input.value='';source.input.value='';bucket.input.value='auto';comparison.input.value='none';grouping.input.value='none';cohort.input.value='';updateCohort();query='';return draw(true);},'btn secondary'));
  function useDays(days){
    const end=new Date();
    end.setHours(0,0,0,0);
    end.setDate(end.getDate()+1);
    const start=new Date(end);
    start.setDate(start.getDate()-days);
    from.input.value=isoToLocalInput(start);
    until.input.value=isoToLocalInput(end);
    filterForm.requestSubmit();
  }
  const periods=h('div',{class:'actions report-periods',role:'group','aria-label':'فترة سريعة بتوقيت جهازك'},
    [[1,'اليوم'],[7,'آخر 7 أيام'],[30,'آخر 30 يومًا']].map(([days,label])=>
      button(label,()=>useDays(days),'btn secondary')));
  filterForm.prepend(periods);
  const refresh=button('تحديث الآن',()=>draw(true),'btn secondary');
  const print=button('طباعة التقرير / حفظ PDF من المتصفح',()=>window.print(),'btn secondary');
  print.disabled=true;
  const container=h('section',{class:'metrics-dashboard'},filterForm,
    h('div',{class:'actions'},refresh,print,h('small',{class:'muted'},'الطباعة تشمل الملخص والفلاتر المطبقة والتفاصيل المفتوحة. تُستبعد معلومات الاتصال والملاحظات الخاصة.')),
    status,exports,summary,privateRows,historyHost);
  host.append(container);
  const active=()=>!disposed&&container.isConnected&&isActive();
  const title=id=>sites.find(item=>item.id===id)?.title||id;
  const history=renderMetricsHistory({host:historyHost,site,isActive:active,title});

  function refreshOptions(input,items,labels,allLabel){
    const selected=input.value;
    input.replaceChildren(h('option',{value:''},allLabel),...(items||[]).map(value=>h('option',{value},labels[value]||value)));
    if(selected&&!(items||[]).includes(selected))input.append(h('option',{value:selected},labels[selected]||selected));
    input.value=selected;
  }
  function selectedQuery(){
    const parameters=new URLSearchParams();
    const start=from.input.value?localInputToISO(from.input.value):'',end=until.input.value?localInputToISO(until.input.value):'';
    if(start&&end&&Date.parse(start)>=Date.parse(end))throw new Error('وقت البداية يجب أن يسبق وقت النهاية.');
    if(comparison.input.value==='previous_period'&&(!start||!end))throw new Error('METRICS_COMPARISON_REQUIRES_BOUNDS');
    if(grouping.input.value==='question'&&!cohort.input.value)throw new Error('METRICS_COHORT_REQUIRED');
    for(const [key,value]of Object.entries({received_from:start,received_until:end,kind:kind.input.value,source:source.input.value,bucket:bucket.input.value,comparison:comparison.input.value,group_by:grouping.input.value,cohort:grouping.input.value==='question'?cohort.input.value:''}))if(value)parameters.set(key,value);
    return parameters.toString();
  }
  filterForm.addEventListener('submit',event=>{
    event.preventDefault();
    try{query=selectedQuery();void draw(true);}catch(error){status.textContent=reportError(error);}
  });

  function render(report){
    refreshOptions(kind.input,report.filter_options?.kinds,KIND_LABELS,'كل الأنواع');
    refreshOptions(source.input,report.filter_options?.sources,SOURCE_LABELS,'كل المصادر');
    const cohortOptions=report.groups?.cohort_options||[],cohortLabels=Object.fromEntries(cohortOptions.map(item=>[item.key,item.title+' · '+item.key]));
    const pendingCohort=cohort.input.value,pendingCohortLabel=cohort.input.selectedOptions?.[0]?.textContent;
    refreshOptions(cohort.input,cohortOptions.map(item=>item.key),cohortLabels,'اختر سؤالًا فئويًا محفوظًا');
    if(pendingCohort&&!cohortOptions.some(item=>item.key===pendingCohort)){cohort.input.append(h('option',{value:pendingCohort},pendingCohortLabel||pendingCohort));cohort.input.value=pendingCohort;}
    const scope=report.scope||{},visibility=report.visibility||{};
    const scopeTitle=scope.kind==='platform'?'ملخص المساحات المسموح بها لحسابك':scope.kind==='event'?'ملخص الفعالية والجهات المسموح بها ضمنها':'نتائج هذه الجهة والتقييمات الموجهة إليها';
    summary.replaceChildren(h('h2',{},scopeTitle),h('p',{class:'muted'},'أُنشئ التقرير: '+timeLabel(report.generated_at||report.as_of)),h('p',{class:'muted'},'آخر بيانات مستلمة ضمن الفلاتر: '+timeLabel(report.latest_received_at)),h('div',{class:'kpi-grid'},metricCard('جلسات تصفح الصفحات',report.page_sessions),metricCard('معرّفات متصفح تقريبية',report.browser_ids_estimate),metricCard('جلسات أجهزة مشتركة',report.kiosk_sessions),metricCard('أشخاص فريدون موثّقون','غير متاح')),h('div',{class:'notice'},(report.notes||[]).map(note=>h('p',{},note))),h('div',{class:'kpi-grid'},Object.entries(KIND_LABELS).map(([key,label])=>metricCard(label,report.counts?.[key]||0))));
    const applied=report.filters||{};
    summary.prepend(h('p',{class:'notice small'},'الفلاتر المطبقة: '+(applied.kind?KIND_LABELS[applied.kind]||applied.kind:'كل الأنواع')+' · '+(applied.source?SOURCE_LABELS[applied.source]||applied.source:'كل المصادر')+' · من '+(applied.received_from?timeLabel(applied.received_from):'بداية السجل')+' إلى ما قبل '+(applied.received_until?timeLabel(applied.received_until):'وقت التقرير')));
    summary.prepend(h('p',{class:'muted small'},'التجميع المطبق: '+(GROUP_LABELS[applied.group_by]||GROUP_LABELS.none)+' · '+(BUCKET_LABELS[applied.bucket]||BUCKET_LABELS.auto)+' · '+(applied.comparison==='previous_period'?'مقارنة الفترة السابقة المتساوية':'دون مقارنة زمنية')));
    summary.prepend(h('h1',{class:'metrics-print-title'},'إيفنتنا · '+(site.draft?.title||site.title||site.id)));
    if(!Object.values(report.counts||{}).some(value=>value>0))summary.append(h('p',{class:'notice'},'لا توجد سجلات مستلمة تطابق الفلاتر الحالية.'));
    if(Object.keys(report.source_counts||{}).length)summary.append(h('section',{class:'card mini'},h('h3',{},'مصادر السجلات المستلمة'),h('p',{class:'muted small'},'المصدر معلن من العميل؛ لا يثبت جهازًا فعليًا أو شخصًا فريدًا.'),table(['المصدر','عدد السجلات'],Object.entries(report.source_counts).map(([key,count])=>[SOURCE_LABELS[key]||key,count]))));
    if((report.site_visit_breakdown||[]).length)summary.append(h('section',{class:'card'},h('h3',{},'تفصيل الزيارات حسب الصفحة'),h('p',{class:'muted'},'قد يظهر المتصفح نفسه في أكثر من صفحة. لا يُجمع هذا الجدول باعتباره عدد أشخاص.'),table(['الصفحة','جلسات الصفحات','معرّفات المتصفح التقريبية','جلسات الأجهزة المشتركة'],report.site_visit_breakdown.map(row=>[title(row.site_id),row.page_sessions,row.browser_ids_estimate,row.kiosk_sessions]))));
    for(const [key,counts]of Object.entries(report.questions||{})){
      const stats=report.question_statistics?.[key]||{},labels=report.question_labels?.[key]||{},total=Object.values(counts).reduce((sum,value)=>sum+value,0);
      if(['ranking','rating','emoji','slider'].includes(labels.type))continue;
      summary.append(h('section',{class:'card mini'},h('h3',{},labels.title||key),h('small',{class:'muted'},key+' · إجابات مستلمة: '+showNumber(stats.response_count)+' · عناصر مختارة أو مراتب: '+showNumber(stats.counted_item_count)),h('p',{class:'muted small'},'شريط كل خيار يقارن عدد عناصره بمجموع العناصر المعروضة؛ السؤال متعدد الخيارات قد ينتج أكثر من عنصر لكل إجابة.'),Object.entries(counts).map(([answer,count])=>h('div',{class:'result-row'},h('span',{},optionLabel(answer,labels.options)),h('strong',{},count),h('progress',{max:total||1,value:count,'aria-label':optionLabel(answer,labels.options)})))));
    }
    for(const [key,count]of Object.entries(report.text_answer_counts||{}))summary.append(h('p',{class:'notice small'},(report.question_labels?.[key]?.title||key)+' · '+count+' إجابات محفوظة دون عرض القيم في التقرير.'));
    for(const [key,result]of Object.entries(report.nps||{}))summary.append(h('section',{class:'card mini'},h('h3',{},'صافي نقاط التوصية · '+(report.question_labels?.[key]?.title||key)),h('p',{class:'muted small'},key),h('div',{class:'kpi-grid'},metricCard('NPS من ‎−100 إلى 100',result.score),metricCard('إجابات صالحة من 0 إلى 10',result.count),metricCard('المروّجون · 9–10',result.promoters),metricCard('المحايدون · 7–8',result.passives),metricCard('المنتقدون · 0–6',result.detractors)),h('p',{class:'muted'},'الحساب = 100 × (المروّجين − المنتقدين) ÷ الإجابات الصالحة. غير المجاب عنه: '+showNumber(result.missing_count)+'؛ غير الصالح: '+showNumber(result.invalid_count)+'. الغياب محسوب داخل النماذج المستلمة التي ظهر فيها السؤال.')));
    for(const [key,result]of Object.entries(report.rating_versions||{})){
      const details=h('section',{class:'card mini'},h('h3',{},'التقييم · '+title(result.site_id)),h('p',{class:'muted small'},key),h('p',{},'متوسط التقييم العام: '+showNumber(result.rating?.average)+' / 5 · عدد التقييمات الصالحة: '+showNumber(result.rating?.count)),h('p',{class:'muted small'},'أسماء المعايير والأوزان مأخوذة من النسخة المنشورة وقت التقييم.'));
      for(const [criterion,value]of Object.entries(result.criteria||{}))details.append(h('div',{class:'result-row'},h('span',{},result.criteria_labels?.[criterion]||criterion),h('strong',{},showNumber(value.average)+' / 5'),h('small',{class:'muted'},'العدد '+value.count)));
      if(result.scoring==='weighted')details.append(h('p',{},'التقييم المركب بالأوزان: '+showNumber(result.weighted_average)+' / 5 · إجابات مكتملة محتسبة: '+showNumber(result.weighted_count)),h('p',{class:'muted small'},'يُحسب لكل إجابة مكتملة مجموع (درجة المعيار × وزنه) ÷ مجموع الأوزان، ثم متوسط الإجابات المكتملة. المستبعد: '+showNumber(result.weighted_excluded_count)),table(['المعيار','الوزن النسبي'],Object.entries(result.criteria_weights||{}).map(([criterion,weight])=>[result.criteria_labels?.[criterion]||criterion,showNumber(weight)])));
      if(result.weighted_reason)details.append(h('p',{class:'notice small'},WEIGHT_REASONS[result.weighted_reason]||'لا تتوفر نتيجة مركبة لهذه النسخة.'));
      summary.append(details);
    }
    summary.append(renderMetricsDetails(report,title,openedDetails));
    if(report.groups?.cohort_options_omitted_count)summary.append(h('p',{class:'notice small'},'قائمة أسئلة التجميع تعرض أول 200 سؤال ونسخة. ضيّق الفترة أو الصفحة للوصول إلى خيارات إضافية.'));
    privateRows.replaceChildren();
    if(visibility.aggregate_only)privateRows.append(h('p',{class:'notice small'},'يعرض هذا النطاق أعدادًا ونتائج مجمّعة. بيانات الاتصال والملاحظات المكتوبة لا تظهر فيه.'));
    if(visibility.feedback_notes&&(report.feedback_notes||[]).length)privateRows.append(h('section',{class:'card'},h('h3',{},'أحدث الملاحظات المكتوبة لهذه الجهة'),h('p',{class:'muted'},'خاصة بالمخوّلين، ولا تُنشر للجمهور. يعرض التقرير أحدث '+showNumber(report.private_row_limit)+' سجلًا كحد أقصى ضمن الفلاتر.'),h('div',{class:'record-list'},report.feedback_notes.map(row=>h('div',{class:'record-line note-row'},h('div',{},h('strong',{},row.target||'تقييم عام'),h('p',{},row.note)),h('small',{class:'muted'},timeLabel(row.received_at)))))));
    if(visibility.contact_details&&(report.follow_requests||[]).length)privateRows.append(h('section',{class:'card'},h('h3',{},'طلبات التواصل الخاصة بهذه الجهة'),h('p',{class:'muted'},'بيانات خاصة للمخوّلين فقط. يعرض التقرير أحدث '+showNumber(report.private_row_limit)+' سجلًا كحد أقصى ضمن الفلاتر.'),h('div',{class:'record-list'},report.follow_requests.map(row=>h('div',{class:'record-line note-row'},h('div',{},h('strong',{},row.name||'زائر'),h('p',{},[row.phone,row.email,row.job].filter(Boolean).join(' · ')),row.message?h('p',{},row.message):null,h('small',{class:'muted'},'التفضيل: '+(row.preferred_channel||'غير محدد')+(row.marketing?' · وافق على المتابعة التسويقية':''))),h('small',{class:'muted'},timeLabel(row.received_at)))))));
    const suffix=query?'?'+query:'';
    exports.replaceChildren(h('a',{class:'btn secondary',href:'/api/admin/sites/'+encodeURIComponent(site.id)+'/metrics.csv'+suffix},'تنزيل ملخص الأرقام CSV — بالفلاتر المطبقة'));
    if(visibility.raw_export_allowed)exports.append(h('a',{class:'btn secondary',href:'/api/admin/sites/'+encodeURIComponent(site.id)+'/export'},'تصدير السجلات الأصلية الخاصة بهذه المساحة'),h('small',{class:'muted'},'التصدير الأصلي يتضمن البيانات الخاصة المسموح بها، ويقتصر على هذه المساحة دون فلاتر التقرير.'));
    history.updateReport(report);
  }

  async function draw(force=false){
    if(!active()||(!force&&(inFlight||document.visibilityState==='hidden')))return;
    const sequence=++requestSequence,requestedQuery=query;inFlight=true;print.disabled=true;
    status.textContent=lastSuccess?'جارٍ التحديث… آخر نجاح: '+timeLabel(lastSuccess):'جارٍ تحميل التقرير…';
    privateRows.replaceChildren();exports.replaceChildren();
    history.invalidate();
    try{
      const report=await api('/api/admin/sites/'+encodeURIComponent(site.id)+'/metrics'+(requestedQuery?'?'+requestedQuery:''));
      if(!active()||sequence!==requestSequence)return;
      lastSuccess=new Date().toISOString();render(report);print.disabled=false;
      if(timer===null)timer=setInterval(()=>{void draw();},5000);
      status.textContent='آخر تحديث ناجح: '+timeLabel(lastSuccess)+' · تحديث دوري كل 5 ثوانٍ أثناء عرض الصفحة.';
    }catch(error){
      if(!active()||sequence!==requestSequence)return;
      privateRows.replaceChildren();exports.replaceChildren();
      if(error.status===403&&['SUBSCRIPTION_INACTIVE','TENANT_FEATURE_DISABLED','UNSUBSCRIBED_GRACE_ENDED'].includes(error.message)){summary.replaceChildren();clearInterval(timer);timer=null;status.textContent='التقرير الحالي غير متاح حسب سياسة الخدمة. '+reportError(error)+' يظل سجل اللقطات المحفوظة متاحًا ضمن صلاحياتك.';}
      else if(error.status===401||error.status===403){summary.replaceChildren();history.block();clearInterval(timer);timer=null;status.textContent='توقف التقرير لأن الدخول أو صلاحية العرض لم يعودا متاحين. '+reportError(error);}
      else status.textContent=(lastSuccess?'تعذر التحديث. الأرقام المعروضة قديمة؛ آخر نجاح: '+timeLabel(lastSuccess)+'، وقد لا تطابق الفلاتر الجديدة. ':'تعذر تحميل التقرير. ')+reportError(error)+' تم إخفاء البيانات الخاصة حتى نجاح الاتصال.';
    }finally{if(sequence===requestSequence)inFlight=false;}
  }
  timer=setInterval(()=>{void draw();},5000);
  void draw(true);
  return()=>{disposed=true;requestSequence++;clearInterval(timer);openedDetails.clear();history.dispose();privateRows.replaceChildren();exports.replaceChildren();};
}
