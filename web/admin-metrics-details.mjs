import {h} from './ui.mjs';

export const BUCKET_LABELS={auto:'تلقائي — حتى 366 فترة',hour:'ساعة UTC',day:'يوم UTC',week:'أسبوع UTC — يبدأ الاثنين',month:'شهر UTC'};
export const GROUP_LABELS={none:'دون تجميع إضافي',source:'حسب مصدر السجل',site:'حسب صفحة الاستلام',question:'حسب إجابة سؤال فئوي محفوظ'};
export const METRICS_MESSAGES={
  METRICS_BUCKET_INVALID:'اختر فترة زمنية متاحة.',METRICS_COMPARISON_INVALID:'اختر طريقة مقارنة متاحة.',
  METRICS_COMPARISON_REQUIRES_BOUNDS:'حدد بداية ونهاية صريحتين لمقارنة الفترة السابقة.',
  METRICS_COMPARISON_RANGE_INVALID:'الفترة السابقة خارج النطاق الزمني المدعوم. راجع البداية والنهاية.',
  METRICS_GROUP_INVALID:'اختر تجميعًا متاحًا للسجلات.',METRICS_COHORT_REQUIRED:'اختر سؤالًا فئويًا لتجميع الإجابات.',
  METRICS_COHORT_INVALID:'اختر سؤالًا من النسخ المنشورة المتاحة.',
  METRICS_COHORT_UNAVAILABLE:'السؤال الفئوي غير متاح في هذا النطاق أو النسخة. امسح التجميع واختر سؤالًا متاحًا.',
};
const KIND_LABELS={visit:'زيارات',survey:'استبيانات',poll:'أصوات',feedback:'تقييمات',follow:'متابعة',profile:'بيانات اختيارية',ad_view:'ظهور إعلاني',ad_click:'نقرات إعلانية'};
const SOURCE_LABELS={web:'الموقع',qr:'رمز QR',kiosk:'جهاز مشترك',app:'التطبيق',direct:'رابط مباشر',__unknown_source__:'مصدر قديم غير معروف'};
const OVERVIEW_LABELS={page_sessions:'جلسات الصفحات',browser_ids_estimate:'معرّفات متصفح تقريبية',kiosk_sessions:'جلسات أجهزة مشتركة'};
const UNIT_LABELS={scale_points:'نقاط المقياس',scale_points_1_to_5:'نقاط من 5',allocation_points:'نقاط توزيع',rank_position:'المرتبة',NPS_points:'نقاط NPS'};
const number=value=>value===null||value===undefined?'—':String(value);
const percentage=value=>value===null||value===undefined?'—':number(value)+'٪';
const signed=value=>value===null||value===undefined?'—':(value>0?'+':'')+number(value);
function utc(value){if(!value)return'—';const parsed=new Date(value);return Number.isNaN(parsed.valueOf())?'—':parsed.toISOString().replace('T',' ').replace('.000Z',' UTC');}
function table(headers,rows){return h('div',{class:'table-wrap'},h('table',{},h('thead',{},h('tr',{},headers.map(label=>h('th',{scope:'col'},label)))),h('tbody',{},rows.map(cells=>h('tr',{},cells.map(value=>h('td',{},value)))))));}
function binLabel(bin){return bin.interval==='exact'?number(bin.from):number(bin.from)+(bin.interval==='inclusive_both'?' إلى ':' إلى أقل من ')+number(bin.until);}
function counters(result){return h('p',{class:'muted small'},'إجابات صالحة: '+number(result.count)+' · غير مجاب: '+number(result.missing_count)+' · مستبعدة لعدم الصلاحية: '+number(result.invalid_count)+' · النماذج المستلمة المؤهلة: '+number(result.eligible_count));}
function scaleLabel(scale){if(!scale)return'لا يتوفر تعريف مقياس صالح في هذه النسخة.';return'المقياس المحفوظ: '+number(scale.min)+(scale.min_label?' · '+scale.min_label:'')+' إلى '+number(scale.max)+(scale.max_label?' · '+scale.max_label:'');}

