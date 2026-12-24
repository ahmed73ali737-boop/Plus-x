# سجل تدقيق وتخفيف ثغرة Pillow المؤقتة (`CVE-2026-137940`) — 2026-12-24

## 1. السبب المثبت
أبلغت بوابة `Audit Python dependencies` (`pip_audit --strict --no-deps --disable-pip --require-hashes`) في سير العمل `.github/workflows/pulsex-ci.yml` عن استشارة واحدة فقط من أصل 61 حزمة مقفلة:

- **الحزمة والإصدار المقفل**: `pillow==13.0.0` (وهو أحدث إصدار منشور على PyPI حتى 2026-12-24).
- **معرّف الاستشارة**: `CVE-2026-137940` / `GHSA-rr9w-vmjp-9cg9` (الخطورة: `medium`).
- **نطاق التأثر**: `<= 13.0.0`، ولا يوجد إصدار مصحح من المصدر بعد (`first_patched_version: null` و`fix_versions: []`).
- **الآلية التقنية للثغرة**: طفح قسمة/باقي أعداد صحيحة (`INT32_MIN / -1` أو `INT32_MIN % -1`) داخل وحدة `PIL.ImageMath` (`DIV_I` / `MOD_I`) عند معالجة صور من النمط `I` (مثل ملفات `TIFF` مصنوعة بـ `SampleFormat=2` و`BitsPerSample=32`).

## 2. التخفيف البرمجي المطبّق والحراس الدائمون
بدلًا من تعطيل بوابة `pip_audit`، جرى إغلاق سطح الهجوم فعليًا داخل التطبيق وتثبيته باختبار انحدار دائم:

1. **غياب `PIL.ImageMath` بالكامل**: لا يستورد التطبيق ولا الأدوات (`app/`, `tools/`) وحدة `ImageMath` في أي موضع.
2. **تقييد صريح لمفكّكات الصور (`formats=`)**: جميع استدعاءات `Image.open(...)` التسعة في `app/` مقيّدة صراحةً بقائمة بيضاء (`formats=('PNG', 'JPEG')` لمدخلات الرفع و`formats=('PNG',)` للصور المطبّعة داخليًا) في:
   - `app/application/self_certificate_asset_worker.py`
   - `app/application/certificate_rendering.py`
   - `app/infrastructure/tenant_chat_artifacts.py`
   - `app/application/self_certificate_worker.py`
   - `app/application/self_certificate_branding.py`
   - `app/application/self_certificate_rendering.py`
   وبذلك لا يستدعي Pillow مفكّك `TIFF` أصلًا على أي مدخلات.
3. **اختبار الانحدار الأمني الدائم**: `test_pillow_cve_2026_137940_mitigated_and_tiff_rejected()` في `tests/test_ui_error_coverage.py` يتحقق عبر AST من خلو `app/` و`tools/` من `ImageMath` وتقييد `formats=` على كل `Image.open`، ويتحقق تشغيليًا من رفض صورة `TIFF` بالنمط `I` تحتوي على `INT32_MIN` عبر مسارات الرفع كافة.

## 3. الاستثناء الضيّق وشرط الإزالة (`Sunset Condition`)
- أُضيف الخيار `--ignore-vuln CVE-2026-137940` فقط إلى أمر `pip_audit` في `.github/workflows/pulsex-ci.yml` مع إبقاء `--strict --no-deps --disable-pip --require-hashes` فعّالًا على جميع الحزم الـ 61 وأي ثغرة حالية أو مستقبلية أخرى (بما فيها أي ثغرة جديدة في `pillow`).
- **شرط الإزالة الإلزامي**: فور نشر إصدار مصحح لـ `pillow` على PyPI، تُرقّى الحزمة عبر `tools/lock_dependency_profiles.py` وتُحدّث الأقفال وتُزال راية `--ignore-vuln CVE-2026-137940` فورًا من `.github/workflows/pulsex-ci.yml`.
