"""Private draft starters for local business records, without native-system effects."""
from app.domain.metadata_definitions import validate_schema


def label(ar, en):
    return {'ar': ar, 'en': en}


def field(key, ar, en, kind='text', **extra):
    return {'key': key, 'label': label(ar, en), 'type': kind, 'required': False,
            'section': 'details', 'read_roles': ['owner'], 'write_roles': ['owner'], **extra}


def choice(key, ar, en, options):
    return field(key, ar, en, 'enum', options=[{'value': code, 'label': label(a, e)} for code, a, e in options])


def _schema(code, family, ar, en, description, extra, prefix, *, workflow=False):
    title = field('name', 'الاسم أو العنوان', 'Name or title', required=True, section='basic')
    notes = field('notes', 'ملاحظات العمل', 'Business notes', 'long_text', max_length=4000,
                  help=label('لا تُدخل كلمات مرور أو أسرار دخول أو بيانات دفع حساسة.',
                             'Do not enter passwords, access secrets or sensitive payment credentials.'))
    if workflow:
        states = [
            {'key': 'draft', 'label': label('مسودة', 'Draft'), 'initial': True, 'terminal': False, 'editable': True},
            {'key': 'in_progress', 'label': label('قيد العمل', 'In progress'), 'initial': False, 'terminal': False, 'editable': True},
            {'key': 'completed', 'label': label('مكتمل محليًا', 'Completed locally'), 'initial': False, 'terminal': True, 'editable': False},
            {'key': 'cancelled', 'label': label('ملغى محليًا', 'Cancelled locally'), 'initial': False, 'terminal': True, 'editable': False}]
        transitions = [
            {'key': 'start', 'label': label('بدء العمل المحلي', 'Start local work'), 'from': ['draft'], 'to': 'in_progress', 'roles': ['owner']},
            {'key': 'complete', 'label': label('إكمال السجل المحلي', 'Complete local record'), 'from': ['in_progress'], 'to': 'completed',
             'roles': ['owner'], 'require_reason': True},
            {'key': 'cancel', 'label': label('إلغاء السجل المحلي', 'Cancel local record'), 'from': ['draft', 'in_progress'], 'to': 'cancelled',
             'roles': ['owner'], 'require_reason': True}]
    else:
        states = [{'key': 'active', 'label': label('متاح في السجل المحلي', 'Available in local register'),
                   'initial': True, 'terminal': False, 'editable': True},
                  {'key': 'retired', 'label': label('متوقف في السجل المحلي', 'Retired in local register'),
                   'initial': False, 'terminal': True, 'editable': False}]
        transitions = [{'key': 'retire', 'label': label('إيقاف السجل المحلي', 'Retire local record'), 'from': ['active'],
                        'to': 'retired', 'roles': ['owner'], 'require_reason': True}]
    return validate_schema({'schema_version': 1, 'code': code, 'family': family, 'label': label(ar, en),
        'description': description, 'title_field': 'name', 'fields': [title, *extra, notes],
        'sections': [{'key': 'basic', 'label': label('التعريف', 'Identity')}, {'key': 'details', 'label': label('تفاصيل العمل', 'Business details')}],
        'list_columns': ['name', *([extra[0]['key']] if extra else [])], 'numbering': {'prefix': prefix, 'pad': 6},
        'states': states, 'transitions': transitions,
        'access': {action: ['owner'] for action in ('read', 'create', 'update', 'transition', 'archive', 'assign', 'comment', 'export')}})


