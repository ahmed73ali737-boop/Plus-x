# جهوزية Plus-x — جرد 5 ديسمبر، تحديث المصدر 10 ديسمبر 2026

هذا جرد تنفيذ للمصدر، وليس شهادة قبول إنتاجي. مصدر الحساب هو `ops/plusx-readiness.json` ويمكن إعادة حسابه بـ `python tools/readiness_report.py`. وجود مرجع اختبار يعني أن المعيار قابل للتحقق، ولا يعني أن الأداة شغلت الاختبار. نتائج تشغيل المرشح تُرفق في سجل التسليم.

## النسبة وحدودها

50 معيارًا منفذًا من 62 معيار مصدر = **80.6%**. المتبقي 12 معيارًا = **19.4%**. جميع المعايير متساوية الوزن؛ الجزئي لا يُحسب مكتملًا. هذه نسبة هذه القائمة المعلنة فقط؛ ليست قياسًا لكل وظائف السوق أو جودة النظام أو اكتمال الإنتاج. هناك 11 بند قبول تشغيلي غير مثبت، وخيار WebSocket منفصل عن المقام.

## هل يصلح للتجربة؟

نعم لتجربة داخلية مضبوطة ببيانات اصطناعية بعد نجاح اختبارات المرشح، لا لإطلاق إنتاجي معتمد. جهز قاعدة منفصلة بأحدث الترحيلات، حساب إدارة ومالكين ومساحتين، ثم أسند الموارد من شاشة الملكية واختبر منع الوصول المتقاطع. اختر باقات مجانية أو مصالحة اختبارية؛ استخدم قناة اختبار ومرفقات خاصة. شغّل مهام التصدير والتصعيد المحدودة بوضوح وراقب نتائجها. لا تستخدم بيانات إنتاج أو تحصيلًا أو إرسالًا فعليًا ضمن هذا القبول الداخلي.

## ما أُغلق في هذه الدفعة

فترة سماح 0–365 يومًا وسياسة وصول عند انتظار التسوية من دليل الباقات، محفوظتان بإصدار منشور ثابت. يحتفظ العقد بسياسته عند تعديل المسودة. لا تمنح الفاتورة المعلقة مزايا الباقة المستهدفة. يسمح العقد السابق فقط إذا كانت سياسته توافق، ضمن موعده الأصلي وبالحصص الأضيق. التجديد المتتابع لا يمدد الموعد ولا ينشئ سلسلة صلاحيات. التسوية تفحص الحصص مجددًا؛ البديل المستقبلي المسدد مبكرًا يحفظ الوصول السابق حتى بدء البديل أو انتهاء السابق. الإلغاء وتعليق المستأجر يوقفان الوصول. اللوحة والفوترة والاختيار العام تعرض مصدر الوصول وحدوده.

أضيف مسار أحداث الدعم والاشتراكات إلى القنوات بسياسات وقوالب وموافقة من الواجهة، وصندوق معاملات وإرسال مؤكد، وإيصالات قبول ومتابعة تسليم صريحة عبرrelay v2. السجل مستقل عن الشات، والقراءة والإرسال يعيدان التحقق من التفويض والأجيال. [دليل التهيئة والعقد وحدود التشغيل](TENANT_EVENT_CHANNELS_AR.md).

أضيفت مصالحة تكلفة القنوات: أسعار بإصدارات ووحدات مرتبطة بمحاولات مقبولة، وفواتير ثابتة بمعاينة وتأكيد ومنع تكرار، ومقارنة حالية للفروق والمطالبات المكررة وتصحيحات مدققة. الإدخالات أدلة المشغل وليست إثبات تحصيل أو إقفالًا محاسبيًا. [الرحلة والحدود](TENANT_CHANNEL_COSTS_AR.md).

## المتبقي في المصدر

