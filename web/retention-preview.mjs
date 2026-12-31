import {h,api,button,modal,field,selectField,download} from './ui.mjs';

const labels={export_retention:'سجل مدد حفظ الصادرات',tax_credits:'الإشعارات الدائنة التجريبية',analytics_handoffs:'إيصالات تسليم مراجع التحليلات',download_transfers:'قياس إرسال التنزيلات',download_receipts:'إيصالات وصول بيانات التنزيل',download_totals:'طلبات التنزيل والبايتات المصرح بها',event_chat_archives:'أرشفة محادثات الفعاليات',event_chat_links:'روابط المحادثات بالفعاليات',chat_rooms:'غرف المحادثة',chat_messages:'رسائل المحادثة',chat_files:'مرفقات المحادثة',moderation_reports:'بلاغات المراجعة',support_tickets:'تذاكر الدعم',support_messages:'ردود الدعم',audit_exports:'مهام التصدير',consent_receipts:'إثباتات الموافقة',subscriptions:'الاشتراكات',invoices:'الفواتير',billing_receipts:'إيصالات الفوترة',site_pages:'الصفحات والفعاليات المرتبطة',published_versions:'نسخ النشر',visitor_submissions:'مشاركات الزوار'};
Object.assign(labels,{moderation_consents:'موافقات مشاركة البلاغات',moderation_delegations:'تفويضات مراجعة البلاغات',moderation_decisions:'قرارات البلاغات والاعتراضات',ad_campaigns:'الحملات المحلية',campaign_receipts:'إيصالات إجراءات الحملات',campaign_material_versions:'نسخ المواد المعتمدة',campaign_approvals:'اعتمادات الحملات',campaign_decisions:'قرارات الحملات',access_transitions:'انتقالات سياسة الإتاحة',access_receipts:'إيصالات مهلة السماح',analytics_snapshots:'لقطات التقارير المحتفظ بها',analytics_rules:'قواعد التنبيه المحلي',analytics_schedules:'جدولة التنبيهات وموافقاتها الحالية',analytics_alert_events:'وقائع التنبيه المحلي',registered_media:'وسائط عامة مسندة للمساحة',registered_media_receipts:'إيصالات إسناد الوسائط',export_byte_receipts:'إيصالات بايتات التصدير',storage_reservations:'حجوزات التخزين',owner_recovery_cases:'طلبات استعادة الملكية',owner_recovery_attestations:'إقرارات أهلية الاستعادة والإخطار',owner_recovery_decisions:'قرارات استعادة الملكية',registration_notice_events:'سجلات التسجيل وإقرارات النص'});
Object.assign(labels,{metadata_definitions:'تعريفات الأنواع المرنة',metadata_definition_versions:'إصدارات التعريفات المعتمدة',metadata_definition_reviews:'مراجعات التعريفات',metadata_definition_receipts:'إيصالات تهيئة التعريفات',metadata_records:'السجلات المرنة',metadata_record_counters:'تسلسل ترقيم السجلات',metadata_record_events:'تاريخ إجراءات السجلات',metadata_record_pending:'اعتمادات الإجراءات المعلقة',metadata_record_receipts:'إيصالات إجراءات السجلات',tenant_departments:'أقسام وإدارات مساحة العمل',tenant_business_roles:'الأدوار المخصصة داخل المساحة',tenant_business_role_assignments:'إسنادات الأدوار المخصصة للأعضاء',metadata_record_attachments:'المرفقات الخاصة بالسجلات المرنة',metadata_schema_migrations:'عمليات ترحيل إصدارات المخططات',metadata_computed_fields:'الحقول المحسوبة للتعريفات',metadata_workflow_policies:'سياسات الموافقات المتوازية',metadata_workflow_runs:'مسارات الموافقات المتوازية',metadata_workflow_votes:'أصوات الموافقات المتوازية'});
const unknown={backups:'النسخ الاحتياطية',unattributed_legacy_media:'وسائط قديمة لم يُثبت مالكها',unmapped_platform_analytics:'لقطات منصة غير مسندة لمساحة',shared_guest_identity:'هوية الضيف المشتركة بين الفعاليات',global_account_records:'السجلات العالمية للحسابات',self_certificate_assets:'أصول خدمة الشهادات الذاتية',global_audit_retention:'سياسة الاحتفاظ بسجل التدقيق العالمي'};
const blockers={APPROVED_ERASURE_POLICY_REQUIRED:'تحتاج كل فئة إلى سياسة محو معتمدة.',BACKUP_SCOPE_UNVERIFIED:'نطاق النسخ الاحتياطية لم يُثبت بعد.',SHARED_IDENTITY_POLICY_REQUIRED:'يلزم فصل الهوية المشتركة وحقوق المساحات الأخرى.',FINANCIAL_AND_CONSENT_RECORDS_PRESERVED:'تُحفظ السجلات المالية وإثباتات الموافقة.',LEGAL_HOLD_ACTIVE:'الحجز القانوني مفعل.',TENANT_NOT_CLOSED:'المساحة لم تُغلق.',RETENTION_PERIOD_NOT_ELAPSED:'مدة الاحتفاظ لم تنتهِ.',EXPORT_JOBS_ACTIVE:'توجد مهام تصدير معلقة أو قيد التشغيل.'};
Object.assign(labels,{
  chat_continuations:'موافقات إنشاء غرف المتابعة',chat_successors:'روابط غرف المتابعة',chat_reopen_delegates:'تفويض إعادة فتح محادثة',decision_policies:'إصدارات ضوابط المساحة',proration_trials:'محاكاة قيد فرق السعر وعكسه',bank_register:'تاريخ مطابقة الكشوف التجريبية',bank_claims:'حجوزات المطابقة التجريبية',payment_trials:'تجارب الدفع المعزولة',tax_drafts:'مسودات محاكاة الضريبة',billing_parties:'أطراف الفوترة',billing_grants:'تفويضات قراءة الفوترة',
  billing_party_receipts:'إيصالات أطراف الفوترة',renewals:'طلبات التجديد',usage_entries:'قيود الاستهلاك',
  quota_reservations:'حجوزات الحصص',reminder_receipts:'إيصالات إعداد التذكيرات',reminder_events:'أحداث التذكير',
  reminder_attempts:'محاولات التذكير',channel_rates:'تعرفات القنوات',channel_usage:'استهلاك القنوات',
  channel_invoices:'فواتير القنوات',settlement_references:'مراجع التسوية',channel_history:'تاريخ تكلفة القنوات',
  channel_lines:'بنود فواتير القنوات',channel_mappings:'مطابقات فواتير القنوات'
});
const treatments={preserve_financial:'حفظ مالي',preserve_evidence:'حفظ الإثباتات',review_required:'تحتاج سياسة ومراجعة'};
function render(body,data){
  const row=data.closure,summary=data.review;
  const counts=summary.treatment_counts;
  const dispositions={...treatments,legal_hold:'حجز قانوني',open:'المساحة مفتوحة',retained:'مدة الاحتفاظ سارية',awaiting_policy:'بانتظار اعتماد سياسة الإتلاف'};
  const duration=row.closed_at
    ?(row.retention_elapsed?'انتهت مدة الاحتفاظ.':'الأيام المتبقية بالتقريب لأعلى '+summary.remaining_days_ceiling)+
      ' · نهاية المدة '+new Date(row.retain_until).toLocaleString('ar-YE')
    :'تبدأ مدة الاحتفاظ عند الإغلاق.';
  body.append(h('p',{},duration),h('p',{},row.legal_hold?'الحجز القانوني مفعل.':'الحجز القانوني غير مفعل.'),
    h('p',{},'مهام التصدير النشطة '+data.inventory.active_export_jobs),
    h('h3',{},'متطلبات قبل بحث المحو'),h('ul',{},data.blockers.map(code=>h('li',{},blockers[code]||code))),
    h('p',{class:'muted'},'لا يمكن استنتاج أن البيانات قابلة للحذف من انتهاء مدة الاحتفاظ وحده.'),
    h('h3',{},'السجلات حسب المعاملة'),
    ...(data.retention_classes?[h('p',{},'مدد الفئات بالأيام · إصدار '+data.retention_classes.revision+
      ' · محادثات '+data.retention_classes.values.chat_days+' · وسائط '+data.retention_classes.values.media_days+
      ' · دعم '+data.retention_classes.values.support_days+' · صادرات جديدة '+data.retention_classes.values.export_days+
      ' · الحد الأدنى للإغلاق '+Math.max(data.retention_policy?.values.minimum_days||1,data.retention_classes.values.chat_days,
        data.retention_classes.values.media_days,data.retention_classes.values.support_days))]:[]),
    ...(data.retention_policy?[h('p',{},'الحد الأدنى للإغلاق بالأيام '+data.retention_policy.values.minimum_days+' · إصدار '+data.retention_policy.revision)]:[]),
    h('p',{},Object.entries(treatments).map(([key,label])=>label+' '+counts[key].toLocaleString('ar-YE')).join(' · ')));
  const search=field('بحث في فئات الاحتفاظ','search');
  const treatment=selectField('معاملة السجلات',[['','الكل'],...Object.entries(treatments)],'');
  const populated=h('input',{type:'checkbox'});
  const table=h('tbody',{}),status=h('p',{role:'status'});
  function filter(){
    const term=search.input.value.trim().toLowerCase();
    const filtered=data.inventory.categories.filter(item=>
      (!populated.checked||item.records>0)&&(!treatment.input.value||treatment.input.value===item.treatment)
      &&(labels[item.category]||item.category).toLowerCase().includes(term));
    table.replaceChildren(...filtered.map(item=>h('tr',{},h('td',{},labels[item.category]||item.category),
      h('td',{},item.records.toLocaleString('ar-YE')),h('td',{},treatments[item.treatment]||item.treatment),
      h('td',{},dispositions[summary.dispositions?.[item.category]]||'تحتاج مراجعة'))));
    status.textContent=filtered.length?'عدد الفئات المعروضة '+filtered.length+' · الفئات غير الفارغة في الجرد '+summary.nonempty_categories:'لا توجد فئات مطابقة.';
  }
  search.input.addEventListener('input',filter);
  treatment.input.addEventListener('change',filter);
  populated.addEventListener('change',filter);
  body.append(search.node,treatment.node,h('label',{},populated,'إخفاء الفئات الفارغة'),status,
    h('div',{style:'overflow:auto'},h('table',{},h('thead',{},h('tr',{},h('th',{},'الفئة'),h('th',{},'السجلات'),h('th',{},'المعاملة'),h('th',{},'القرار الحالي'))),table)));
  filter();
  const storage=data.inventory.registered_storage;
  if(storage)body.append(h('h3',{},'التخزين المسجل للمساحة'),h('ul',{},[['ملفات المحادثة',storage.chat_files],['مرفقات السجلات المرنة الخاصة',data.inventory.registered_metadata_attachment_bytes||0],['الوسائط العامة المسندة',storage.public_media],['ملفات التصدير المحتفظ بها',storage.audit_exports],['لقطات التقارير',storage.analytics_snapshots],['حجوزات التصدير الجارية',storage.export_reservations]].map(([label,value])=>h('li',{},label+': '+value.toLocaleString('ar-YE')+' بايت'))),h('p',{class:'muted'},'هذه أحجام من سجلات الإسناد؛ ليست قياسًا للقرص أو الملفات غير المسندة.'));
  body.append(h('h3',{},'نطاقات تحتاج تحديدًا مستقلاً'),h('ul',{},data.inventory.unknown_scopes.map(name=>h('li',{},unknown[name]||name))));
}