export function renderMetricsDetails(report,title,opened=new Set()){
  const host=h('div',{class:'metrics-details'});
  // Long distributions are built on demand. Expansion survives each automatic
  // refresh because the owning dashboard retains this set for its generation.
  function details(key,label,content){
    const node=h('details',{class:'card mini',open:opened.has(key)},h('summary',{},label));
    let loaded=false;
    function load(){if(node.open&&!loaded){node.append(content());loaded=true;}}
    load();node.addEventListener('toggle',()=>{if(!node.isConnected)return;if(node.open)opened.add(key);else opened.delete(key);load();});
    return node;
  }
  function heading(key,label){return h('div',{},h('h3',{},label+' · '+(report.question_labels?.[key]?.title||key)),h('p',{class:'muted small'},key));}

  const series=report.time_series||{};
  if(series.available){
    const card=h('section',{class:'card'},h('h3',{},'حركة الاستلام حسب الوقت'),h('p',{class:'muted'},'التوقيت UTC؛ '+(BUCKET_LABELS[series.bucket]||'لا توجد فترة قابلة للعرض')+'. الفترات الخالية معروضة بصفر. كل رقم يمثل سجلات وصلت إلى الخادم.'),h('p',{class:'muted small'},'السجلات الداخلة في الجدول: '+number(series.included_record_count)+' · سجلات دون وقت استلام صالح: '+number(series.invalid_received_at_count)));
    if((series.rows||[]).length){
      card.append(details('time_series','عرض '+series.rows.length+' فترة زمنية',()=>table(['البداية UTC','إلى ما قبل UTC','حالة الفترة','كل السجلات',...Object.values(KIND_LABELS)],series.rows.map(row=>[utc(row.window_from),utc(row.window_until),[row.partial_boundary?'جزء من الفترة التقويمية':'فترة تقويمية كاملة',row.window_complete===false?'لم تنتهِ بعد':''].filter(Boolean).join(' · '),row.submission_count,...Object.keys(KIND_LABELS).map(key=>row.counts?.[key]||0)]))));
    }else card.append(h('p',{class:'notice small'},'لا توجد أوقات استلام ضمن الاختيار. تحديد بداية ونهاية يتيح عرض الفترات الخالية أيضًا.'));
    host.append(card);
  }else if(series.reason)host.append(h('p',{class:'notice'},'عدد الفترات الزمنية يتجاوز '+number(series.max_buckets)+'. اختر تجميعًا تلقائيًا أو نطاقًا زمنيًا أقصر لعرض الجدول. تظل بقية المجاميع تشمل كامل الاختيار.'));

  const comparison=report.comparison||{};
  if(comparison.available){
    const card=h('section',{class:'card'},h('h3',{},'مقارنة الفترة السابقة المتساوية'),h('p',{},'الحالية: '+utc(comparison.current.received_from)+' → '+utc(comparison.current.received_until)),h('p',{},'السابقة: '+utc(comparison.previous.received_from)+' → '+utc(comparison.previous.received_until)),h('p',{class:'muted small'},'طول كل فترة '+number(comparison.duration_seconds)+' ثانية. البداية مشمولة والنهاية غير مشمولة، مع نطاق الصلاحيات وفلاتر النوع والمصدر نفسها. النتائج الخاصة بالأسئلة تقارن النسخة المنشورة نفسها فقط.'));
    if(comparison.current_window_complete===false)card.append(h('p',{class:'notice'},'الفترة الحالية لم تنتهِ بعد؛ المقارنة تشمل ما استُلم حتى وقت إنشاء التقرير.'));
    card.append(h('p',{class:'muted small'},'شرطة النسبة تعني أن الأساس السابق صفر، أو لا توجد إجابات صالحة، أو أن التغير يُقاس بالنقاط/الرتب. انخفاض متوسط المرتبة يدل على ترتيب أفضل.'));
    const measureLabel=measure=>measure.section==='overview'?OVERVIEW_LABELS[measure.metric]||measure.metric:measure.section==='counts'?KIND_LABELS[measure.metric]||measure.metric:[measure.label,measure.question||measure.dimension,measure.metric==='weighted_average'?'متوسط موزون':'',UNIT_LABELS[measure.unit]||''].filter(Boolean).join(' · ');
    const measureTable=items=>table(['المؤشر','الحالية','السابقة','التغير المطلق','التغير النسبي','مقام الحالية / السابقة'],items.map(item=>[measureLabel(item),number(item.current),number(item.previous),signed(item.absolute_change),item.percentage_change===null?'—':signed(item.percentage_change)+'٪',number(item.current_denominator)+' / '+number(item.previous_denominator)]));
    card.append(measureTable(comparison.measures.filter(item=>['overview','counts'].includes(item.section))));
    const versions=comparison.measures.filter(item=>!['overview','counts'].includes(item.section));
    if(versions.length)card.append(details('comparison_versions','مقارنة '+versions.length+' مؤشرًا من النسخ المحفوظة',()=>measureTable(versions)));
    host.append(card);
  }

  for(const [key,result]of Object.entries(report.scales||{})){
    if(report.question_labels?.[key]?.type==='nps')continue;
    host.append(h('section',{class:'card mini'},heading(key,'توزيع المقياس'),counters(result),h('p',{},scaleLabel(result.scale)),h('p',{},'متوسط الإجابات الصالحة: '+number(result.average)),table(['قيمة / مجال','إجابات صالحة','النسبة من الإجابات الصالحة'],result.distribution.map(bin=>[binLabel(bin),bin.count,result.count?percentage(Math.round(10000*bin.count/result.count)/100):'—']))));
  }
  for(const [key,result]of Object.entries(report.matrix||{})){
    const card=h('section',{class:'card mini'},heading(key,'نتائج المصفوفة'),counters(result),h('p',{},scaleLabel(result.scale)),h('p',{class:'muted small'},'لكل صف مقام مستقل من القيم الصالحة التي وصلت له. الصف المتروك في مصفوفة اختيارية لا يصبح صفرًا؛ الإجابة ذات قيمة أو صف غير صالح تُستبعد كاملة.'),table(['الصف','متوسط النقاط','إجابات الصف','غير مجاب في الصف','إجابات مستبعدة'],result.rows.map(row=>[row.label,number(row.average),row.count,row.missing_count,row.excluded_answer_count])));
    if(result.rows.length)card.append(details('matrix:'+key,'عرض توزيع درجات كل صف',()=>table(['الصف','قيمة / مجال','العدد','مقام الصف'],result.rows.flatMap(row=>row.distribution.map(bin=>[row.label,binLabel(bin),bin.count,row.count])))));
    host.append(card);
  }
  for(const [key,result]of Object.entries(report.allocations||{})){
    host.append(h('section',{class:'card mini'},heading(key,'توزيع 100 نقطة'),counters(result),h('p',{},'مجموع النقاط المحتسبة: '+number(result.total_points)+' · 100 نقطة لكل إجابة صالحة.'),h('p',{class:'muted small'},'متوسط الخيار = مجموع نقاطه ÷ '+number(result.count)+' إجابة صالحة. حصة الخيار = نقاطه ÷ مجموع '+number(result.total_points)+' نقطة. الخيارات المتروكة في إجابة صالحة تدخل بصفر؛ هذه نقاط توزيع، ولا تمثل مبلغًا ماليًا.'),table(['الخيار','مجموع النقاط','متوسط من 100','حصة من جميع النقاط','إجابات أعطته أكثر من صفر'],result.options.map(option=>[option.label,number(option.total_points),number(option.average_points),percentage(option.share_percentage),option.nonzero_count]))));
  }
  for(const [key,result]of Object.entries(report.rankings||{})){
    const card=h('section',{class:'card mini'},heading(key,'ملخص الترتيب'),counters(result),h('p',{class:'muted small'},'كل إجابة محتسبة ترتب جميع الخيارات مرة واحدة. متوسط المرتبة الأقل أفضل، والتعادل يأخذ المرتبة نفسها. نقاط بوردا = مجموع (عدد الخيارات − مرتبة الخيار) عبر '+number(result.count)+' ترتيبًا كاملًا.'),table(['الترتيب المجمع','الخيار','متوسط المرتبة','المرتبة الأولى','نسبة المرتبة الأولى','نقاط بوردا'],result.options.map(option=>[number(option.summary_rank),option.label,number(option.mean_rank),option.first_place_count,percentage(option.first_place_percentage),option.borda_points])));
    if(result.options.length)card.append(details('ranking:'+key,'عرض توزيع كل خيار على المراتب',()=>table(['الخيار','المرتبة','العدد','النسبة من الترتيبات الكاملة'],result.options.flatMap(option=>option.position_counts.map(position=>[option.label,position.rank,position.count,percentage(position.percentage)])))));
    host.append(card);
  }

  const groups=report.groups||{};
  if(groups.available){
    const card=h('section',{class:'card'},h('h3',{},'مجموعات السجلات المستلمة'),h('p',{},GROUP_LABELS[groups.dimension]||groups.dimension),h('p',{class:'muted'},'التجميع يصف السجلات والإجابات المستلمة. لا يربط معرّفات المتصفح أو الاتصال، ولا يحدد أشخاصًا فريدين أو احتفاظًا بأشخاص عبر الزمن.'),h('p',{class:'muted small'},'درجات المجموعة تُعرض عند وصول '+number(groups.score_minimum_responses)+' إجابات صالحة على الأقل للمؤشر نفسه. أعداد سجلات الفئات تظل معروضة.'));
    if(groups.cohort)card.append(h('p',{},'السؤال: '+groups.cohort.title+' · '+groups.cohort.key),h('p',{class:'muted small'},'الفئة ودرجاتها مأخوذة من الإجابة المستلمة نفسها؛ غير مجاب عن الفئة: '+number(groups.unanswered_group_count)+' · فئة غير صالحة: '+number(groups.invalid_group_count)+' · سجلات خارج السؤال/نسخته: '+number(groups.unmatched_record_count)));
    const groupLabel=group=>groups.dimension==='site'?title(group.key):groups.dimension==='source'?SOURCE_LABELS[group.key]||group.label:group.label;
    card.append(table(['المجموعة','عدد السجلات','نسبة السجلات المجمعة',...Object.values(KIND_LABELS)],groups.rows.map(group=>[groupLabel(group),group.record_count,percentage(group.record_percentage),...Object.keys(KIND_LABELS).map(key=>group.counts?.[key]||0)])));
    const scores=groups.rows.flatMap(group=>(group.scores||[]).map(score=>[groupLabel(group),score.title+' · '+score.question,score.suppressed?'محجوب لصغر العدد':number(score.value),score.suppressed?'أقل من '+groups.score_minimum_responses:number(score.count),UNIT_LABELS[score.unit]||score.unit]));
    if(scores.length)card.append(details('group_scores','درجات الأسئلة داخل المجموعات',()=>table(['المجموعة','السؤال والنسخة','الدرجة','الإجابات الصالحة','الوحدة'],scores)));
    if(groups.omitted_group_count)card.append(h('p',{class:'notice'},'يقتصر الجدول على '+number(groups.max_groups)+' مجموعة. مجموعات غير معروضة: '+number(groups.omitted_group_count)+' تضم '+number(groups.omitted_record_count)+' سجلًا.'));
    if(groups.rows.some(group=>group.omitted_score_count))card.append(h('p',{class:'notice'},'تعرض المجموعة حتى '+number(groups.max_scores_per_group)+' مؤشرًا. ضيّق الفترة أو الصفحة لعرض المؤشرات الأخرى.'));
    if(!groups.grouped_record_count)card.append(h('p',{class:'notice small'},'لا توجد سجلات صالحة لهذا التجميع ضمن الفلاتر الحالية.'));
    host.append(card);
  }
  return host;
}