| المعيار | التنفيذ المطلوب للإغلاق |
|---|---|
| سياق الهوية والحساب بين المستأجرين | تحديد تفضيل المساحة النشطة دون تحويله إلى تفويض، وسياسات هوية وموافقة الضيف المشتركة؛ المحافظة على استقلال كلمة المرور والجلسات العالمية. |
| الرصيد والاحتساب النسبي | نُفذت محاكاة محفوظة بإعداد إصدار الخطة، دون أثر مالي. يبقى دفتر الرصيد والتطبيق المالي والتسويات والعكس واعتماد سياسة الرصيد؛ التغيير التنفيذي بالسعر الكامل. |
| حصص الاستهلاك التفصيلية | حصص رسائل وتخزين وتصدير مع سجل استخدام وحجز وقياس ذري وفترة تسوية، فوق حصص الموارد الثلاث الحالية. |
| الدفع الخارجي وأحداثه والاسترداد | تنفيذ محول checkout وأحداث موقعة ومنع تكرار ودفتر استرداد ومصالحة مزود؛ إعدادات المزود الحالية مسودة فقط. |
| الإتلاف النهائي بعد الاحتفاظ | سياسة معتمدة تشمل المرفقات والضيوف والمهام والسجلات المالية والنسخ الاحتياطية، معاينة وحجز قانوني وإيصالات إتلاف دون حذف افتراضي. |
| جدولة الحملات الإعلانية واعتمادها | دورة مسودة واعتماد وجدولة واستهداف مقيد بالمستأجر وقياس؛ المحتوى الإعلاني الأساسي لا يغطي هذه الدورة. |
| التحليلات التاريخية والتنبيهات التشغيلية | لقطات وتجميعات زمنية ومقارنة وفلاتر وتنبيهات بحدود قابلة للتهيئة؛ اللوحة الحالية لحظية. |
| الشروط والخصوصية والموافقات بإصدارات | محتوى معتمد لكل قناة، نسخ مؤرخة وإثبات موافقة يربط الزائر/المستأجر بالإصدار؛ الواجهات والمحتوى الحالي لا يثبتان هذه الرحلة كاملة. |
| استرداد ملكية مستأجر فقد مالكه | إثبات أهلية مستقل وموافقة وتدقيق وإشعار وفترة اعتراض؛ استعادة كلمة مرور الحساب لا تنقل ملكية المستأجر. |
| سياسة الإشراف على المحادثات | إبلاغ ومراجعة مخولة وموافقة وسياسة إخفاء واستئناف وتدقيق دون منح المدير قراءة عامة للرسائل الخاصة. |
| سياسة الاستخدام دون اشتراك | تحويل وضع التوافق الحالي غير المقيد إلى سياسة منشورة قابلة للتهيئة مع معاينة الأثر وخطة نقل وإشعار؛ لا قطع تلقائي للموارد القديمة. |
| سياسة الضريبة والفاتورة النظامية | تعريف الولاية الضريبية والإعفاء والتقريب والرقم النظامي والنسخة القانونية والإشعار الدائن بإصدارات واختبارات؛ الفاتورة الحالية سجل اشتراك وليست اعتمادًا ضريبيًا. |

## القبول التشغيلي المتبقي

هذه البنود مستقلة عن نسبة المصدر ولا تُغلق بمجرد وجود شاشة إعدادات.

| البند | دليل القبول المطلوب |
|---|---|
| نشر النسخة على VPS | صورة ومصدر معلوم، إعدادات الهدف، ترحيل وفحص صحة وتراجع؛ نسخة العمل التي تحققت سابقًا أقدم منGitHub. |
| إسناد بيانات الإنتاج وتفعيل العزل | اختيار كل مورد من واجهة خريطة الملكية، نسخة احتياطية وبروفة واستعادة ثم تطبيق على الهدف؛ لا افتراض للملكية. |
| قبول مزود الدفع | حساب تاجر وبيئة اختبار ومفاتيح محفوظة خارج الواجهة وأحداث واسترداد ومصالحة مثبتة. |
| قبول relay ومزود القنوات | تهيئة الأسرار والقوالب والموافقة وإثبات وصول وإيصال من مزود فعلي. |
| قبول الأجهزة الفعلية | كاميرا وطابعة وماسح وهواتف وبوابات وشبكة قاعة، فقدان اتصال وإبطال اعتماد ومطابقة الحركة. |
| تشغيل العمال ومراقبتهم | جدولة عوامل التجديد والتصدير والتصعيد المحدودة على الهدف، منع التداخل ومراقبة الفشل والسعة؛ لا عامل دائم أُنشئ. |
| قبول حجم التصدير التشغيلي | حجم ممثل وقياس ذاكرة وزمن ومساحة على الهدف؛ اختبار أكثرمن16MiB ليس إثبات10GiB. |
| قبول النسخ والاستعادة على الهدف | نسخ دورية وصلاحيات مفاتيح وتشفير وRPO/RTO وPITR عند الحاجة واستعادة مثبتة على البيئة المستهدفة. |
| توقيع التطبيق وتثبيته | توقيع وإصدار موثوق وتثبيت وترقية وعتاد فعلي؛ Android preview ليس توزيعًا إنتاجيًا. |
| المحتوى الحقيقي المعتمد | تعبئة FAQ والشروط والخصوصية وسياسات الاحتفاظ والضريبة والدعم من الشاشات ومراجعتها. |
| المراقبة والقبول الميداني | مقاييس وتنبيهات وأهداف سعة وزمن خدمة، تجربة قاعة ومطابقة وتقارير قبول. |

