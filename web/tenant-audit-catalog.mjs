// Safe event vocabulary shared by the activity screen and large-export filters.
// The server independently restricts this list and each event's allowed metadata.
const ownershipActions={create:'إنشاء طلب الاستعادة',accept:'قبول مرشح الملكية',evidence:'إقرار أدلة الاستعادة',approve:'اعتماد أدلة الاستعادة',reject:'عدم اعتماد الاستعادة',notice:'إفادة إخطار المالك',acknowledge:'إقرار المالك باستلام الإخطار',open_window:'بدء مهلة اعتراض الملكية',object:'اعتراض المالك على الاستعادة',cancel:'سحب طلب الاستعادة',expire:'انتهاء طلب الاستعادة',invalidate:'تغير شروط طلب الاستعادة',apply:'تطبيق استعادة الملكية'};
const campaignActions={create:'إنشاء حملة محلية',save:'حفظ مسودة الحملة',submit:'إرسال الحملة للمراجعة',approve:'اعتماد مادة الحملة',reject:'إعادة الحملة للتعديل',schedule:'جدولة الحملة',pause:'إيقاف عرض الحملة',resume:'استئناف عرض الحملة',revise:'فتح مراجعة جديدة للحملة',revoke:'سحب اعتماد الحملة',end:'إنهاء الحملة',archive:'أرشفة الحملة'};
const metadataRecordActions={created:'إنشاء سجل مرن',updated:'تعديل سجل مرن',assigned:'إسناد سجل مرن',commented:'تعليق على سجل مرن',archived:'أرشفة سجل مرن',transitioned:'تنفيذ إجراء على سجل مرن',proposed:'طلب اعتماد إجراء',approved:'اعتماد إجراء سجل',rejected:'رفض إجراء سجل',cancelled:'سحب إجراء سجل',expired:'انتهاء مهلة إجراء سجل',invalidated:'تغير صلاحية إجراء سجل'};
const metadataDefinitionActions={created:'إنشاء تعريف أعمال',saved:'حفظ مسودة تعريف',archived:'أرشفة تعريف أعمال',submitted:'إرسال تعريف للمراجعة',approved:'اعتماد إصدار تعريف',rejected:'رفض مسودة تعريف',withdrawn:'سحب مراجعة تعريف',schema_exported:'تصدير مخطط تعريف'};
export const tenantAuditActions=Object.freeze({
 tenant_settlement_submit:'تقديم تسوية يدوية',tenant_settlement_approve:'اعتماد قيد التسوية',tenant_settlement_decline:'رفض طلب التسوية',
 tenant_settlement_reverse:'طلب عكس تسوية',tenant_settlement_withdraw:'سحب طلب التسوية',
 metrics_local_receipt_matched:'مطابقة إيصال إحالة تنبيه محلي',
 tenant_chat_recovery_approved:'قبول استعادة الكتابة بإجماع المشاركين',tenant_chat_recovery_declined:'رفض استعادة الكتابة',
 tenant_invoice_statement_reviewed:'مراجعة حركات فاتورة مسوّاة',
 tenant_evidence_compared:'مقارنة إثبات بكشف مستقل',tenant_evidence_submitted:'تقديم إثبات مالي',tenant_evidence_approved:'قبول إثبات مالي',tenant_evidence_declined:'رفض إثبات مالي',tenant_evidence_withdrawn:'سحب إثبات مالي',tenant_evidence_void:'إلغاء إثبات لإلغاء الفاتورة',
 metrics_local_events_export:'تصدير حالات التنبيهات والإحالات المحلية',
 tenant_suspended:'تعليق المساحة',tenant_resumed:'إعادة تفعيل المساحة',tenant_created:'إنشاء المساحة',
 tenant_ownership_proposed:'ترشيح مالك جديد',tenant_ownership_accepted:'قبول نقل الملكية',tenant_ownership_cancelled:'إلغاء طلب نقل الملكية',
 tenant_invitation_created:'إنشاء دعوة',tenant_invitation_accepted:'قبول دعوة',tenant_invitation_revoked:'إبطال دعوة',tenant_member_removed:'إزالة عضوية',
 tenant_support_created:'فتح طلب دعم',tenant_support_replied:'رد على طلب دعم',tenant_support_triaged:'تحديث طلب دعم',tenant_support_rated:'تقييم طلب دعم',
 tenant_tax_review_prepared:'تجهيز نسخة مراجعة مسودة ضريبية',
 tenant_tax_credit_saved:'تسجيل حركة إشعار دائن تجريبي',
 tenant_bank_match_saved:'حفظ مطابقة بنكية تجريبية',tenant_bank_match_reversed:'عكس مطابقة بنكية تجريبية',
 tenant_bank_candidates_viewed:'معاينة بدائل المطابقة',tenant_continuation_declined:'رفض طلب متابعة محادثة',
 tenant_chat_event_continued:'إنشاء غرفة متابعة',tenant_continuation_requested:'طلب غرفة متابعة',tenant_continuation_withdrawn:'سحب طلب المتابعة',
 tenant_decision_policy_saved:'تحديث ضوابط المساحة',metrics_local_event_reviewed:'مراجعة تنبيه التحليلات', tenant_payment_statement_compared:'مقارنة كشف دفع تجريبي',tenant_payment_trial_saved:'حفظ تجربة دفع معزولة',tenant_tax_draft_saved:'حفظ محاكاة الضريبة',tenant_service_settings_updated:'تحديث إعدادات الخدمات',tenant_faq_save:'حفظ مسودة الأسئلة الشائعة',tenant_faq_publish:'نشر الأسئلة الشائعة',
 tenant_closure_extend:'تمديد الاحتفاظ بعد الإغلاق',tenant_closure_close:'إغلاق المساحة مع الاحتفاظ',tenant_closure_reopen:'إعادة فتح المساحة',tenant_closure_hold:'تحديث الحجز القانوني',
 tenant_event_channel_policy_saved:'حفظ سياسة إشعارات الأحداث',tenant_channel_cost_rate:'تسجيل سعر قناة',tenant_channel_cost_usage:'تسجيل استخدام قناة',tenant_channel_cost_correction:'تصحيح تكلفة قناة',tenant_channel_cost_invoice:'تسجيل فاتورة قناة',tenant_channel_cost_mapping:'مطابقة استخدام القناة',
 tenant_proration_review_prepared:'تجهيز كشف محاكاة الفرق',tenant_proration_review_compared:'مقارنة كشف محاكاة الفرق',
 tenant_proration_trial_saved:'حفظ قيد فرق تجريبي',tenant_proration_trial_reversed:'عكس قيد فرق تجريبي',
 tenant_proration_preview_saved:'حفظ معاينة تغيير الباقة',tenant_plan_change_scheduled:'جدولة تغيير الباقة',tenant_billing_party_saved:'تحديث الطرف المشترك',
 tenant_billing_view_granted:'منح تفويض قراءة الفوترة',tenant_billing_view_revoked:'سحب تفويض قراءة الفوترة',tenant_billing_delegated_read:'قراءة الفوترة بتفويض',
 tenant_subscription_reminders_updated:'تحديث تذكيرات الاشتراك',tenant_subscription_cancellation_scheduled:'جدولة إلغاء الاشتراك',tenant_subscription_cancellation_withdrawn:'سحب جدولة الإلغاء',tenant_subscription_cancel_effective:'سريان إلغاء الاشتراك',
 unsubscribed_access_transitioned:'اعتماد انتقال سياسة الإتاحة',tenant_media_adopted:'إقرار تسجيل وسيط من المسودة',tenant_media_registered:'تسجيل وسائط للمساحة',tenant_media_linked:'ربط وسائط بصفحة',
 tenant_export_cleanup_completed:'اكتمال تنظيف تصدير منتهي الصلاحية',
 metrics_alert_delivery_requested:'طلب تسليم مرجع تنبيه',
 metrics_snapshot_created:'حفظ لقطة تقرير مجمّع',metrics_snapshot_export:'تصدير لقطة تقرير محفوظة',metrics_snapshot_deleted:'حذف لقطة تقرير محفوظة',
 metrics_local_rule_created:'إنشاء قاعدة تنبيه محلية',metrics_local_rule_updated:'تحديث قاعدة تنبيه محلية',metrics_local_rule_deleted:'حذف قاعدة تنبيه محلية',metrics_local_rule_evaluated:'تقييم قاعدة تنبيه محلية',
 metrics_local_schedule_changed:'تحديث موافقة جدولة التنبيه',metrics_local_schedule_evaluated:'تقييم تنبيه مجدول محليًا',metrics_local_schedule_stopped:'إيقاف جدولة تنبيه محلي',
 ...Object.fromEntries(Object.entries(ownershipActions).map(([key,label])=>['tenant_owner_recovery_'+key,label])),
 ...Object.fromEntries(Object.entries(campaignActions).map(([key,label])=>['ad_campaign_'+key,label])),
 ...Object.fromEntries(Object.entries(metadataRecordActions).map(([key,label])=>['metadata_record_'+key,label])),
 ...Object.fromEntries(Object.entries(metadataDefinitionActions).map(([key,label])=>['metadata_definition_'+key,label])),
});
