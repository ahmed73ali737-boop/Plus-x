import {check,field,h} from './ui.mjs';

export const SCHEDULE_ERRORS={
  ANALYTICS_SCHEDULE_INPUT_INVALID:'راجع اختيار الجدولة والفاصل الزمني.',
  ANALYTICS_SCHEDULE_CONSENT_REQUIRED:'اختر الفاصل وأكّد موافقتك الحالية قبل تفعيل الجدولة.',
  ANALYTICS_SCHEDULE_CHANGED:'تغيرت الجدولة. راجع حالتها الحالية ثم أكّد اختيارك مجددًا.',
  ANALYTICS_SCHEDULE_RECONFIRM_REQUIRED:'تغيرت بيانات الدخول. حدّث السجل ثم اختر الفاصل وأكّد موافقتك من جديد.',
  ANALYTICS_SCHEDULE_RULE_DISABLED:'فعّل القاعدة أولًا، ثم اختر جدولة جديدة بموافقة صريحة.',
  ANALYTICS_SCHEDULE_OWNER_UNAVAILABLE:'لا يمكن تفعيل الجدولة لهذا الحساب حاليًا. أكمل إعداد كلمة المرور وراجع حالة الحساب والصلاحيات.',
  ANALYTICS_SCHEDULE_NOT_FOUND:'لا توجد جدولة محفوظة لهذه القاعدة.',
};
const LABELS={unconfigured:'يدوي فقط — لم تُضبط جدولة',scheduled:'بانتظار موعد الأهلية التالي',due:'حان الموعد — بانتظار دفعة يشغّلها المشغّل',paused:'الجدولة موقوفة',cancelled:'أُلغيت الجدولة',blocked:'الجدولة محجوبة وتحتاج مراجعة',error:'توقفت الجدولة بعد خطأ'};
const REASONS={owner_unavailable:'الحساب غير نشط أو يحتاج إكمال إعداد كلمة المرور',authority_unavailable:'صلاحية قراءة النطاق لم تعد متاحة',authority_changed:'تغيرت صلاحيات الحساب أو ملكية المساحة',owner_credentials_changed:'تغيرت كلمة المرور أو حالة إعدادها',rule_disabled:'القاعدة متوقفة',rule_changed:'تغيرت إعدادات القاعدة وتحتاج موافقة جديدة',rule_unavailable:'القاعدة لم تعد متاحة',evaluation_admission_blocked:'سياسة الخدمة أو صلاحيات التقييم تمنع تنفيذًا جديدًا',evaluation_failed:'تعذر إكمال التقييم؛ راجع الحالة قبل تفعيل جدولة جديدة'};
const when=value=>value?new Date(value).toLocaleString('ar-YE'):'—';
REASONS.consent_changed='تغير إصدار الموافقة المطلوبة؛ يلزم اختيار وموافقة جديدان';
const OUTCOMES={triggered:'تحقق الحد وسُجل تنبيه محلي',cooldown:'منعت التهدئة تنبيهًا مكررًا',clear:'لم يتحقق الشرط',insufficient_data:'إجابات صالحة دون الحد الأدنى',metric_unavailable:'المؤشر غير متاح',disabled:'القاعدة متوقفة'};

export function renderAnalyticsSchedule({rule,onChange}){
  const schedule=rule.schedule||{revision:0,state:'unconfigured',status:'unconfigured'};
  const panel=h('section',{class:'card mini analytics-schedule'},h('h5',{},'جدولة تقييم محلي باختيارك'),
    h('p',{class:'notice small'},LABELS[schedule.status]||LABELS[schedule.state]),
    h('p',{class:'muted small'},'الحالة حسب قراءة '+when(schedule.observed_at)+'؛ حدّث سجل التقارير لجلب نتائج الدفعات اللاحقة.'),
    h('p',{class:'muted small'},'الفاصل المحفوظ: '+(schedule.interval_minutes??'—')+' دقيقة · الموعد التالي: '+when(schedule.next_due_at)+' · آخر محاولة: '+when(schedule.last_attempted_at)+' · آخر تقييم دوري: '+when(schedule.last_evaluated_at)),
    h('p',{class:'muted small'},'كل قاعدة تبدأ يدويًا. هذه المواعيد لا تثبت وجود مشغّل يعمل؛ التنفيذ يحتاج أمر دفعة محليًا صريحًا من المشغّل. لا تُرسل رسائل خارجية ولا تُعاد الفترات الفائتة.'));
  if(schedule.last_outcome)panel.append(h('p',{class:'notice small'},'آخر نتيجة دورية: '+(OUTCOMES[schedule.last_outcome]||'غير متاحة')+' · فترات فائتة تُركت دون إعادة: '+(schedule.skipped_intervals||0)));
  if(schedule.last_error_code)panel.append(h('p',{class:'notice small'},REASONS[schedule.last_error_code]||'توقفت الجدولة وتحتاج مراجعة.'));
  if(schedule.consented_at)panel.append(h('p',{class:'muted small'},'آخر موافقة: '+when(schedule.consented_at)+' · نسخة القاعدة عند الموافقة: '+schedule.consented_rule_revision));
  const actions=h('div',{class:'actions'});
  if(schedule.state==='active')actions.append(h('button',{type:'button',class:'btn secondary',onclick:()=>onChange({mode:'pause',revision:schedule.revision})},'إيقاف الجدولة'));
  if(!['unconfigured','cancelled'].includes(schedule.state))actions.append(h('button',{type:'button',class:'btn secondary',onclick:()=>onChange({mode:'cancel',revision:schedule.revision})},'إلغاء الجدولة'));
  panel.append(actions);
  if(rule.enabled){
    const interval=field('الفاصل الذي تختاره — دقائق','number','',{min:15,max:10080,step:1,required:true});
    const consent=check('أوافق على تقييم هذه القاعدة دوريًا محليًا بالفاصل الذي اخترته، عند تشغيل دفعة مصرح بها، مع صلاحياتي الحالية ودون إرسال خارجي.',false);
    consent.input.required=true;
    const form=h('form',{},interval.node,h('p',{class:'muted small'},'الحدود التقنية 15–10080 دقيقة. اترك الحقل فارغًا إذا لم تختر جدولة. تغيير القاعدة أو تعطيلها يوقف الجدولة؛ إعادة التفعيل تحتاج اختيارًا وموافقة جديدين.'),consent.node,h('button',{type:'submit',class:'btn secondary'},'حفظ الموافقة وتفعيل الجدولة المحلية'));
    form.addEventListener('submit',event=>{event.preventDefault();if(!consent.input.checked||!interval.input.value)return;void onChange({mode:'enable',revision:schedule.revision,rule_revision:rule.revision,interval_minutes:Number(interval.input.value),consent:true,consent_version:1});});
    panel.append(h('details',{},h('summary',{},'اختيار جدولة جديدة أو إعادة تأكيدها'),form));
  }else panel.append(h('p',{class:'muted small'},'تفعيل القاعدة يتيح اختيار جدولة جديدة؛ لا يعيد تشغيل جدولتها السابقة تلقائيًا.'));
  return panel;
}