## المعايير المنفذة ومراجعها

| المعيار | مراجع الشيفرة والاختبارات |
|---|---|
| الحساب والدخول وتغيير كلمة المرور | [app/application/account_service.py](../app/application/account_service.py)، [tests/test_account_settings_regressions.py](../tests/test_account_settings_regressions.py) |
| طلبات الحساب والموافقة والإعداد الأول | [tests/test_account_approval.py](../tests/test_account_approval.py)، [tests/browser_account_approval.py](../tests/browser_account_approval.py) |
| الاستعادة المساعدة ودعوات التفعيل | [tests/test_phone_account_journey.py](../tests/test_phone_account_journey.py)، [tests/browser_phone_accounts.py](../tests/browser_phone_accounts.py) |
| إبطال الجلسات وحمايتها | [tests/test_session_revocation.py](../tests/test_session_revocation.py)، [tests/session_ui_contract.mjs](../tests/session_ui_contract.mjs) |
| تفضيلات الحساب والواجهة | [tests/test_account_preferences_notifications.py](../tests/test_account_preferences_notifications.py)، [tests/browser_account_settings.py](../tests/browser_account_settings.py) |
| إنشاء المستأجر وعضويات الحساب | [app/application/tenants.py](../app/application/tenants.py)، [tests/test_tenants.py](../tests/test_tenants.py) |
| الدعوة والقبول والإبطال وإزالة العضو | [tests/test_tenants.py](../tests/test_tenants.py)، [tests/browser_tenants.py](../tests/browser_tenants.py) |
| نقل ملكية المستأجر مع أجيال العضوية | [tests/test_tenant_ownership.py](../tests/test_tenant_ownership.py)، [tests/browser_tenant_ownership.py](../tests/browser_tenant_ownership.py) |
| واجهة خريطة ملكية الموارد ومعاينتها | [app/application/tenant_ownership_setup.py](../app/application/tenant_ownership_setup.py)، [tests/test_tenant_ownership_setup.py](../tests/test_tenant_ownership_setup.py) |
| ترحيل الملكية الذري والبصمة والحصص | [tests/test_tenant_ownership_plan.py](../tests/test_tenant_ownership_plan.py)، [tests/test_tenant_operational_flows.py](../tests/test_tenant_operational_flows.py) |
| تفويض الموارد والعلاقات بعد تفعيل الخريطة | [tests/test_resource_ownership.py](../tests/test_resource_ownership.py)، [tests/test_organization_scope.py](../tests/test_organization_scope.py) |
| ملف الضيف الخاص بتسجيل الفعالية | [tests/test_guest_profile_isolation.py](../tests/test_guest_profile_isolation.py)، [tests/test_guest_profile_http.py](../tests/test_guest_profile_http.py) |
| ربط الأجهزة بالمستأجر وعزل الاعتماد | [tests/test_public_device_tenant_scope.py](../tests/test_public_device_tenant_scope.py)، [tests/test_device_admission_scope.py](../tests/test_device_admission_scope.py) |
| تشخيص الأجهزة وتدوير الاعتماد ومحضر المشغل | [tests/test_device_acceptance.py](../tests/test_device_acceptance.py)، [tests/test_device_acceptance_http.py](../tests/test_device_acceptance_http.py) |
| إدارة الجهات والفعاليات والمسودة والنشر | [app/application/site_admin.py](../app/application/site_admin.py)، [tests/test_domain_site_admin.py](../tests/test_domain_site_admin.py) |
| الأسئلة والاستبيان والتصويت والتقييم | [tests/browser_question_roundtrip.py](../tests/browser_question_roundtrip.py)، [tests/test_public_quiz_privacy.py](../tests/test_public_quiz_privacy.py) |
| الدعوات وRSVP وQR والدخول ومنع التكرار | [tests/test_invitations.py](../tests/test_invitations.py)، [tests/postgres_invitations_acceptance.py](../tests/postgres_invitations_acceptance.py) |
| الشهادات والقوالب والإصدار والتحقق والإبطال | [app/application/certificate_service.py](../app/application/certificate_service.py)، [tests/browser_certificates.py](../tests/browser_certificates.py) |
| مسودات الباقات والإصدارات المنشورة الثابتة | [app/application/plan_catalog.py](../app/application/plan_catalog.py)، [tests/test_commercial_plan_catalog.py](../tests/test_commercial_plan_catalog.py) |
| عرض الباقات العام وتأكيد المالك | [tests/browser_public_plans.py](../tests/browser_public_plans.py)، [web/tenant-renewal.mjs](../web/tenant-renewal.mjs) |
| عقد الاشتراك وتغيير الباقة بالسعر الكامل | [app/application/tenant_billing.py](../app/application/tenant_billing.py)، [tests/test_tenant_billing.py](../tests/test_tenant_billing.py) |
| الإلغاء الفوري أو بنهاية الفترة مع السحب قبل الموعد دون حذف البيانات | [tests/test_tenant_billing.py](../tests/test_tenant_billing.py)، [tests/test_tenant_features.py](../tests/test_tenant_features.py) |
| التجديد المتكرر المحدود بموافقة صريحة | [app/domain/recurring_renewal.py](../app/domain/recurring_renewal.py)، [tests/test_recurring_renewal.py](../tests/test_recurring_renewal.py)، [tools/tenant_renewal_worker.py](../tools/tenant_renewal_worker.py) |
| نية تجديد واحدة وتطبيق صريح عند الاستحقاق | [app/application/tenant_renewal.py](../app/application/tenant_renewal.py)، [tests/test_tenant_renewal.py](../tests/test_tenant_renewal.py) |
| السماح الديناميكي المثبت في الباقة والعقد | [tests/test_subscription_access_policy.py](../tests/test_subscription_access_policy.py)، [tests/browser_subscription_access.py](../tests/browser_subscription_access.py) |
| استمرار العقد السابق المقيد أثناء البديل | [app/domain/tenant_billing.py](../app/domain/tenant_billing.py)، [tests/test_subscription_access_policy.py](../tests/test_subscription_access_policy.py) |
| حجز حصص الأعضاء والمواقع والأجهزة وميزات الباقة | [tests/test_tenant_billing.py](../tests/test_tenant_billing.py)، [tests/test_tenant_features.py](../tests/test_tenant_features.py) |
| الفواتير والمصالحة اليدوية وإعادة المحاولة | [app/application/tenant_billing.py](../app/application/tenant_billing.py)، [tests/test_tenant_billing.py](../tests/test_tenant_billing.py) |
| الطلبات والشكاوى والمقترحات ورسائلها | [app/application/tenant_support.py](../app/application/tenant_support.py)، [tests/test_tenant_support.py](../tests/test_tenant_support.py) |
| الإسناد والأولوية والحالة والمواعيد | [tests/test_tenant_support.py](../tests/test_tenant_support.py)، [tests/browser_tenant_support.py](../tests/browser_tenant_support.py) |
| تقويم الخدمة والفترات والاستثناءات والمعاينة | [tests/test_tenant_support_policy.py](../tests/test_tenant_support_policy.py)، [tests/browser_tenant_workflows.py](../tests/browser_tenant_workflows.py) |
| التصعيد الآلي الاختياري وإيصالات التنفيذ | [tests/test_tenant_support_automation.py](../tests/test_tenant_support_automation.py)، [tests/browser_tenant_support_automation.py](../tests/browser_tenant_support_automation.py) |
| تقييم التذكرة المغلقة من مقدم الطلب | [app/application/tenant_support.py](../app/application/tenant_support.py)، [tests/test_tenant_support.py](../tests/test_tenant_support.py) |
| إدارة الأسئلة الشائعة والمسودة والنشر والجمهور | [app/application/tenant_faq.py](../app/application/tenant_faq.py)، [tests/test_tenant_faq.py](../tests/test_tenant_faq.py) |
| الغرف الخاصة والرسائل والترتيب وإيصالات القراءة | [tests/test_tenant_chat.py](../tests/test_tenant_chat.py)، [tests/browser_tenant_communications.py](../tests/browser_tenant_communications.py) |
| المرفقات الخاصة والبحث الحرفي | [tests/test_tenant_chat_files.py](../tests/test_tenant_chat_files.py)، [tests/browser_tenant_operations.py](../tests/browser_tenant_operations.py) |
| تهيئة القنوات وموافقة المستلم وعنوانه الموثق | [tests/test_tenant_channel_operations.py](../tests/test_tenant_channel_operations.py)، [web/tenant-channel-operations.mjs](../web/tenant-channel-operations.mjs) |
| صندوق الإرسال والحجز والمحاولات وعقد relay | [app/application/tenant_channel_operations.py](../app/application/tenant_channel_operations.py)، [tests/test_tenant_channel_operations.py](../tests/test_tenant_channel_operations.py) |
| إرسال أحداث الدعم والاشتراك ومتابعة إيصالات التسليم | [tests/test_tenant_event_channels.py](../tests/test_tenant_event_channels.py)، [tests/browser_tenant_event_channels.py](../tests/browser_tenant_event_channels.py) |
| مصالحة تكلفة القنوات وإصدارات الأسعار وتصحيحات الاستخدام | [tests/test_tenant_channel_costs.py](../tests/test_tenant_channel_costs.py)، [tests/browser_tenant_channel_costs.py](../tests/browser_tenant_channel_costs.py) |
| الإشعارات الداخلية والتفضيلات وعلامات القراءة | [tests/test_tenant_notifications.py](../tests/test_tenant_notifications.py)، [web/tenant-notifications.mjs](../web/tenant-notifications.mjs) |
| التدقيق المقيد بالمستأجر والفلاتر | [tests/test_tenant_audit.py](../tests/test_tenant_audit.py)، [app/application/tenant_audit.py](../app/application/tenant_audit.py) |
| مهام التصدير الخاص والإلغاء والتنزيل والتنظيف | [tests/test_tenant_audit_exports_async.py](../tests/test_tenant_audit_exports_async.py)، [tests/browser_tenant_operations.py](../tests/browser_tenant_operations.py) |
| التعليق والإغلاق وإعادة الفتح | [tests/test_tenant_closure.py](../tests/test_tenant_closure.py)، [tests/test_tenant_lifecycle.py](../tests/test_tenant_lifecycle.py) |
| مدة الاحتفاظ والحجز القانوني دون إتلاف | [app/application/tenant_closure.py](../app/application/tenant_closure.py)، [tests/test_tenant_service_settings.py](../tests/test_tenant_service_settings.py) |
| لوحة المستأجر بمؤشرات حالية | [tests/test_tenant_overview.py](../tests/test_tenant_overview.py)، [tests/browser_tenant_overview.py](../tests/browser_tenant_overview.py) |
| دليل المستأجرين والبحث والتصفح الإداري | [tests/test_tenant_overview.py](../tests/test_tenant_overview.py)، [web/tenant-directory.mjs](../web/tenant-directory.mjs) |
| PWA والطابور دون شبكة وإعادة الإقرار | [tests/browser_offline_indexeddb.py](../tests/browser_offline_indexeddb.py)، [tests/browser_offline_recovery.py](../tests/browser_offline_recovery.py) |
| المساعدة العربية والرحلات السياقية | [tests/test_uhef_help.py](../tests/test_uhef_help.py)، [tests/browser_uhef_help.py](../tests/browser_uhef_help.py) |
| ترحيلات المصدر وبروفة الترقية والاستعادة | [app/core/migrations.py](../app/core/migrations.py)، [tests/postgres_upgrade_rehearsal.py](../tests/postgres_upgrade_rehearsal.py) |

