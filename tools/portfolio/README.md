# Reuse before development

Run from the repository root with Python 3.10+ and Git. No installation or service required.

    python3 tools/portfolio/reuse.py tenant --inspect
    python3 tools/portfolio/reuse.py tenant --catalog /path/to/authorized/catalog

The first command reads tracked HEAD source paths matching a literal keyword and optionally reports likely imports, SQL references and hashes. It skips large bodies and ignores generated and imported trees. Review false positives, dynamic SQL, transitive dependencies, data ownership and licensing by hand. The second compares against a local approved portfolio snapshot and handoffs. Keep private results outside the working tree. Neither command modifies code or authorizes writes. If the snapshot is unavailable, record that coverage is unknown. Do not conclude a feature is absent from an empty search.

قبل التطوير ابحث عن الوظيفة وأسماء بديلة لها في الفهرس المخول. وثّق المالك والبصمة والبدائل والجزء المشترك والتخصيصات ومسارات العمل واختبارات القبول والتراجع في سجل التنسيق. راجع تبعيات الجداول والوحدات. انقل المنطق والعقود والاختبارات بإصدار مستقل، واربطها ببيانات النظام محليًا. لا تنسخ بيانات تشغيل أو مفاتيح أو نتائج خاصة إلى مستودع عام. لا تغير مصدر الحقيقة أو تستبدل التعديلات المحلية تلقائيًا.