// Deliberate allow-list. No tenant identity, owner, record text, storage paths or secrets.
export function retentionReview(data){
  return {
    format:'eventna-retention-review-v1',as_of:data.as_of,preview_hash:data.preview_hash,
    erasure_authorized:false,legal_hold:data.closure.legal_hold,retain_until:data.closure.retain_until,
    blockers:data.blockers.map(code=>({code,label:blockers[code]||code})),
    unresolved:data.inventory.unknown_scopes.map(code=>({code,label:unknown[code]||code})),
    categories:data.inventory.categories.map(({category,records,treatment})=>({
      category,label:labels[category]||category,records,treatment,disposition:data.review.dispositions?.[category]
    }))
  };
}

export function retentionPreviewButton(tid){
  return button('معاينة بيانات الاحتفاظ والمتطلبات المتبقية',async()=>{
    const body=h('div',{}),stamp=h('p',{'aria-live':'polite'});
    const refresh=button('تحديث معاينة الاحتفاظ',()=>load(false));
    const receipt=h('button',{type:'button',class:'btn secondary',onclick:()=>load(true)},'تنزيل ملخص المراجعة');
    receipt.disabled=true;
    const dialog=modal('معاينة الاحتفاظ',h('div',{},
      h('p',{class:'notice'},'هذه معاينة للسجلات المرتبطة بالمساحة، ولا تحذف بيانات أو تعتمد المحو. لا تشمل فحص الملفات الفعلية أو النسخ الاحتياطية.'),
      h('div',{class:'actions'},refresh,receipt),
      h('p',{class:'muted'},'يشمل الملخص جميع الفئات وأعداد السجلات وموانع المحو دون أسماء الأعضاء أو تفاصيل المحتوى. لا يمثّل إذنًا بالحذف.'),
      stamp,body),true);
    const path=location.pathname;
    let previous;
    let pending=false;
    async function load(exporting=false){
      if(pending)return;
      pending=true;
      refresh.disabled=true;receipt.disabled=true;
      stamp.textContent='جارٍ جلب الجرد…';
      body.replaceChildren();
      try{
        const data=await api('/api/account/tenants/'+encodeURIComponent(tid)+'/closure/retention-preview');
        if(!dialog.open||location.pathname!==path||data.tenant_id!==tid){dialog.close();return;}
        const delta=previous?(data.preview_hash===previous?' · لم تتغير الأعداد وحالة الاحتفاظ':' · تغير الجرد أو حالة الاحتفاظ'):'';
        stamp.textContent='وقت المعاينة '+new Date(data.as_of).toLocaleString('ar-YE')+delta;
        render(body,data);
        if(exporting){
          if(previous===data.preview_hash){
            download('retention-review.json',JSON.stringify(retentionReview(data),null,2));
            stamp.textContent+=' · تم إعداد الملخص';
          }else stamp.textContent+=' · راجع التغييرات قبل تنزيل الملخص مجددًا.';
        }
        previous=data.preview_hash;
        receipt.disabled=false;
      }catch(error){
        body.replaceChildren();
        stamp.textContent=[401,403,404].includes(error.status)?'تعذر الوصول إلى الجرد. تحقق من صلاحية المالك.':'تعذر جلب المعاينة. أعد المحاولة.';
      }finally{pending=false;refresh.disabled=false;}
    }
    await load();
  },'btn secondary');
}