## الإعدادات والقيود

العملة والأسعار والحدود والسماح وسياسة انتظار التسوية تُضبط من دليل الباقات؛ الاشتراك بإصدار منشور. خريطة الملكية وإعدادات القنوات والاحتفاظ والدعم والتجديد الصريح تضبط من شاشاتها الحالية. التحصيل الآلي والاحتساب النسبي وحصص الاستهلاك لا يصبحان منفذين بإضافة حقول إعداد فقط؛ يحتاج كل منها تنفيذًا ومعاملات واختبارات قبول كما في الجدول. أسرار المزود تبقى خارج الشاشات العامة؛ الواجهة تستخدم مراجع إعداد مخولة.

WebSocket تحسين اختياري؛ المحادثة الحالية تعمل بتحديث HTTP وإعادة الاتصال. لا يُحسب غيابه فشلًا للرحلة الحالية.

## نطاق الجرد والاستثناءات

يشمل جرد المستأجرين والرحلات الأساسية المذكورة في سجل توسعة المنصة، ويضيف صراحة استرداد المالك والإشراف وتكلفة القنوات وسياسة غير المشترك والضرائب. سجل 2 ديسمبر التاريخي ليس مقامًا إضافيًا: قبول التقنيات المساعدة واللغات والصوت وبروفات المناوبات وتعدد الأجهزة والقاعات يبقى ضمن القبول الميداني، وليس مثبتًا بهذه القائمة. الميزات السوقية غير المحددة والتكاملات الجديدة غير مسجلة كمنجزة. النسبة تتغير عند إضافة متطلبات مثبتة؛ لا تعني 80.6% من كل نظام ممكن.

