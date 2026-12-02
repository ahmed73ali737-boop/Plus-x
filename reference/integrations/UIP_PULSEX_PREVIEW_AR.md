# PulseX / UIP candidate: guest status preview, without shared guest storage

Reference: issue #29; Factory governed intake https://github.com/ahmed73ali737-boop/G-Factory/pull/105.
Parent main SHA: e66369ac83e1ee17d52664147e0e874329207501.

## Ownership, actors and contracts
- PulseX owns all Guest identity, pass generation, offline outbox, scanner anti-passback, votes and visit logs.
- Intended actor: organizer-authorized service principal with event+tenant scope and per-purpose consent validation.
- Intended input: opaque guest identifier, event identifier, no phone/PII in QR, correlation id; all claims verified server-side.
- Intended output: minimal status/eligibility preview; no guest record export, personal identifiers or side effects.
- UI: existing PulseX Gate/QR/Organizer flows; no new complete screen asserted.
- Storage and migrations: unchanged; no UIP replicas of guest database.
- Notifications/events: none live in this PR; UIP not an authority on offline queue or gate outcome.
- Tests: static candidate source guard only. Actual browser scanner/offline replay, negative tenant/consent, service auth and production IAM are OPEN.

## Rollout gates
1. Keep execution SIMULATION_ONLY and externalEffectsEnabled false.
2. Add privacy-minimizing, tenant-bound authenticated read-only API only after owner approval.
3. Verify duplicate check-in, offline reconnect, QR anti-passback, credential revocation and audit events under actual PulseX runtime.
4. Re-run combined CI and independent security/UX assessment at exact commit before integration.
5. Deploy no new UIP service and do not enable payments, provider execution or guest exports from this PR.

## Reuse and rollback
Apply versioned UIP SDK/API contracts as optional adapters, never copy the PulseX identity engine to UIP. Revert this manifest, one static test script, this doc and its CI job. Existing application runtime remains unchanged.

Evidence: original uploaded archive SHA256 ac62bab6b7d12bd38578928e7f4731f20ea24f1b8200d25150c811039bccc3be; reviewed local bundle SHA256 23ce18d59e0b60b6417ce990b36d12738b518bd20da6827836896990849416c4.


## معاينة الجهاز المحلية

يدعم مسار التحقق المحلي للجهاز `GET /api/device/events/{event_id}/guests/{guest_number}/validate?view=status` عرض حالة الدخول فقط. يستعمل الجهاز اعتماده المعتاد وتُطبق قيود المناسبة ونقطة الدخول. تعيد الاستجابة الناجحة الحقل `status` بقيمة `valid` أو `invalid` بحسب سياسة الدخول. تحتفظ Plus-x بهوية الضيف وسجل البوابة. التحقق من هوية خدمة UIP والموافقة الخاصة بالغرض شرط مستقل قبل ربط أي مستهلك خارجي.

## محاكاة عقد الاستعلام دون اتصال

يمكن لاختبار محلي استدعاء `tools.uip_preview_simulation.evaluate(request, grant, observation, simulate=True)`. المحاكاة معطّلة افتراضيًا. مصدر `grant` هو المضيف المحلي بعد التحقق من هوية الخدمة وتفويض المنظّم والموافقة الحالية للضيف لغرض بعينه. تأتي `observation` من Plus-x وتحمل إصدارًا ثابتًا للحالة. لا يقبل قاموس الطلب هوية الخدمة أو الموافقة أو نتيجة البوابة.

يحتوي الطلب على `tenantId` و`eventId` و`guestRef` و`observationId` و`correlationId` و`idempotencyKey` بصيغة UUID، وعلى `purpose`. لغرض `entry_status` تُعيد المحاكاة حقل `status` حسب مخطط التحقق المحلي. ولغرض `notification_eligibility` تُعيد حقل `eligible` المنطقي من قرار Plus-x. عند غياب القرار أو الموافقة يرفض الاستعلام. يُشتق مفتاح الإعادة بواسطة `observation.key_for(purpose)` ويظل ثابتًا عند تغيّر معرّف التتبع للمحاولة. يجب أن تصدر Plus-x معرّف إصدار جديدًا لكل قرار متغير.

لتشغيل التحقق: `python -m pytest -q tests/test_uip_preview_simulation.py`. للتراجع عن تجربة محلية يكفي حذف خيار `simulate=True`. لا يستدعي التطبيق هذه الأداة ولا تضيف قاعدة بيانات أو طابورًا أو نقطة HTTP. اختبار الاعتماد الفعلي للخدمة ودورة حياة الموافقة والتوافق مع UIP الخارجي يتطلب تحققًا مستقلًا.
