# متابعة التجديد واستئناف الدفعات

يعيد `GET /api/account/tenants/{tenant_id}/renewals` لمالك المساحة وقت الخادم `observed_at` وحقل `progress` لكل أمر. تُستخدم لقطة الخادم لتحديد فتح معاينة تغيير الباقة وإظهار زر تطبيق التجديد المستحق. اضغط «تحديث حالة التجديد» بعد حلول الموعد أو بعد تشغيل العامل. يعيد الخادم التحقق من التفويض والفترة عند التنفيذ.

يعني `due` بلوغ موعد أمر ما زال مجدولًا. لا يضمن اجتياز التحقق من الملكية أو سداد الفاتورة. قيمة `attempts_remaining` فارغة عند غياب موافقة العامل أو انتهاء الطلب. تُحسب المحاولات الخمس لكل دورة على حدة. يحصي `issued_cycles` دورات السلسلة المفوترة و`skipped_cycles` الفترات المنتهية المتجاوزة. تعني `completed_without_invoice` أن السلسلة بأكملها انتهت بالتجاوز ولم تصدر عنها فاتورة. لا تغيّر هذه القراءة سياسة التأخر أو الرصيد.

## التشغيل المحدود

في بيئة اختبار معزولة أعدّ DATABASE_URL وشغّل المعاينة أولًا.

```sh
python tools/tenant_renewal_worker.py --pages 3 --limit 25
python tools/tenant_renewal_worker.py --pages 3 --limit 25 --cancellations
```

- كل تشغيل يعالج صفحة واحدة افتراضيًا، وبحد أقصى عشر صفحات من مئة صف. لا تتداخل مؤشرات التجديد والإلغاء. عند اعتماد التنفيذ أضف `--execute` صراحة. لا يثبّت الأمر مؤقتًا دائمًا.
- احفظ `next_after` لكل طابور ونمط مستقل، ومرّر قيمته إلى `--after` لاستئناف المسح نفسه. ابدأ التنفيذ من البداية بعد المعاينة. تعني `scan_complete` نهاية المسح فقط. افحص `errors` والنتائج حتى لو انتهى المسح. يحافظ تعطل قراءة صفحة على مؤشر بدايتها ويخرج بفشل. يشير المؤشر الفارغ إلى البدء من أول صف.
- تُعزل أخطاء الصفوف ضمن معاملاتها ويستمر فحص بقية الصفوف. عند تعذّر تأكيد الحفظ راجع حالة الاشتراك والإيصالات قبل محاولة جديدة. ابدأ دورة الفحص التالية من البداية لتشمل الصفوف السابقة المتعثرة والأوامر الجديدة. لا تتجاوز حد المحاولات، ولا تعامل المعاينة كأثر مالي.
- يحتاج النشر إلى تطبيق الترحيل 068 قبل تشغيل النسخة. عند التراجع أوقف الكتابة لغرف الفعاليات أولًا. لا تشغّل تطبيقًا أقدم يقرأ الغرف دون فحص ربطها بالفعالية على بيانات تتضمن هذه الغرف. احتفظ بالربط والسجل إلى حين تطبيق إصدار متوافق.

## إعادة التحقق

اضبط PYTHONPATH على `.:tests` في لينكس واستخدم قاعدة اختبار مخصصة عبر PX_BILLING_TEST_DATABASE_URL وPX_SUPPORT_TEST_DATABASE_URL. تنشئ الاختبارات مخططات مؤقتة مستقلة. يوضح ملف [نتائج القبول](../../qa/schedule-recovery/acceptance.json) أسماء الحالات وبيئاتها. تتطلب بروفة الاستعادة خادمًا اختباريًا مستقلًا وأداتي pg_dump وpg_restore.

```sh
python -m pytest -q tests/test_schedule_recovery.py tests/test_event_chat_rooms.py tests/test_certificate_storage_inventory.py tests/test_tenant_renewal.py tests/test_recurring_renewal.py tests/test_subscription_cancellation.py tests/test_scheduled_plan_change.py
python tests/browser_scheduled_plan_change.py
python tests/browser_event_chat_rooms.py
python tests/browser_certificate_storage.py
python tests/browser_analytics_history.py
node tests/metrics_dashboard_contract.mjs
python tools/generate_openapi.py --check
```