الأداة تحسب اكتمال القائمة المصرح به في `declared_checklist_complete`، ولا تُصدر إثبات إنتاج مهما كانت القيم المدخلة. `production_verified` يبقى false لأن التحقق التشغيلي يحتاج دليلًا مستقلًا.

عند وجود عقدين مفعّلين (وصول سابق جارٍ وعقد قادم)، يُرفض استبدال العقد القادم قبل بدايته كي لا يُفقد أي حق؛ أعد التغيير بعد بداية الفترة. هذا قيد موثق، وليس دفتر رصيد متعدد الفترات.

أُغلقت ملاحظة نص الفاتورة الملغاة: تعرض الواجهة الآن أنها ملغاة ولا يلزم تسويتها، دون عبارة انتظار التسوية. يثبت اختبار المتصفح ذلك بعد استبدال اشتراك معلق؛ ويستمر الخادم في رفض تسوية الفاتورة الملغاة.

إصلاح قبول الأجهزة: أثناء تحميل تشخيص الطرفية المختارة تُزال حقول المحضر السابق مؤقتًا، لمنع ضياع الملاحظات أو تحرير سجل غير مطابق للاختيار. يتحقق اختبار المتصفح من ذلك بتأخير الرد عمدًا ثم قراءة المحضر المحفوظ من الخادم.