def catalog():
    """Return fresh normalized dictionaries; selecting one never creates or publishes it."""
    starters = []

    def add(key, family, ar, en, description, fields, prefix, workflow=False):
        schema = _schema(key.replace('_', '-'), family, ar, en, description, fields, prefix, workflow=workflow)
        starters.append({'key': key, 'label': schema['label'], 'description': schema['description'], 'schema': schema})

    for key, ar, en, prefix in (
            ('customers', 'العملاء', 'Customers', 'CUS-'), ('suppliers', 'الموردون', 'Suppliers', 'SUP-'),
            ('sponsors', 'الرعاة', 'Sponsors', 'SPN-'), ('exhibitors', 'العارضون', 'Exhibitors', 'EXH-'),
            ('contacts', 'جهات الاتصال', 'Contacts', 'CON-')):
        add(key, 'party', ar, en,
            label('دليل أعمال محلي خاص. لا ينشئ حسابًا أو عضوية أو موافقة تواصل ولا يرسل رسائل.',
                  'Private local business directory. It creates no account, membership or contact consent and sends no messages.'),
            [field('organization', 'المنشأة', 'Organization'), field('contact_email', 'البريد للتوثيق', 'Recorded contact email', 'email'),
             field('contact_phone', 'الهاتف للتوثيق', 'Recorded contact phone', 'phone'),
             choice('category', 'الفئة', 'Category', [('individual', 'فرد', 'Individual'), ('organization', 'منشأة', 'Organization')])], prefix)

    for key, ar, en, prefix in (('employees', 'الموظفون — سجل أعمال', 'Employees — business register', 'EMP-'),
                                 ('user_profiles', 'امتداد بيانات الأعضاء', 'Member business profiles', 'USR-')):
        add(key, 'party', ar, en,
            label('بيانات أعمال اختيارية مرتبطة بعضو حالي عند الحاجة. لا تنشئ تسجيل دخول أو دورًا أو صلاحية أو راتبًا.',
                  'Optional business data with an explicit current-member reference. It creates no login, role, permission or payroll entry.'),
            [field('member', 'عضو المساحة المرتبط', 'Linked tenant member', 'reference', reference={'kind': 'member'}),
             field('department', 'القسم الإداري', 'Department'), field('job_title', 'المسمى الوظيفي', 'Job title'),
             field('start_date', 'تاريخ البداية المسجل', 'Recorded start date', 'date')], prefix)

    for key, ar, en, prefix in (('products', 'المنتجات', 'Products', 'PRD-'), ('services', 'الخدمات', 'Services', 'SVC-'),
                                 ('packages', 'الباقات — تعريف محلي', 'Packages — local definitions', 'PKG-'),
                                 ('ticket_types', 'أنواع التذاكر — تعريف محلي', 'Ticket types — local definitions', 'TKT-')):
        add(key, 'product', ar, en,
            label('كتالوج أعمال محلي. الأسعار والمخزون وصفية فقط؛ لا يصدر تذكرة أو اشتراكًا أو فاتورة ولا يغيّر مخزونًا فعليًا.',
                  'Local business catalog. Prices and quantities are descriptive; no ticket, subscription or invoice is issued and no real stock changes.'),
            [field('business_code', 'رمز العمل', 'Business code'), field('unit', 'الوحدة', 'Unit'),
             field('reference_price', 'السعر المرجعي الوصفي', 'Descriptive reference price', 'decimal', min='0'),
             field('currency_label', 'وصف العملة دون ترحيل مالي', 'Currency label without financial posting'),
             field('available_quantity', 'الكمية الوصفية', 'Descriptive quantity', 'integer', min=0)], prefix)

    add('orders', 'order', 'الطلبات التجارية — سجل محلي', 'Business orders — local register',
        label('طلب أعمال داخلي مرقم. القيمة والكمية للتوثيق فقط؛ لا ينشئ بيعًا مرحلًا أو دفعة أو ضريبة أو فاتورة نظامية.',
              'Numbered internal business request. Amounts and quantities are descriptive; no posted sale, payment, tax or official invoice is created.'),
        [field('requested_for', 'الجهة الطالبة', 'Requesting party'), field('quantity', 'الكمية المطلوبة', 'Requested quantity', 'integer', min=1),
         field('estimated_amount', 'القيمة التقديرية غير المرحلة', 'Unposted estimated amount', 'decimal', min='0'),
         field('due_date', 'الموعد المطلوب', 'Requested due date', 'date')], 'ORD-', True)
    add('service_requests', 'request', 'طلبات الخدمة', 'Service requests',
        label('سير طلب داخلي دون إرسال إلى مزود أو إنشاء التزام مالي.',
              'Internal request workflow without provider dispatch or financial obligations.'),
        [choice('priority', 'الأولوية', 'Priority', [('normal', 'عادية', 'Normal'), ('high', 'مرتفعة', 'High'), ('urgent', 'عاجلة', 'Urgent')]),
         field('requested_date', 'التاريخ المطلوب', 'Requested date', 'date'),
         field('description', 'وصف الطلب', 'Request description', 'long_text', required=True)], 'REQ-', True)
    add('operations', 'operation', 'عمليات العمل المحلية', 'Local work operations',
        label('مهمة تشغيل محلية مع حالات وملاحظات؛ لا تنفذ أمرًا في نظام خارجي أو على جهاز.',
              'Local operational task with states and notes; it executes no external-system or device command.'),
        [field('scheduled_at', 'الموعد المسجل', 'Recorded scheduled time', 'datetime'),
         field('location', 'الموقع الوصفي', 'Descriptive location'), field('completed_units', 'الوحدات الموثقة', 'Recorded units', 'integer', min=0)], 'OPS-', True)
    for key, ar, en, prefix in (('assets', 'الأصول — سجل وصفي', 'Assets — descriptive register', 'AST-'),
                                 ('devices', 'الأجهزة والطرفيات — سجل وصفي', 'Devices and terminals — descriptive register', 'DEV-')):
        add(key, 'asset', ar, en,
            label('جرد وصفي محلي. لا يسجل جهازًا في المنظومة ولا يصدر مفاتيح أو رموز دخول ولا يفعّل تحكمًا أو اتصالًا.',
                  'Local descriptive inventory. It does not register or activate a device, issue keys or access codes, or enable control or connectivity.'),
            [field('asset_tag', 'وسم الأصل', 'Asset tag'), field('model', 'الطراز', 'Model'),
             field('site', 'صفحة المساحة المرتبطة', 'Linked tenant site', 'reference', reference={'kind': 'site'}),
             field('acquired_on', 'تاريخ الاقتناء المسجل', 'Recorded acquisition date', 'date')], prefix)
    add('documents', 'document', 'فهرس الوثائق', 'Document index',
        label('فهرس بيانات وصفية بلا رفع ملفات أو إصدار وثائق نظامية. الرابط حقل وصفي ولا يُجلب تلقائيًا.',
              'Metadata index without uploads or official document issuance. A URL is descriptive and is never fetched automatically.'),
        [field('reference_code', 'المرجع', 'Reference'), field('document_date', 'التاريخ المسجل', 'Recorded date', 'date'),
         field('descriptive_url', 'رابط وصفي HTTPS', 'Descriptive HTTPS URL', 'url')], 'DOC-')
    add('custom', 'custom', 'سجل أعمال مخصص', 'Custom business register',
        label('نقطة بداية خاصة لتعريف بيانات وسير عمل محليين. لا تمنح صلاحيات أصلية ولا تتصل بنظام آخر.',
              'Private starting point for local data and workflow. It grants no core permissions and connects to no external system.'), [], 'REC-')
    return starters
