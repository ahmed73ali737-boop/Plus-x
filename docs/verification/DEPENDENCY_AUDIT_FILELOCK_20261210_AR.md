# إصلاح تدقيق الاعتماديات في PR #93 — 2026-12-10

## السبب المثبت
فشلت خطوة `Audit Python dependencies` في job `python-core` رقم 148924023527 من تشغيل PulseX CI رقم 48479722766 على المصدر `364bd3cccd4ad37f22d5a7822e4fbed197a552c5`. سجل pip-audit أبلغ عن 30 advisory لحزمة واحدة: `filelock==4.2.4`. فشل حفظ دليل النجاح لاحقًا لأن الاختبارات التي تلي بوابة التدقيق لم تعمل، فغابت ملفات JUnit وعقد الدعوات.

التعديل الأصلي في PR #93 اقتصر على منطق تقويم الدعم واختباره ووثيقته؛ لم يغير أقفال الاعتماديات. أقفال QA على رأس الطلب مطابقة لأقفال المصدر السابق `8812f92913109e7d160943e13fd2e4ea1bfda51b`. لذلك فهذا حاجز اعتماديات موجود في المصدر السابق، وليس إخفاقًا ناتجًا عن حساب مهلة التقويم.

- [job الفاشل وسجله](https://github.com/ahmed73ali737-boop/Plus-x/actions/runs/48479722766/job/148924023527)
- artifact الأصلي: `phase01-pulsex-python-core-364bd3cccd4ad37f22d5a7822e4fbed197a552c5-48479722766-1`، رقم 16368989314.
- ملف التشخيص داخل artifact: `evidence/qa/ci/python-core/dependency-audit.json`.

## الإصلاح المحدد
ترقية `filelock` إلى `4.3.0` في constraints، ثم إعادة توليد جميع ملفات profiles باستخدام المولد الموجود دون تعديله، وبإصدار `uv 0.12.23` المحدد في سياسة المشروع. لا حذف للبوابة الأمنية، ولا تجاهل لأي advisory.

المقارنة بين جميع حزم الأقفال وإصداراتها ومجموعات SHA256 قبل التوليد وبعده تثبت أن التغيير الدلالي الوحيد هو `filelock 4.2.4 → 4.3.0`. أعاد المولد ترتيب كتلة `fonttools` الموجودة أصلًا إلى موضعها الأبجدي في ستة profiles، مع بقاء الإصدار وكل hashes كما كانت. أعيد إنشاء بصمات manifest لتعكس الملفات المولدة.

## مصدر الإصدار والتحقق من التوزيعة
المصدر هو [PyPI الرسمي لـ filelock 4.3.0](https://pypi.org/project/filelock/4.3.0/) و[واجهة JSON الخاصة بالإصدار](https://pypi.org/pypi/filelock/4.3.0/json). الإصدار غير مسحوب ويتطلب Python 3.11 أو أحدث.

| التوزيعة | SHA256 |
| --- | --- |
| filelock-4.3.0-py3-none-any.whl | f933f39f7e01249a4a49b9abab30edc6d4b874624c3de5dd0b0d137aa8adb979 |
| filelock-4.3.0.tar.gz | 143407310acf479e82d88068e3b9a6486f45fb410c0ed8729fe7359eaabeb6f1 |

تم تنزيل wheel فعليًا ومطابقة SHA256 مع بيانات PyPI، ثم تثبيت حزمة QA/PostgreSQL كاملة من الأقفال باستخدام `--require-hashes --only-binary=:all:` في بيئة Linux x86_64 جديدة تعمل بـ Python 3.12.16.

## التحقق المحلي المنفذ
1. تثبيت bootstrap المقفل `pip==26.2.1` ثم QA/PostgreSQL المقفل: نجح.
2. `python -m pip check`: نجح دون متطلبات مكسورة.
3. `python -m pytest -q tests/test_dependency_profiles.py`: **6 اختبارات ناجحة**، بما فيها رفض wheel المعدل.
4. `python -m tools.prepare_runtime --profile qa-postgres --venv <isolated-qaenv> --check --strict-profile`: نجح؛ لا فروق إصدارات ولا حزم غير متوقعة، وفحوص الاستيراد وAsia/Aden نجحت.
5. مطابقة manifest: **13 بصمة SHA256 صحيحة**.
6. داخل بيئة QA المقفلة نفسها، وبنسخة `pip-audit==2.10.1`:

```sh
python -m pip_audit --strict --no-deps --disable-pip --require-hashes \
  -r requirements/locks/qa-postgres.txt -r requirements/locks/bootstrap.txt \
  --format json --output dependency-audit.json
```

النتيجة: **61 سجل اعتماديات مدققة، وصفر ثغرات معروفة**، بما فيها `filelock==4.3.0`. يستخدم التدقيق قاعدة الاستشارات المتاحة وقت التنفيذ؛ ليست النتيجة ضمانًا لعدم ظهور استشارات لاحقة.

## حدود الدليل
أعيدت أيضًا اختبارات انحدار تقويم الدعم باستخدام Python من بيئة QA المقفلة الجديدة على مصدر التقويم المثبت نفسه: **10/10 ناجحة**. الأمر: `python -m unittest discover -s tests -p test_support_calendar_horizon.py -v`. هذا فحص مجال محلي، وليس تشغيل الواجهة أو قاعدة البيانات.

هذا قبول محلي لتحديث الاعتماديات على Linux/Python 3.12. لا يتضمن تشغيل PostgreSQL أو متصفح أو Windows على commit المتابعة الجديد. تبقى نتيجة PostgreSQL الناجحة من [التشغيل 48479722738](https://github.com/ahmed73ali737-boop/Plus-x/actions/runs/48479722738)، ونتيجة Harness على Windows وLinux من [التشغيل 48479722762](https://github.com/ahmed73ali737-boop/Plus-x/actions/runs/48479722762)، مرتبطتين بالمصدر القديم `364bd3cccd4ad37f22d5a7822e4fbed197a552c5`، ولا تُنقل تلقائيًا إلى أي رأس أحدث. يلزم نجاح بوابات CI المطلوبة على رأس المتابعة بعد نشره. لم تتغير workflows أو سياسات التدقيق أو كود التطبيق ضمن هذا الإصلاح.