## جرد S0 للخطط والاشتراكات — اللقطة السابقة في 10 ديسمبر

أُضيف [سجل استكمال S0](s0/SUBSCRIPTION_S0_WORKLOG_AR.md) و[Excel تفصيلي](s0/PLUSX_SUBSCRIPTIONS_S0_20261210.xlsx) على المصدر8812f92. يفصل حالة التنفيذ المحدودة عن أدلة الاختبار التاريخية وعن قبول الرحلات الموسعة الجديد. لا تتغير نسبة49/62 بهذا الجرد؛ S0 وMVP وProduction لم تُثبت بهذه الوثائق.


تحديث10ديسمبر: أضيف عامل محدود بموافقة مستقلة لتجديد واحد، ومعاينة تغيير بالسعر الكامل وضبط مدخلات مراجع الفوترة. لا تُغلق بذلك معايير التجديد الدوري أوالاحتساب النسبي أوحصص الاستهلاك. تبقى49/62؛ راجعسجلS0 وExcel المرتبطين أعلاه للأدلة المحلية وحدودها.

## تحديث المصدر الحالي — التجديد المحدود والسجل والمحاكاة

أُغلق معيار التجديد المتكرر ضمن نطاق محدود صريح: موافقة مالك مستقلة قابلة للإلغاء، من 2 إلى 24 دورة، سقف مبلغ بوحدات العملة الصغرى وإصدار خطة ثابت، وسياسة رفض الفترات المنتهية أو تجاوزها. يحفظ الاشتراك مرجع الدورة الأصلي وفهرسها ودورتها في UTC؛ يستمر المرجع عبر سلسلة جديدة وتغيير الخطة دون انجراف نهاية الشهر. تمنع الفاتورة المعلقة تقدم السلسلة حتى التسوية اليدوية، وتبطل التغييرات الخارجية غير المتوافقة التفويض. العامل المحدود قابل للاستئناف؛ تشغيله المستمر على مضيف ومراقبته يبقيان قبولًا تشغيليًا منفصلًا. مراجع التنفيذ والاختبارات أعلاه لا تستبدل نتيجة قبول المرشح المجمّع.

سجل الفوترة يعرض صفحات فعلية بمؤشر إيصال وحد أقصى 100، مع فحص ملكية المستأجر على الخادم. يحافظ على لقطات الإيصالات الأصلية ويعرض حالة الفاتورة الحالية منفصلة؛ لا يخترع تواريخ تاريخية. المراجع: [اختبارات السجل](../tests/test_tenant_billing_history.py) و[واجهة السجل](../web/tenant-billing-history.mjs).

الاحتساب النسبي جزئي: إعدادات محاكاة ثابتة بإصدار الخطة، معطلة افتراضيًا، وأساس ثوان أو أيام UTC كاملة وتقريب لكل مكون. تُحفظ المدخلات والنتيجة بإيصال دون إنشاء فاتورة أو رصيد أو تغيير الاشتراك؛ ترفض اختلاف العملة أو دورة السعر. يبقى دفتر الرصيد والتطبيق المالي والتسويات والعكس. المراجع: [اختبارات المحاكاة](../tests/test_proration_preview.py) و[اختبار المتصفح](../tests/browser_proration_preview.py).

الحساب الحالي من ملف الجرد هو 50/62 = 80.6%، وزنه متساوٍ والجزئي غير مكتمل. الأرقام 49/62 ونتائج الدفعات السابقة أعلاه تاريخية. تبقى S0 وMVP وProduction بحالة `not_verified`؛ ثُبتت نتائج المرشح ومرجع المصدر في سجل S0 وملفات `qa/s0-subscriptions-20261210/`، وحُدث Excel؛ لا تنسب نتائج اللقطة السابقة إلى التغييرات الجديدة.

## الإلغاء بنهاية الفترة — الدفعة اللاحقة

أضيف اختيار صريح من شاشة الاشتراك للإلغاء عند نهاية الفترة الحالية، وسحبه من المالك الحالي قبل الموعد. يحفظ العقد الموعد عبر نقل الملكية وتعطيل حساب الطالب، ويقطع الوصول عند الحد حتى لو تأخر العامل، دون حذف بيانات أو رد مالي. يلغى تفويض التجديد السابق، ولا يعيده سحب الإلغاء. العامل المحدود يدعم `--cancellations` بمعاينة افتراضية واستئناف ومنع تكرار؛ تشغيله الدائم يبقى قبولًا مستقلًا. لا يرفع ذلك مقام الجرد أو نسبة 50/62، لأن معيار الإلغاء كان منفذًا ضمن نطاقه الفوري؛ هذه توسعة مثبتة النطاق. راجع [العقد والاختبارات](S0_PERIOD_END_CANCELLATION_AR.md) وسجل S0 للقبول المجمع.
