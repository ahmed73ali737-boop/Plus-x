export function h(tag,attrs={},...children){const e=document.createElement(tag);for(const[k,v]of Object.entries(attrs||{})){if(v===undefined||v===null||v===false)continue;if(k==='class')e.className=v;else if(k==='text')e.textContent=v;else if(k==='checked')e.checked=!!v;else if(k==='value')e.value=v;else if(k.startsWith('on'))e.addEventListener(k.slice(2).toLowerCase(),v);else e.setAttribute(k,v===true?'':String(v));}for(const child of children.flat(Infinity)){if(child!==undefined&&child!==null&&child!==false)e.append(child instanceof Node?child:document.createTextNode(String(child)));}return e;}
export const $=s=>document.querySelector(s);
export const root=document.getElementById('app');
let csrf='', activityListeners;
export function sessionChanged(token){
  return Boolean(csrf && token && csrf!==token);
}
export function setCSRF(token, idleSeconds){
  if(csrf===token && activityListeners)return;
  activityListeners?.abort();
  activityListeners=null;
  csrf=token||'';
  if(!csrf || !idleSeconds)return;
  // Public event, display and scanner interactions never renew a staff cookie.
  const path=location.pathname;
  if(!['/admin','/account','/certificates'].includes(path) && !path.startsWith('/admin/') && !path.startsWith('/account/'))return;
  const controller=new AbortController();
  activityListeners=controller;
  let nextReport=0;
  const record=event=>{
    if(!event.isTrusted || document.hidden || performance.now()<nextReport)return;
    nextReport=performance.now()+Math.min(5000,idleSeconds*100);
    api('/api/auth/activity',{}).catch(error=>{
      if(error.status===401 && activityListeners===controller)setCSRF('');
    });
  };
  for(const type of ['pointerdown','keydown','wheel','input']){
    document.addEventListener(type,record,{passive:true,capture:true,signal:controller.signal});
  }
}
export async function api(path,body,method=body===undefined?'GET':'POST'){const ctl=new AbortController();const timer=setTimeout(()=>ctl.abort(),12000);try{const r=await fetch(path,{method,credentials:'same-origin',cache:'no-store',signal:ctl.signal,headers:{...(body!==undefined?{'Content-Type':'application/json'}:{}),...(csrf?{'X-CSRF':csrf}:{})},body:body===undefined?undefined:JSON.stringify(body)});let x;try{x=await r.json();}catch{x={detail:'SERVER_RESPONSE_INVALID'};}if(!r.ok){const e=new Error(typeof x.detail==='string'?x.detail:JSON.stringify(x.detail));e.status=r.status;throw e;}return x;}finally{clearTimeout(timer);}}
const messages={"CHANNEL_COST_INPUT_INVALID":"راجع المراجع والعملات والأعداد الصحيحة والحدود وإجمالي البنود.","CHANNEL_COST_CONFIRMATION_REQUIRED":"عاين الفاتورة وأكد إدخالها أولًا.","CHANNEL_COST_REVISION_CONFLICT":"تغيّر الإصدار أو المراجعة؛ حدّث السجل وراجع القيم قبل الحفظ.","CHANNEL_COST_RECORD_NOT_FOUND":"السجل غير موجود في هذه المساحة.","CHANNEL_COST_SOURCE_NOT_FOUND":"المحاولة المقبولة غير متاحة في هذه المساحة.","CHANNEL_COST_RATE_SOURCE_MISMATCH":"اختر سعرًا لنفس المزود والقناة.","CHANNEL_COST_REPLAY_CONFLICT":"سبق حفظ هذا المرجع ببيانات مختلفة؛ راجع السجل قبل المحاولة.","CHANNEL_COST_REFERENCE_MISMATCH":"مرجع الاستخدام لا يطابق إيصال الحدث.","CHANNEL_COST_REFERENCE_DUPLICATE":"مرجع المزود مسجل لاستخدام آخر؛ راجع الدليل قبل الحفظ.","CHANNEL_COST_PREVIEW_STALE":"تغيّرت بيانات المصالحة؛ أعد معاينة الفاتورة ثم أكدها.","BILLING_FUTURE_REPLACEMENT_CONFLICT":"يوجد وصول جارٍ وعقد قادم مفعّل. أعد تغيير الباقة بعد بداية العقد القادم للحفاظ على الفترتين.","BILLING_ACCESS_PERIOD_INVALID":"نهاية الوصول مع فترة السماح خارج النطاق المدعوم؛ راجع الفترة وسياسة الباقة.","BILLING_PERIOD_INVALID":"اختر تواريخ صالحة ضمن النطاق المدعوم مع منطقة زمنية.","NOTIFICATION_PREFERENCE_INVALID": "راجع اختيار نوع الإشعار وحالته ثم أعد المحاولة.", "NOTIFICATION_PREFERENCE_CONFLICT": "تغيّرت تفضيلات الإشعارات في جلسة أخرى. حُمّلت القيم الحالية؛ راجع اختيارك ثم احفظه.", "NOTIFICATION_READ_INVALID": "تعذر تحديث حالة القراءة. حدّث القائمة ثم أعد المحاولة.", "NOTIFICATION_CURSOR_INVALID": "تغيّرت قائمة الإشعارات. حدّثها قبل تعليم النتائج كمقروءة.", "NOTIFICATION_NOT_FOUND": "الإشعار غير متاح لك حاليًا. حدّث القائمة للتحقق من صلاحياتك.", "NOTIFICATION_SEQUENCE_LIMIT": "تعذر تسجيل إشعار جديد. تواصل مع مسؤول المنصة.", "RENEWAL_ALREADY_SCHEDULED": "يوجد تجديد مجدول لهذه المساحة. راجعه أو ألغِه قبل إنشاء طلب جديد.", "RENEWAL_AUTHORITY_CHANGED": "تغيّرت ملكية المساحة أو عضويتها أو حالتها. ألغِ الجدولة القديمة ثم راجع الاشتراك وأنشئ طلبًا جديدًا.", "RENEWAL_CONSENT_REQUIRED": "يلزم الموافقة على الباقة والسعر والفترة المعروضة قبل الجدولة.", "RENEWAL_IDEMPOTENCY_CONFLICT": "تغيّرت بيانات طلب التجديد السابق. حدّث الصفحة وراجع الحالة قبل المحاولة مجددًا.", "RENEWAL_NOT_DUE": "لم يحِن موعد التجديد بعد. يمكنك تطبيقه عند بداية الفترة المحددة.", "RENEWAL_NOT_FOUND": "طلب التجديد غير متاح لهذه المساحة أو لصلاحياتك الحالية.", "RENEWAL_START_NOT_FUTURE": "اختر بداية فترة مستقبلية لجدولة التجديد.", "RENEWAL_STATE_CONFLICT": "تغيّرت حالة طلب التجديد. حدّث الصفحة وراجع حالته الحالية.", "SUPPORT_POLICY_IDEMPOTENCY_CONFLICT": "تغيّرت بيانات العملية السابقة. حدّث القائمة وأعد المعاينة قبل التطبيق.","FAQ_INVALID": "راجع بيانات السؤال ومراجعة المسودة.", "FAQ_LIMIT": "الحد الأقصى مئة سؤال لكل دليل.", "FAQ_ID_INVALID": "معرف السؤال غير صالح أو مكرر.", "FAQ_TEXT_INVALID": "أكمل السؤال والإجابة ضمن الحدود المعروضة.", "FAQ_AUDIENCE_INVALID": "اختر الجمهور المسموح من القائمة.", "FAQ_CONFLICT": "تغيرت المسودة أو اختلف طلب سابق. أعد تحميلها وراجعها قبل الحفظ.", "FAQ_QUERY_INVALID": "اختصر البحث إلى ١٢٠ حرفًا.", "CHAT_FILE_TYPE_OR_NAME_INVALID": "اختر ملف TXT أو PNG أو JPG باسم بسيط دون مسارات.", "CHAT_FILE_SIZE_INVALID": "حجم الملف يجب أن يكون أكبر من صفر وحتى ٢ ميغابايت.", "CHAT_FILE_PAYLOAD_INVALID": "محتوى الملف لا يطابق نوعه أو غير صالح.", "CHAT_FILE_ENCODING_INVALID": "رفع الملف المضغوط غير مدعوم.", "CHAT_FILE_QUOTA": "وصلت إلى حصة المرفقات للرسالة أو المساحة.", "CHAT_STORAGE_QUOTA": "امتلأت مساحة المرفقات؛ تواصل مع المشغل.", "CHAT_FILE_UNAVAILABLE": "الملف غير متاح أو لم يجتز التحقق من سلامته.", "CHAT_FILE_NOT_FOUND": "المرفق غير موجود أو لا تملك الوصول إليه.", "CHAT_FILES_POSIX_REQUIRED": "المرفقات تحتاج خادم تخزين POSIX مجهزًا.", "EVENT_CHANNEL_RECEIPT_UNAVAILABLE":"لم تعد متابعة هذا الإيصال مخولة؛ راجع العضوية والموافقات والسياسة.","EVENT_CHANNEL_RECEIPT_LIMIT":"بلغت الحد المحدود لمتابعة الإيصال؛ راجع المزود خارج التنفيذ الآلي.","EVENT_CHANNEL_RECEIPT_CONFIRMATION_REQUIRED":"أكد طلب الاستعلام عن إيصال المزود.","EVENT_CHANNEL_POLICY_INVALID":"راجع الفئة والقناة والقالب وإصدار السياسة.","EVENT_CHANNEL_TEMPLATE_NOT_PROVISIONED":"القالب أو المزود غير مجهز لهذه المساحة والقناة.","EVENT_CHANNEL_POLICY_CONFLICT":"تغيّرت السياسة؛ حدّث القيم قبل الحفظ.","CHANNEL_PROVIDER_NOT_PROVISIONED": "اختر مزودًا جهزه المشغل لهذه المساحة والقناة.", "CHANNEL_CONSENT_INVALID": "راجع اختيار موافقتك على الإشعارات.", "CHANNEL_ACTION_UNAVAILABLE": "لا يمكن تنفيذ الإجراء على حالة الإشعار الحالية.", "CHANNEL_ACTION_INVALID": "اختر إجراءً متاحًا للإشعار.", "CHANNEL_SEND_CONFIRMATION_REQUIRED": "أكد إرسال الإشعار الخارجي أولًا.", "DEVICE_REVISION_CONFLICT": "تغيرت إعدادات الطرفية. حدّث التشخيص وراجع المحضر.", "DEVICE_REQUEST_KEY_CONFLICT": "اختلفت بيانات محاولة سابقة؛ حدّث التشخيص.", "DEVICE_CHECKLIST_REQUIRED": "أكمل نتائج جميع اختبارات الطرفية.", "DEVICE_CHECK_RESULT_INVALID": "اختر نتيجة صحيحة للاختبار.", "DEVICE_CHECK_NOTES_REQUIRED": "أدخل دليلًا أو ملاحظة لكل نتيجة غير «لم يختبر».", "DEVICE_RETIRED": "الطرفية مسحوبة نهائيًا؛ سجل طرفية جديدة.","TENANT_SERVICE_SETTINGS_INVALID": "راجع حقول إعدادات الخدمات وأكمل القيم المطلوبة.", "TENANT_SERVICE_REFERENCE_INVALID": "استخدم معرف المزود ومرجع سر بصيغة secret://name دون إدخال المفتاح نفسه.", "TENANT_SERVICE_CURRENCY_INVALID": "اختر عملة مدعومة من القائمة.", "TENANT_SERVICE_SETTINGS_CONFLICT": "تغيرت الإعدادات. أعد تحميل الصفحة وراجعها قبل الحفظ.", "OWNERSHIP_SETUP_UNAVAILABLE": "تعذر قراءة جرد الملكية. أعد المحاولة بعد التحقق من قاعدة البيانات.", "INVALID_PLAN": "خطة الملكية غير صالحة. راجع الإسنادات وأعد التحقق.","TENANT_CLOSED": "المساحة مغلقة. أعد فتحها قبل تفعيل العمليات.", "TENANT_CLOSURE_CONFLICT": "تغيرت حالة الإغلاق أو الاحتفاظ. حدّث الصفحة وأعد المحاولة.", "TENANT_RETENTION_INVALID": "أدخل مدة احتفاظ بين يوم و36500 يوم.", "TENANT_QUOTA_EXCEEDED": "وصلت المساحة إلى حد الباقة. حرر موردًا أو اختر باقة مناسبة.", "SUBSCRIPTION_INACTIVE": "الاشتراك غير فعال في هذه الفترة. راجع الفاتورة وتواريخ العقد.", "TENANT_FEATURE_DISABLED": "هذه الميزة غير مشمولة في الباقة الحالية.", "BILLING_REVISION_CONFLICT": "تغير الاشتراك في جلسة أخرى. حدّث البيانات قبل المحاولة.", "BILLING_IDEMPOTENCY_CONFLICT": "سبق استخدام طلب الاشتراك ببيانات مختلفة. حدّث الصفحة.", "BILLING_PERIOD_INTERVAL_MISMATCH": "يجب أن تطابق الفترة شهرًا أو سنة حسب الباقة المنشورة.", "BILLING_PERIOD_CHANGE": "تغيير الباقة يحافظ على فترة الاشتراك الحالية.", "BILLING_RENEWAL_TOO_EARLY": "التجديد متاح بعد نهاية الفترة الحالية.", "PAYMENT_REFERENCE_ALREADY_USED": "استُخدم مرجع الدفع سابقًا. تحقق من السجل قبل التسوية.", "PAYMENT_AMOUNT_MISMATCH": "المبلغ أو العملة لا يطابقان الفاتورة.", "PAYMENT_PROVIDER_DISABLED": "مزود الدفع الآلي غير مفعّل.", "CHAT_ROOM_NOT_FOUND": "المحادثة غير متاحة لك أو أزيلت مشاركتك فيها.", "CHAT_TEXT_INVALID": "أدخل نصًا ضمن الحد المسموح.", "CHAT_PARTICIPANTS_INVALID": "اختر مشاركًا واحدًا على الأقل، وبحد أقصى مئة مشارك.", "CHAT_REPLAY_CONFLICT": "سبق إرسال الطلب بنص مختلف. حدّث المحادثة قبل إعادة الإرسال.", "CHANNEL_REFERENCE_INVALID": "أدخل مرجع إعداد المزود فقط، دون رابط أو كلمة مرور.", "CHANNEL_CONFIGURATION_INVALID": "أكمل مرجع المزود قبل تجهيز القناة.", "AUDIT_EXPORT_QUOTA": "بلغت المهام حد التخزين المحجوز. انتظر انتهاء صلاحية المهام السابقة أو راجع المسؤول.", "AUDIT_EXPORT_NOT_COMPLETE": "الملف لم يكتمل بعد. حدّث حالة المهمة.", "AUDIT_EXPORT_EXPIRED": "انتهت صلاحية الملف. اطلب تصديرًا جديدًا.", "AUDIT_EXPORT_STORAGE_LOW": "مساحة التخزين غير كافية للتجهيز الآمن. راجع مسؤول التشغيل.", "AUDIT_EXPORT_POSIX_REQUIRED": "خدمة التصدير الكبير غير مدعومة على نظام التشغيل الحالي.", "AUDIT_EXPORT_AUTHORITY_CHANGED": "تغيرت صلاحية تجهيز الملف. راجع عضوية المالك وحالة المساحة.", "AUDIT_EXPORT_RETRY_UNAVAILABLE": "لا يمكن إعادة هذه المحاولة. اطلب مهمة جديدة إن بقيت صلاحيتك.", "AUDIT_EXPORT_SAFETY_LIMIT": "تجاوز التصدير حد التشغيل. ضيق المرشحات أو راجع مسؤول التشغيل.", "AUDIT_EXPORT_BUILD_FAILED": "تعذر تجهيز الملف. لم يُنشر ملف جزئي؛ راجع الحالة قبل إعادة المحاولة.",TENANT_AUDIT_EXPORT_TOO_LARGE:'حجم التصدير أكبر من الحد المتاح. ضيّق مرشحات النشاط أو المنفّذ ثم أعد المحاولة؛ لم يتم تنزيل ملف جزئي.',TENANT_SUSPENDED:'المساحة معلقة مؤقتًا. يمكن قراءة البيانات؛ يلزم إعادة تفعيلها للكتابة.',TENANT_STATE_INVALID:'اختر حالة صحيحة للمساحة.',TENANT_STATE_REVISION_CONFLICT:'تغيرت حالة المساحة. حدّثها قبل إعادة المحاولة.',TENANT_NOT_FOUND:'هذه المساحة غير متاحة لحسابك.',TENANT_OWNER_REQUIRED:'هذا الإجراء متاح لمالك المساحة.',TENANT_CREATION_CONFLICT:'أُرسل طلب الإنشاء ببيانات مختلفة. حدّث الصفحة ثم أعد المحاولة.',TENANT_INVITATION_UNAVAILABLE:'الدعوة غير متاحة أو انتهت صلاحيتها. اطلب رابطًا جديدًا من مالك المساحة.',TENANT_MEMBER_NOT_FOUND:'لم يعد العضو في هذه المساحة.',TENANT_OWNER_CANNOT_LEAVE:'يجب أن يبقى مالك المساحة عضوًا فيها.',RECOVERY_UNAVAILABLE:'رابط الاستعادة غير صالح أو منتهٍ. راجع المسؤول.',RECOVERY_IDENTITY_CHECK_REQUIRED:'تحقق من هوية صاحب الحساب قبل إصدار الرابط.',ACCOUNT_INVITATION_EXPIRED:'انتهت صلاحية دعوة طلب الحساب. اطلب رابطًا جديدًا من المشرف.',ACCOUNT_REQUESTS_PAUSED:'استقبال طلبات الحسابات متوقف مؤقتًا. يمكنك متابعة طلب سابق أو التواصل مع المسؤول.',ACCOUNT_REQUEST_SUPERVISOR_UNAVAILABLE:'لا يوجد مشرف مستقل متاح لهذا الطلب. اطلب من صاحب الحساب تقديم طلبه أو راجع مسؤول المنصة.',ACCOUNT_REQUEST_PENDING:'يوجد طلب معلق لهذه الهوية في النطاق نفسه. تابع الطلب السابق.',ACCOUNT_REQUEST_SELF_REVIEW:'لا يمكنك اعتماد طلبك بنفسك؛ يلزم المشرف المستقل المعيّن.',ACCOUNT_REQUEST_NOT_FOUND:'الطلب غير متاح لهذا الرابط أو الحساب.',ACCOUNT_SETUP_UNAVAILABLE:'رابط تعيين كلمة المرور منتهي أو سبق استخدامه. راجع المشرف.',LEGACY_REQUEST_REQUIRES_RESUBMISSION:'هذا الطلب قديم وغير مرتبط بدورة الحسابات الجديدة. يلزم إعادة تقديمه.',ACCOUNT_ALREADY_EXISTS:'هذا البريد مرتبط بحساب؛ اطلب ربطه بالجهة.',EXISTING_ACCOUNT_ROLE_CONFLICT:'يلزم حساب مستقل لهذا الدور. لا يغير الطلب دور حساب قائم.',CONTACT_IDENTITIES_CONFLICT:'الهاتف والبريد مرتبطان بحسابين مختلفين؛ راجع بيانات العضو.',CANNOT_SUSPEND_SELF:'لا يمكنك إيقاف حسابك من هذه الشاشة.',USER_STATUS_INVALID:'اختر حالة حساب صحيحة.',PHONE_REQUIRED:'أدخل رقم الهاتف.',PHONE_ALREADY_REGISTERED:'يوجد حساب بهذا الرقم. سجّل الدخول أو راجع المسؤول لاستعادته.',PHONE_CHANGE_REQUIRES_SUPPORT:'الحساب مرتبط برقم آخر؛ راجع مسؤول المنصة لتغييره.',RECOVERY_REQUIRES_ADMIN:'استعادة كلمة المرور تتم من مسؤول المنصة أو الجهة.',ACCOUNT_SUSPENDED:'الحساب موقوف؛ راجع المسؤول.',USE_CURRENT_PASSWORD_CHANGE:'استخدم تغيير كلمة مرورك من إعدادات حسابك.',REQUEST_ALREADY_REVIEWED:'سبق اعتماد هذا الطلب أو رفضه؛ لم تُكرر العملية.',PASSWORD_CONFIRMATION_MISMATCH:'تأكيد كلمة المرور غير مطابق.',PASSWORD_MUST_DIFFER:'اختر كلمة مرور مختلفة عن الحالية.',RECOVERY_NOT_AVAILABLE:'تعذر استعادة الحساب بهذه البيانات. راجع مسؤول الجهة.',RATE_LIMIT:'محاولات كثيرة؛ انتظر دقيقة ثم أعد المحاولة.',EMAIL_EXISTS:'يوجد حساب بهذا البريد؛ استخدم تسجيل الدخول أو الاستعادة.',PASSWORD_CHANGE_REQUIRED:'غيّر كلمة المرور المؤقتة أولًا.',CODE_INVALID:'استخدم رمزًا ثابتًا من أحرف وأرقام إنجليزية فقط.',COLOR_INVALID:'اختر لونًا بصيغة صحيحة.',TEXT_LENGTH:'أكمل الحقول المطلوبة ضمن الطول المسموح.',DUPLICATE_CODE:'يوجد رمز مكرر. استخدم رمزًا مختلفًا لكل مادة.',QUESTION_TYPE_INVALID:'نوع السؤال غير مدعوم في هذه النسخة.',MATRIX_ROWS_REQUIRED:'أدخل صفوف المصفوفة دون تكرار.',OPTIONS_NOT_APPLICABLE:'هذا النوع لا يحتاج خيارات؛ أفرغ حقل الخيارات.',RANGE_INVALID:'يجب أن تكون أقل قيمة أصغر من أعلى قيمة.',TIMEZONE_REQUIRED:'استخدم تاريخًا يتضمن المنطقة الزمنية.',HTTPS_URL_REQUIRED:'أدخل رابط HTTPS أو مسار وسائط صحيحًا.',DATE_RANGE:'وقت النهاية يجب أن يكون بعد البداية.',ANSWER_REQUIRED:'أكمل السؤال المطلوب',NO_RECORDS:'الملف لا يحتوي سجلات قابلة للاستيراد.',SLUG_EXISTS:'هذا الرمز مستخدم في رابط آخر.',FORBIDDEN_ROLE:'هذه العملية غير متاحة لدورك.',LOGIN_REQUIRED:'يلزم تسجيل الدخول.',INVALID_CREDENTIALS:'بيانات الدخول غير صحيحة.',FORBIDDEN_SCOPE:'ليس لديك صلاحية لهذه الجهة.',POLL_CLOSED:'أُغلق التصويت. لم يُحتسب الطلب.',ALREADY_VOTED_OR_RECORDED:'سبق تسجيل التصويت لهذه الجلسة/الهوية المتصفحية.',OPTIONS_REQUIRED:'أضف خيارين على الأقل.',DRAFT_CHANGED_REFRESH_REQUIRED:'عُدلت المسودة في جلسة أخرى. أعد تحميلها قبل الحفظ.',DRAFT_CHANGED_REPREVIEW_REQUIRED:'تغيرت المسودة. أعد معاينة الاستيراد.',PASSWORD_12_TO_256_CHARACTERS:'كلمة المرور يجب أن تكون بين 12 و256 حرفًا.',CONTACT_CONSENT_REQUIRED:'يلزم قبول مشاركة بيانات التواصل.',TIME_INVALID:'أدخل وقتًا صحيحًا.',DATE_INVALID:'أدخل تاريخًا صحيحًا.',DATETIME_INVALID:'أدخل تاريخًا ووقتًا صحيحين.',SURVEY_NOT_DEFINED:'اختر استبيانًا موجودًا أولًا.',SURVEY_ID_INVALID:'رمز الاستبيان غير صحيح أو مكرر.',SURVEYS_INVALID:'بيانات الاستبيانات غير صحيحة.',EMAIL_INVALID:'أدخل بريدًا إلكترونيًا صحيحًا.',PHONE_INVALID:'أدخل رقم هاتف صحيحًا.'};
Object.assign(messages,{TENANT_USAGE_CHAT_MESSAGES_EXCEEDED:'بلغت المساحة حصة الرسائل لهذه الفترة. راجع الباقة أو انتظر التجديد.',TENANT_USAGE_EXPORT_JOBS_EXCEEDED:'بلغت المساحة حصة التصدير؛ تشمل المهام المحجوزة. ألغِ مهمة معلقة أو راجع الباقة.',TENANT_USAGE_STORAGE_BYTES_EXCEEDED:'تجاوز الملف مساحة التخزين المتاحة. الملفات القائمة محفوظة؛ راجع الباقة.',PLAN_USAGE_POLICY_REQUIRED:'حافظ على إعداد حصص الاستخدام عند تعديل المسودة.',PLAN_USAGE_POLICY_INVALID:'أكمل إعداد حصص الاستخدام.',PLAN_USAGE_LIMIT_INVALID:'استخدم حدودًا صحيحة غير سالبة أو اتركها فارغة.'});
Object.assign(messages,{
  STORAGE_CATEGORY_LIMIT:'تجاوز حجم هذا الصنف سقف التخزين المحدد في سياسات المساحة.',
  TAX_CREDIT_INVALID:'راجع البند والمبلغ وسبب الإشعار الدائن.',
  TAX_CREDIT_LIMIT:'وصلت المسودة إلى حد الإشعارات الدائنة.',
  TAX_CREDIT_STALE:'تغير سجل الإشعارات. حدّث السجل وراجع آخر حركة.',
  TAX_CREDIT_BRANCH:'اختر مسودة أصلية مستقلة دون خطة دفعات مسبقة.',
  DECISION_CURRENCY:'عملة توزيع الرصيد تختلف عن الفاتورة. راجع ضوابط فرق السعر في إعدادات الخدمات.',
  DECISION_RETENTION:'لا يمكن تقصير مدة قائمة أو اختيار مدة أقل من الحد الأدنى. راجع معاينة الاحتفاظ.',
  DECISION_STALE:'تغيّر الإصدار. أعد تحميل الضوابط قبل الحفظ.',
  DECISION_INVALID:'راجع قيم الضوابط وحدودها قبل الحفظ.',
  PUBLISHED_NOTICE_ACK_INVALID:'تعذر إثبات الإقرار؛ افتح النص المنشور وراجع النسخة والموافقة قبل إعادة الإرسال.',
  PUBLISHED_NOTICE_VERSION_INVALID:'نسخة النص المعروضة غير متاحة لهذه الفعالية؛ حدّث الصفحة قبل الإرسال.',
  FACT_SERIES_LIMIT:'يمكن إضافة 24 نقطة بيانات كحد أقصى.',
  FACT_SERIES_INVALID:'راجع قائمة نقاط الرسم: لكل نقطة عنوان وقيمة رقمية.',
  FACT_SERIES_VALUE_REQUIRED:'أدخل قيمة رقمية لكل نقطة؛ الحقل الفارغ لا يمثل صفرًا.',
  FACT_TIMELINE_LIMIT:'يمكن إضافة 24 واقعة مؤرخة كحد أقصى.',
  FACT_TIMELINE_INVALID:'راجع قائمة الوقائع والتواريخ والعناوين.',
  FACT_TIMELINE_DATE_INVALID:'أدخل تاريخًا صحيحًا لكل واقعة.',
  FEEDBACK_VERSION_CHANGED:'تغيرت معايير الجهة منذ فتح التقييم. حدّث الصفحة وراجع المعايير الحالية قبل إرسال تقييم جديد.',
  FEEDBACK_VERSION_INVALID:'تعذر تحديد نسخة معايير التقييم. حدّث الصفحة قبل المحاولة.',
  CHAT_REPORT_INVALID:'راجع بيانات البلاغ وسبب إرساله.',
  CHAT_REPORT_CONSENT_REQUIRED:'تحتاج مشاركة الرسالة مع المراجع إلى موافقتك الصريحة على النطاق المعروض.',
  CHAT_REPORT_EXISTS:'يوجد بلاغ قائم لهذه الرسالة.',
  CHAT_REPORT_STATUS_INVALID:'اختر حالة بلاغ متاحة.',
  CHAT_REPORT_NOT_FOUND:'البلاغ غير متاح ضمن صلاحياتك الحالية.',
  CHAT_MODERATION_REASON_INVALID:'أدخل سببًا واضحًا للقرار أو الاعتراض.',
  CHAT_MODERATION_REVISION_INVALID:'تعذر تحديد نسخة البلاغ؛ افتحه مجددًا.',
  CHAT_MODERATION_INVALID:'راجع بيانات قرار الإشراف.',
  CHAT_MODERATION_ACTION_INVALID:'هذا القرار غير متاح.',
  CHAT_MODERATION_CONFLICT:'تغير البلاغ أو حالة الرسالة. افتحه مجددًا قبل اتخاذ قرار.',
  CHAT_MODERATION_STATE:'حالة البلاغ الحالية لا تسمح بهذا الإجراء.',
  AD_FORMAT_INVALID:'اختر قالب إعلان من القوالب المتاحة.',
  COVER_TYPE_INVALID:'اختر غلاف صورة أو فيديو.',
  RATING_SCORING_INVALID:'اختر المتوسط العادي أو التقييم المركب بالأوزان.',
  PUBLIC_PARTICIPATION_POLICY_INVALID:'اختر سياسة ظهور المشاركات المتاحة لهذه الفعالية.',
  ORGANIZATION_REVISION_CONFLICT:'تغير ملف المؤسسة منذ فتحه. احتفظ بتعديلاتك وافتح النسخة الحالية للمقارنة قبل الحفظ.',
  METRICS_DATE_INVALID:'أدخل تاريخًا ووقتًا صالحين لفترة التقرير.',
  METRICS_TIMEZONE_REQUIRED:'يجب تحديد المنطقة الزمنية عند إرسال توقيت التقرير.',
  METRICS_FILTER_INVALID:'راجع فلاتر التقرير المحددة.',
  METRICS_KIND_INVALID:'اختر نوع بيانات متاحًا في التقرير.',
  METRICS_SOURCE_INVALID:'اختر مصدر بيانات متاحًا في التقرير.',
  METRICS_DATE_RANGE_INVALID:'وقت بداية التقرير يجب أن يسبق نهايته.',
  ORGANIZATION_PROFILE_INVALID:'راجع حقول ملف المؤسسة؛ بعض الحقول غير معروفة.',
  ORGANIZATION_STATUS_INVALID:'اختر حالة المؤسسة المتاحة.',
  PARTICIPATION_DATE_RANGE_INVALID:'بداية المشاركة يجب أن تسبق نهايتها.',
  ORGANIZATION_SLUG_IMMUTABLE:'رمز المؤسسة ثابت لحماية الروابط والمشاركات القائمة.'
});
Object.assign(messages, {
  LEGAL_POLICY_INVALID:'راجع سياسة الاستلام والمشاركات والقنوات المحددة.',
  LEGAL_POLICY_TEXT_REQUIRED:'أدخل نص سياسة عربيًا قبل اشتراط الموافقة.',
  LEGAL_POLICY_CHANNEL_ASSURANCE_REQUIRED:'الموافقة الإلزامية تشمل جميع قنوات المتصفح؛ لا يمكن اعتماد مصدر الإدخال وحده لإعفاء قناة.',
  LEGAL_CONSENT_REQUIRED:'تحتاج هذه المشاركة إلى مراجعة السياسة وموافقة صريحة.',
  LEGAL_POLICY_CHANGED:'تغيّرت السياسة المنشورة. راجع النص الحالي ثم أعد تأكيد الموافقة.',
  LEGAL_CONSENT_INVALID:'تعذر اعتماد صيغة الموافقة. أعد فتح النص الحالي.',
  LEGAL_CONSENT_SCOPE:'الموافقة لا تطابق الجهات التي تستقبل هذه المشاركة.',
  LEGAL_CONSENT_LANGUAGE_UNAVAILABLE:'النص غير متاح باللغة المحددة.',
  LEGAL_RECEIPT_NOT_FOUND:'إثبات الموافقة غير متاح في هذه المساحة.',
  TENANT_CONTEXT_CHANGED:'تغيّر اختيار المساحة من نافذة أخرى. حدّث الاختيار قبل الحفظ.',
  TENANT_CONTEXT_UNAVAILABLE:'المساحة غير متاحة بعضويتك الحالية.',
  TENANT_CONTEXT_INVALID:'اختر مساحة متاحة أو امسح التفضيل.',
  TENANT_CONTEXT_REVISION_INVALID:'حدّث اختيار المساحة قبل المحاولة.',
  ACCESS_POLICY_INVALID:'راجع نص السياسة وطريقة الإتاحة والعمليات المحددة.',
  ACCESS_POLICY_GRACE_INVALID:'اختر مهلة بين يوم واحد و365 يومًا.',
  ACCESS_POLICY_OPERATIONS_INVALID:'اختر عمليات متاحة دون تكرار.',
  ACCESS_POLICY_REVISION_INVALID:'أعد تحميل نسخة السياسة الحالية.',
  ACCESS_POLICY_CHANGED:'تغيّرت السياسة أو الانتقال. راجع النسخة الحالية قبل الحفظ.',
  ACCESS_POLICY_AWAITING_REVIEW:'المسودة لدى المراجع. انتظر القرار قبل تحرير نسخة جديدة.',
  ACCESS_POLICY_STATE:'الحالة الحالية لا تسمح بهذا القرار؛ حدّث الصفحة.',
  ACCESS_POLICY_INDEPENDENT_REVIEW_REQUIRED:'يجب أن يعتمد السياسة مسؤول مستقل عن مؤلفها ومرسلها.',
  ACCESS_POLICY_CONTRIBUTOR_CHANGED:'تغيّرت صلاحية أحد معدّي السياسة. أعد إعدادها للمراجعة.',
  ACCESS_POLICY_KEY_CONFLICT:'استُخدم مرجع العملية مع بيانات مختلفة؛ راجع النتيجة قبل إعادة الطلب.',
  ACCESS_POLICY_NOT_PUBLISHED:'اختر إصدار سياسة منشورًا.',
  ACCESS_POLICY_SUBSCRIBED_TENANT:'للمساحة اشتراك مسجل؛ تدار إتاحتها من عقد الاشتراك.',
  ACCESS_TRANSITION_INVALID:'أكمل بيانات الانتقال وأكّد تسجيل الإشعار الداخلي.',
  ACCESS_TRANSITION_ADMIN_REQUIRED:'إعادة ضبط مهلة سبق اعتمادها أو تغيير سياستها تحتاج مراجعة إدارة المنصة.',
  ACCESS_TRANSITION_PREVIEW_CHANGED:'تغيّرت بيانات المساحة. اعرض معاينة أثر جديدة قبل الاعتماد.',
  UNSUBSCRIBED_GRACE_ENDED:'انتهت مهلة السماح لهذه العملية الجديدة. راجع سياسة المساحة أو طلب الاشتراك.'
});
Object.assign(messages, {
  PAYMENT_ORDER_TOTAL_MISMATCH:'مجموع بنود الدفع لا يطابق إجمالي الفاتورة.',
  PAYMENT_STATEMENT_INVALID:'تعذر قراءة كشف الدفع. راجع الصيغة والأعمدة والعملة.',
  PAYMENT_TRIAL_CONFLICT:'تتعارض بيانات تجربة الدفع مع الفاتورة أو السجل السابق.',
  PAYMENT_TRIAL_INVALID:'تحقق من مبلغ وسيناريو تجربة الدفع.',
  PAYMENT_TRIAL_PAYOUT_INVALID:'تحقق من مبلغ صافي التسوية والرسوم في التجربة.',
  PAYMENT_TRIAL_REFUND_INVALID:'مبلغ الاسترداد التجريبي غير صالح لهذا السيناريو.',
  PAYMENT_TRIAL_SIGNATURE_INVALID:'توقيع حدث الدفع التجريبي غير صالح.',
  PAYMENT_TRIAL_SPLIT_INVALID:'مبلغ الدفعة الأولى في الاسترداد المقسم يجب أن يقل عن إجمالي الفاتورة.',
  PRORATION_TARGET_GUARD_INVALID:'بيانات الحماية للباقة المستهدفة غير صالحة. أعد المعاينة.',
  DOWNLOAD_MEASURE_INVALID:'تعذر قياس حجم التنزيل. راجع المصدر والحجم.',
  DOWNLOAD_RECEIPT_UNAVAILABLE:'إيصال تأكيد التنزيل غير متاح أو منتهي الصلاحية.',
  CHAT_ARCHIVE_INPUT_INVALID:'راجع بيانات أرشفة الغرفة وحاول مجددًا.',
  CHAT_CONTINUATION_INVALID:'راجع بيانات استكمال المحادثة والمشاركين.',
  CHAT_CONTINUATION_STALE:'تغيّرت حالة استكمال المحادثة. حدّث الغرفة قبل المتابعة.',
  CHAT_MESSAGE_LIMIT:'وصلت المحادثة إلى الحد الأقصى من الرسائل.',
  CHAT_PARTICIPANT_LIMIT:'وصلت الغرفة إلى الحد الأقصى من المشاركين.',
  CHAT_RECOVERY_INVALID:'راجع بيانات طلب استعادة الكتابة ومدة الموافقة.',
  CHAT_RECOVERY_LIMIT:'بلغت الغرفة حد طلبات استعادة الكتابة.',
  CHAT_RECOVERY_STALE:'تغيّرت حالة طلب الاستعادة أو انقضت مدة الموافقة. حدّث الغرفة.',
  CHAT_REQUEST_KEY_INVALID:'مرجع طلب المحادثة غير صالح. أعد المحاولة.',
  CHAT_SEQUENCE_INVALID:'ترتيب رسائل المحادثة غير صالح. حدّث المحادثة.',
  CHAT_STORAGE_KEY_INVALID:'مرجع مرفق المحادثة غير صالح.',
  GUEST_LINK_CONFLICT:'تعارض في ربط بطاقة الضيف. حدّث الصفحة وراجع الحالة.',
  GUEST_LINK_INVALID:'رمز ربط بطاقة الضيف غير صالح.',
  GUEST_LINK_UNAVAILABLE:'ربط بطاقة الضيف غير متاح حاليًا.',
  GUEST_NOT_FOUND:'بيانات الضيف غير موجودة أو غير متاحة لهذا النطاق.',
  GUEST_TYPES_INVALID:'قائمة فئات الضيوف غير صالحة.',
  GUEST_TYPE_INVALID:'فئة الضيف المختارة غير صالحة.',
  GUEST_VALIDATION_VIEW_INVALID:'طريقة عرض التحقق من الضيف غير صالحة.',
  BILLING_ACTION_INVALID:'إجراء الفوترة غير متاح حاليًا.',
  BILLING_AMOUNT_INVALID:'أدخل مبلغًا صحيحًا موجبًا ضمن النطاق المسموح.',
  BILLING_CANCELLATION_CURSOR_INVALID:'تغيّر سجل الإلغاءات. حدّث القائمة.',
  BILLING_CANCELLATION_TIMING_INVALID:'اختر توقيت إلغاء صالحًا للاشتراك.',
  BILLING_CONFLICT:'تعارض في حالة الفوترة. حدّث البيانات قبل إعادة المحاولة.',
  BILLING_DELEGATE_INVALID:'راجع بيانات مفوّض الفوترة.',
  BILLING_DELEGATE_MODE_INVALID:'اختر نطاق صلاحية صالحًا لمفوّض الفوترة.',
  BILLING_DELEGATE_NOT_FOUND:'مفوّض الفوترة غير موجود في هذه المساحة.',
  BILLING_HISTORY_CURSOR_INVALID:'تغيّر سجل الفوترة. حدّث الصفحة.',
  BILLING_HISTORY_LIMIT_INVALID:'عدد العناصر المطلوب في سجل الفوترة غير صالح.',
  BILLING_KEY_INVALID:'مرجع عملية الفوترة غير صالح.',
  BILLING_PARTY_COUNTRY_INVALID:'اختر رمز دولة صالحًا لبيانات طرف الفوترة.',
  TAX_DRAFT_INVALID:'راجع بيانات مسودة الضريبة وبنودها.',
  SUPPORT_ASSIGNEE_INVALID:'المسؤول المختار غير مؤهل لإسناد التذكرة.',
  SUPPORT_AUTOMATION_ASSIGNEE_INVALID:'مسؤول الأتمتة المختار غير صالح.',
  SUPPORT_AUTOMATION_DELAY_INVALID:'مدة تأخير أتمتة الدعم غير صالحة.',
  SUPPORT_AUTOMATION_ENABLED_INVALID:'حالة تفعيل أتمتة الدعم غير صالحة.',
  SUPPORT_AUTOMATION_LIMIT_INVALID:'حد أتمتة الدعم غير صالح.',
  SUPPORT_AUTOMATION_REVISION_INVALID:'حدّث إعدادات أتمتة الدعم قبل الحفظ.',
  SUPPORT_CHANGE_REQUIRED:'أجرِ تعديلًا واحدًا على الأقل قبل حفظ التذكرة.',
  SUPPORT_DUE_AT_INVALID:'اختر موعد استحقاق صالحًا للتذكرة.',
  SUPPORT_KIND_INVALID:'اختر نوع طلب دعم صالحًا.',
  SUPPORT_OWNER_REQUIRED:'يتطلب هذا الإجراء صلاحية مالك المساحة.',
  SUPPORT_POLICY_TICKETS_INVALID:'راجع حدود تذاكر الدعم في السياسة.',
  SUPPORT_PRIORITY_INVALID:'اختر أولوية صالحة للتذكرة.',
  ACCOUNT_NOT_FOUND:'الحساب غير موجود أو غير متاح.',
  ACCOUNT_REQUEST_EXPIRY_INVALID:'تاريخ انتهاء طلب الحساب غير صالح.',
  ACCOUNT_REQUEST_KEY_INVALID:'مرجع طلب الحساب غير صالح.',
  ACCOUNT_REQUEST_ROLE_INVALID:'الدور المطلوب في طلب الحساب غير صالح.',
  ACCOUNT_REQUEST_SCOPE_INVALID:'نطاق طلب الحساب غير صالح.'
});
Object.assign(messages, {
  AD_CAMPAIGN_ACTION_INVALID:'إجراء الحملة الإعلانية غير متاح حاليًا.',
  AD_CAMPAIGN_REFRESH_REQUIRED:'تغيّرت بيانات الحملة. أعد تحميل الصفحة قبل المتابعة.',
  AD_NOT_FOUND:'الإعلان غير موجود أو غير متاح.',
  TENANT_AUDIT_ACTION_INVALID:'إجراء التدقيق المطلوب غير صالح.',
  TENANT_AUDIT_CURSOR_INVALID:'تغيّر سجل التدقيق. حدّث القائمة.',
  TENANT_CLOSURE_INVALID:'راجع بيانات إغلاق المساحة ومدة الاحتفاظ.',
  TENANT_HOLD_INVALID:'راجع حالة الحجز القانوني للمساحة.',
  TENANT_REQUEST_KEY_INVALID:'مرجع طلب المساحة غير صالح.',
  TENANT_REQUIRED:'اختر مساحة عمل صالحة أولًا.',
  OWNER_RECOVERY_SUCCESSOR_REQUIRED:'اختر حسابًا خلفًا مؤهلًا لإتمام استعادة الملكية.',
  AUDIT_EXPORT_ACCOUNT_UNAVAILABLE:'الحساب المطلوب غير متاح لتجهيز التصدير.',
  AUDIT_EXPORT_ACTOR_INVALID:'معرّف المنفّذ في مرشح التصدير غير صالح.',
  AUDIT_EXPORT_ARTIFACT_INVALID:'ملف التصدير غير صالح أو تالف.',
  AUDIT_EXPORT_ARTIFACT_UNAVAILABLE:'ملف التصدير غير متاح حاليًا.',
  AUDIT_EXPORT_NOT_FOUND:'مهمة التصدير غير موجودة أو غير متاحة.',
  AUDIT_EXPORT_REQUEST_CONFLICT:'سبق استخدام مرجع التصدير بمرشحات مختلفة.',
  AUDIT_EXPORT_REQUEST_KEY_INVALID:'مرجع طلب التصدير غير صالح.',
  AUDIT_EXPORT_STATE_CONFLICT:'تغيّرت حالة مهمة التصدير. حدّث القائمة.',
  AUDIT_EXPORT_TTL_INVALID:'مدة صلاحية ملف التصدير خارج النطاق المسموح.',
  CHANNEL_INVALID:'اختر قناة اتصال صالحة.',
  DEVICE_CHECKPOINTS_INVALID:'نقاط التحقق الخاصة بالطرفية غير صالحة.',
  DEVICE_KIOSK_BOOLEAN_REQUIRED:'حدد وضع الكشك بقيمة نعم أو لا.',
  DEVICE_METADATA_INVALID:'بيانات الطرفية الإضافية غير صالحة.',
  DEVICE_NOT_FOUND:'الطرفية غير موجودة أو غير متاحة.',
  DEVICE_PENDING_INVALID:'بيانات الطرفية المعلّقة غير صالحة.',
  DEVICE_REQUEST_KEY_INVALID:'مرجع طلب الطرفية غير صالح.',
  DEVICE_SHIFT_WINDOW_INVALID:'نافذة عمل الطرفية غير صالحة.',
  DEVICE_SITE_INVALID:'الموقع المرتبط بالطرفية غير صالح.',
  DEVICE_STATUS_INVALID:'حالة الطرفية المختارة غير صالحة.',
  DEVICE_TOKEN_INVALID:'رمز اعتماد الطرفية غير صالح أو منتهٍ.',
  EXPORT_FORMAT_INVALID:'صيغة التصدير المطلوبة غير مدعومة.',
  EXPORT_INPUT_INVALID:'مدخلات التصدير غير صالحة.',
  EXPORT_INSERT_CONFLICT:'تعارض أثناء تسجيل مهمة التصدير. أعد المحاولة.',
  PLAN_ACCESS_POLICY_INVALID:'سياسة الوصول في الباقة غير صالحة.',
  PLAN_ACCESS_POLICY_REQUIRED:'حدد سياسة الوصول للباقة قبل الحفظ.',
  PLAN_CODE_INVALID:'رمز الباقة غير صالح.',
  PLAN_DEFINITION_INVALID:'تعريف الباقة غير صالح. راجع الحدود والخصائص.',
  PLAN_FEATURE_INVALID:'ميزة الباقة المحددة غير مدعومة.',
  PLAN_LIMIT_INVALID:'حد الموارد في الباقة يجب أن يكون عددًا صحيحًا غير سالب.',
  PLAN_NAME_INVALID:'أدخل اسمًا صالحًا للباقة.',
  PLAN_NOT_FOUND:'الباقة المطلوبة غير موجودة.',
  PLAN_PRICE_INVALID:'سعر الباقة أو عملتها غير صالحين.',
  PLAN_PRORATION_POLICY_REQUIRED:'حدد سياسة الاحتساب النسبي للباقة قبل الحفظ.',
  RENEWAL_WORKER_CONSENT_INVALID:'موافقة عامل التجديد غير صالحة.',
  RENEWAL_WORKER_CURSOR_INVALID:'مؤشر مسح عامل التجديد غير صالح.',
  RENEWAL_WORKER_LIMIT_INVALID:'حد دفعة عامل التجديد خارج النطاق المسموح.',
  RENEWAL_WORKER_MODE_INVALID:'وضع تشغيل عامل التجديد غير صالح.',
  SELF_CERTIFICATE_BRANDING_REQUIRED:'أكمل بيانات الهوية البصرية للشهادة قبل المتابعة.',
  SELF_CERTIFICATE_OWNER_CHAIN_INVALID:'سلسلة ملكية الشهادة غير صالحة.',
  SELF_CERTIFICATE_QUEUE_TIMESTAMP_INVALID:'توقيت صف معالجة الشهادة غير صالح.'
});
Object.assign(messages, {
  CERTIFICATE_ALIGNMENT_INVALID:'محاذاة العنصر في قالب الشهادة غير صالحة.',
  CERTIFICATE_CAPABILITY_UNAVAILABLE:'إمكانية معالجة الشهادات غير متاحة حاليًا.',
  CERTIFICATE_COLOR_INVALID:'لون العنصر في الشهادة غير صالح.',
  CERTIFICATE_DESIGN_INVALID:'تصميم قالب الشهادة غير صالح.',
  CERTIFICATE_DESIGN_SIZE_LIMIT:'تجاوز حجم تصميم الشهادة الحد المسموح.',
  CERTIFICATE_DUPLICATE_IN_FILE:'يوجد سجل مكرر داخل ملف استيراد الشهادات.',
  CERTIFICATE_EXPIRY_INVALID:'تاريخ انتهاء صلاحية الشهادة غير صالح.',
  CERTIFICATE_FONT_INVALID:'ملف الخط المستخدم في الشهادة غير صالح.',
  CERTIFICATE_FONT_VERSION_UNAVAILABLE:'نسخة الخط المحددة غير متاحة حاليًا.',
  CERTIFICATE_IMAGE_INVALID:'الصورة المرفقة في الشهادة غير صالحة.',
  CERTIFICATE_IMAGE_LIMIT:'تجاوزت صور الشهادة الحد المسموح.',
  CERTIFICATE_IMPORT_INVALID:'ملف استيراد بيانات الشهادات غير صالح.',
  CERTIFICATE_ISOLATION_UNAVAILABLE:'بيئة عزل معالجة الشهادات غير متاحة حاليًا.',
  CERTIFICATE_KEYS_UNAVAILABLE:'مفاتيح توقيع الشهادات غير متاحة.',
  CERTIFICATE_KEY_VERSION_UNAVAILABLE:'إصدار مفتاح الشهادة غير متاح.',
  CERTIFICATE_LAYERS_INVALID:'طبقات قالب الشهادة غير صالحة.',
  CERTIFICATE_LAYER_INVALID:'إعداد إحدى طبقات الشهادة غير صالح.',
  CERTIFICATE_METRIC_AMOUNT_INVALID:'قيمة مقياس الشهادات غير صالحة.',
  CERTIFICATE_METRIC_GAUGE_INVALID:'مؤشر قياس الشهادات غير صالح.',
  CERTIFICATE_METRIC_STAGE_INVALID:'مرحلة قياس الشهادات غير صالحة.',
  CERTIFICATE_PAGE_INVALID:'صفحة عرض الشهادات غير صالحة.',
  CERTIFICATE_PILOT_SCOPE_INVALID:'نطاق التجربة المحدودة للشهادات غير صالح.',
  CERTIFICATE_QR_INVALID:'إعداد رمز QR داخل الشهادة غير صالح.',
  CERTIFICATE_RENDER_EXECUTOR_INVALID:'منفّذ تصيير الشهادات غير صالح.',
  CERTIFICATE_RENDER_SIZE_LIMIT:'تجاوز حجم الشهادة المُصيّرة الحد المسموح.',
  CERTIFICATE_RENDER_UNAVAILABLE:'خدمة تصيير الشهادات غير متاحة حاليًا.',
  CERTIFICATE_RESOURCE_UNAVAILABLE:'أحد موارد قالب الشهادة غير متاح.',
  CERTIFICATE_SANDBOX_UNAVAILABLE:'بيئة التشغيل المعزولة للشهادات غير متاحة.',
  CERTIFICATE_STATE_UNAVAILABLE:'حالة الشهادة غير متاحة حاليًا.',
  CERTIFICATE_STORAGE_UNAVAILABLE:'تخزين ملفات الشهادات غير متاح حاليًا.',
  CERTIFICATE_TEMPLATE_NOT_FOUND:'قالب الشهادة غير موجود أو غير متاح.',
  CERTIFICATE_TIMEZONE_INVALID:'المنطقة الزمنية لتاريخ الشهادة غير صالحة.',
  CERTIFICATE_WORKERS_UNAVAILABLE:'عمال معالجة الشهادات غير متاحين حاليًا.',
  METADATA_APPROVAL_PARTY_REQUIRED:'يتطلب الاعتماد تحديد جهة اعتماد مستقلة.',
  METADATA_APPROVAL_UNAVAILABLE:'خدمة اعتماد التعريفات غير متاحة حاليًا.',
  METADATA_AUTHORITY_LIMIT:'بلغت حدود صلاحيات التعريف الحد الأقصى.',
  METADATA_CODE_INVALID:'رمز التعريف أو الحقل غير صالح.',
  METADATA_COLUMNS_INVALID:'أعمدة العرض المحددة غير صالحة.',
  METADATA_COMMAND_INVALID:'الأمر المطلوب على السجل غير صالح.',
  METADATA_CONTEXT_INVALID:'سياق البيانات التعريفية غير صالح.',
  METADATA_CONTRIBUTOR_LIMIT:'تجاوز عدد المساهمين الحد المسموح.',
  METADATA_DECISION_INVALID:'القرار المحدد غير صالح لهذه المرحلة.',
  METADATA_DEFINITION_LIMIT:'بلغ عدد التعريفات الحد الأقصى المسموح.',
  METADATA_DEFINITION_UNAVAILABLE:'تعريف البيانات غير متاح حاليًا.',
  METADATA_DUPLICATE_KEY:'يوجد مفتاح مكرر في التعريف أو السجل.',
  METADATA_FIELD_INVALID:'إعداد أحد الحقول غير صالح.',
  METADATA_FIELD_TYPE_INVALID:'نوع الحقل المحدد غير مدعوم.',
  METADATA_INITIAL_STATE_INVALID:'الحالة الابتدائية للسجل غير صالحة.',
  METADATA_INPUT_INVALID:'مدخلات البيانات غير صالحة. راجع الحقول المطلوبة.',
  METADATA_INVENTORY_LIMIT:'بلغ جرد السجلات الحد الأقصى المسموح.',
  METADATA_KEY_INVALID:'مفتاح السجل أو الحقل غير صالح.',
  METADATA_LABEL_INVALID:'تسمية الحقل غير صالحة.',
  METADATA_NOTE_INVALID:'نص الملاحظة غير صالح أو يتجاوز الطول المسموح.',
  METADATA_NUMBERING_INVALID:'إعداد ترقيم السجلات غير صالح.',
  METADATA_OPTION_INVALID:'أحد خيارات القائمة غير صالح.',
  METADATA_OWNER_REQUIRED:'يتطلب هذا الإجراء صلاحية مالك المساحة.',
  METADATA_PAGE_INVALID:'صفحة عرض السجلات غير صالحة.',
  METADATA_PERMISSION_DENIED:'لا تملك صلاحية تنفيذ هذا الإجراء على السجل.',
  METADATA_PRINCIPAL_UNAVAILABLE:'الحساب المطلوب غير متاح حاليًا.',
  METADATA_QUERY_INVALID:'معاملات البحث أو التصفية غير صالحة.',
  METADATA_REASON_REQUIRED:'أدخل سببًا واضحًا قبل تنفيذ هذا الإجراء.',
  METADATA_REFERENCE_DEFINITION_REQUIRED:'حدد تعريف المرجع المرتبط أولًا.',
  METADATA_REFERENCE_DEFINITION_UNAVAILABLE:'تعريف المرجع المرتبط غير متاح.',
  METADATA_REFERENCE_FORBIDDEN:'لا تملك صلاحية الربط بهذا المرجع.',
  METADATA_REQUEST_KEY_CONFLICT:'سبق استخدام مرجع الطلب ببيانات مختلفة.',
  METADATA_REQUEST_KEY_INVALID:'مرجع طلب البيانات غير صالح.',
  METADATA_REVIEWER_NOT_REQUIRED:'هذا الإجراء لا يتطلب مراجعًا إضافيًا.',
  METADATA_REVIEWER_REQUIRED:'اختر مراجعًا مستقلًا لإرسال الطلب.',
  METADATA_REVIEW_LIMIT:'بلغ عدد المراجعات الحد الأقصى المسموح.',
  METADATA_REVIEW_NOT_PENDING:'هذه المراجعة ليست بانتظار قرار.',
  METADATA_REVISION_INVALID:'تغيّر إصدار التعريف أو السجل. حدّث الصفحة.',
  METADATA_ROLES_INVALID:'الأدوار المحددة غير صالحة.',
  METADATA_SCHEMA_LIMIT:'تجاوز المخطط الحد الأقصى للحقول أو الحجم.',
  METADATA_SCHEMA_UNAVAILABLE:'مخطط البيانات غير متاح حاليًا.',
  METADATA_SECTION_INVALID:'توزيع الأقسام غير صالح.',
  METADATA_STATE_INVALID:'حالة السجل المحددة غير صالحة.',
  METADATA_STORED_RECORD_INVALID:'تعذر قراءة السجل المحفوظ بصيغة صالحة.',
  METADATA_STORED_SCHEMA_INVALID:'تعذر قراءة المخطط المحفوظ بصيغة صالحة.',
  METADATA_TENANT_UNAVAILABLE:'المساحة غير متاحة حاليًا للبيانات التعريفية.',
  METADATA_TEXT_INVALID:'النص المدخل غير صالح أو يتجاوز الطول المسموح.',
  METADATA_TITLE_FIELD_INVALID:'حقل العنوان المحدد غير صالح.',
  METADATA_TRANSITION_FORBIDDEN:'الانتقال إلى هذه الحالة غير مسموح لدورك.',
  METADATA_TRANSITION_INVALID:'الانتقال المطلوب بين الحالات غير صالح.',
  METADATA_TRANSITION_UNAVAILABLE:'الانتقال المطلوب غير متاح في الحالة الحالية.',
  METADATA_VALUES_INVALID:'قيم الحقول المرسلة غير صالحة.',
  METADATA_VALUE_INVALID:'إحدى القيم المدخلة غير صالحة.',
  METADATA_VERSION_LIMIT:'بلغ عدد إصدارات التعريف الحد الأقصى.',
  METADATA_VERSION_NOT_FOUND:'الإصدار المطلوب غير موجود.',
  METADATA_WORKFLOW_ROLE_REQUIRED:'التصويت على هذا الفرع يتطلب إسناد الدور المخصص أو القسم المرتبط به.'
});
Object.assign(messages, {
  ACCESS_CONTROL_INVALID:'إعداد صلاحيات الوصول غير صالح.',
  ACCESS_DENIED:'تم رفض الوصول لهذا المورد.',
  ACCESS_POLICY_OPERATION_INVALID:'العملية المحددة في سياسة الوصول غير صالحة.',
  ACCESS_REQUEST_NOT_FOUND:'طلب الوصول غير موجود أو غير متاح.',
  ASSET_KEY_INVALID:'مفتاح الأصل غير صالح.',
  ASSET_KIND_INVALID:'نوع الأصل المحدد غير مدعوم.',
  ASSET_OWNER_MISMATCH:'ملكية الأصل لا تطابق الحساب أو المساحة الحالية.',
  ASSET_PROCESS_ISOLATION_UNAVAILABLE:'بيئة عزل معالجة الأصول غير متاحة حاليًا.',
  ASSET_PROCESS_UNAVAILABLE:'عملية معالجة الأصول غير متاحة حاليًا.',
  ASSET_RESOURCE_LIMIT:'تجاوز الأصل حدود الموارد المسموح بها.',
  ASSET_STORAGE_UNAVAILABLE:'مساحة تخزين الأصول غير متاحة حاليًا.',
  ASSIGNMENT_NOT_FOUND:'التكليف غير موجود أو غير متاح.',
  ASSIGNMENT_STATUS_INVALID:'حالة التكليف المحددة غير صالحة.',
  ASSIGNMENT_WINDOW_INVALID:'نافذة وقت التكليف غير صالحة.',
  BILLING_PARTY_CURSOR_INVALID:'تغيّرت قائمة أطراف الفوترة. حدّث الصفحة.',
  BILLING_PARTY_EMAIL_INVALID:'أدخل بريدًا إلكترونيًا صالحًا لطرف الفوترة.',
  BILLING_PARTY_FIELD_INVALID:'راجع الحقل المحدد في بيانات طرف الفوترة.',
  BILLING_PARTY_IDEMPOTENCY_CONFLICT:'سبق إرسال بيانات طرف الفوترة بمحتوى مختلف.',
  BILLING_PARTY_INVALID:'راجع بيانات طرف الفوترة وأكمل الحقول المطلوبة.',
  BILLING_PARTY_KIND_INVALID:'اختر نوع طرف فوترة صالحًا.',
  BILLING_PARTY_LIMIT_INVALID:'الحد المطلوب لصفحة أطراف الفوترة غير صالح.',
  BILLING_PARTY_NAME_REQUIRED:'أدخل اسم طرف الفوترة.',
  BILLING_PREVIEW_ACTION_INVALID:'إجراء معاينة الفوترة غير صالح.',
  BILLING_STATE_CONFLICT:'تغيّرت حالة الفوترة. حدّث الصفحة قبل المتابعة.',
  BRANDING_ASSET_UNAVAILABLE:'أصل الهوية البصرية غير متاح حاليًا.',
  BRANDING_FONT_UNAVAILABLE:'خط الهوية البصرية غير متاح حاليًا.',
  BRANDING_MANIFEST_INVALID:'بيان الهوية البصرية غير صالح.',
  BRANDING_PROFILE_UNAVAILABLE:'ملف الهوية البصرية غير متاح حاليًا.',
  CSV_COLUMN_INVALID:'أحد أعمدة ملف CSV غير صالح.',
  CSV_LIMIT:'تجاوز ملف CSV الحد الأقصى المسموح به.',
  CSV_PROFILE_INVALID:'إعداد قراءة ملف CSV غير صالح.',
  CSV_ROW_INVALID:'أحد صفوف ملف CSV غير صالح.',
  CSV_SCOPE_INVALID:'نطاق ملف CSV غير مطابق للمطلوب.',
  DUPLICATE_OPTION:'يوجد خيار مكرر؛ احذف التكرار قبل الحفظ.',
  DUPLICATE_OR_EMPTY_HEADERS:'توجد عناوين أعمدة مكررة أو فارغة في الملف.',
  DUPLICATE_SHEET:'يوجد اسم ورقة مكرر داخل الملف.',
  EVENT_CHANNEL_INTENT_NOT_FOUND:'طلب إرسال إشعار الفعالية غير موجود.',
  EVENT_NOT_FOUND:'الفعالية المطلوبة غير موجودة.',
  EVENT_REQUIRED:'حدد الفعالية أولًا.',
  EVIDENCE_CONFIRMATION_REQUIRED:'يلزم تأكيد صحة الإثبات قبل المتابعة.',
  EVIDENCE_LIMIT:'بلغت مساحة الإثباتات الحد الأقصى المسموح.',
  EVIDENCE_NOT_FOUND:'الإثبات المطلوب غير موجود أو غير متاح.',
  FONT_CATALOG_UNAVAILABLE:'دليل الخطوط غير متاح حاليًا.',
  FONT_FILE_UNAVAILABLE:'ملف الخط غير متاح حاليًا.',
  FONT_MANIFEST_INVALID:'بيان الخط غير صالح.',
  FONT_SIZE_INVALID:'حجم الخط خارج النطاق المسموح.',
  FONT_UNAVAILABLE:'الخط المختار غير متاح حاليًا.',
  IMPORT_BASE64_INVALID:'ترميز الملف المرفوع غير صالح.',
  IMPORT_CSV_OR_XLSX_REQUIRED:'ارفع ملف CSV أو XLSX صالحًا.',
  IMPORT_NOT_FOUND:'عملية الاستيراد غير موجودة.',
  IMPORT_TOTAL_LIMIT:'تجاوز حجم الاستيراد الكلي الحد المسموح.',
  INVALID_ANALYTICS_LOCAL_ROUTES:'إعداد المسارات المحلية للتحليلات غير صالح.',
  INVALID_CERTIFICATE_STORAGE_RESERVE:'إعداد السعة المحجوزة لتخزين الشهادات غير صالح.',
  INVALID_PUBLIC_ORIGIN:'عنوان الأصل العام غير صالح.',
  INVALID_PUBLIC_SITE_ORIGIN:'عنوان أصل الموقع العام غير صالح.',
  INVALID_PUBLIC_PATH_PREFIX:'بادئة المسار العام غير صالحة.',
  INVALID_SELF_CERTIFICATE_RENDER_CONCURRENCY:'حد التوازي لتصيير الشهادات غير صالح.',
  INVALID_SELF_CERTIFICATE_WORKERS:'عدد عمال الشهادات غير صالح.',
  KEY_DIRECTORY_SYMLINK_FORBIDDEN:'لا يُسمح باستخدام رابط رمزي لمجلد المفاتيح.',
  KEY_FILE_LIMIT:'تجاوز عدد ملفات المفاتيح الحد المسموح.',
  KEY_FILE_SYMLINK_FORBIDDEN:'لا يُسمح باستخدام رابط رمزي لملف المفتاح.',
  KEY_LENGTH_INVALID:'طول المفتاح غير صالح.',
  KEY_VERSION_INVALID:'إصدار المفتاح غير صالح.',
  MEDIA_CONFIRM_REQUIRED:'يلزم تأكيد حفظ الوسائط قبل المتابعة.',
  MEDIA_CONTENT_MISMATCH:'محتوى الملف لا يطابق نوع الوسائط المحدد.',
  MEDIA_DIRECTORY_INVALID:'مجلد الوسائط غير صالح.',
  MEDIA_NAME_INVALID:'اسم ملف الوسائط غير صالح.',
  MEDIA_NOT_FOUND:'ملف الوسائط غير موجود.',
  MESSAGING_KEY_REF_INVALID:'مرجع مفتاح الرسائل غير صالح.',
  MESSAGING_SETTINGS_INVALID:'راجع إعدادات الرسائل وأكمل القيم المطلوبة.',
  MESSAGING_URL_INVALID:'رابط بوابة الرسائل غير صالح.',
  REMINDER_CURSOR_INVALID:'تغيّر سجل التذكيرات. حدّث القائمة.',
  REMINDER_KEY_INVALID:'مرجع التذكير غير صالح.',
  REMINDER_LIMIT_INVALID:'حد صفحة التذكيرات غير صالح.',
  REMINDER_MODE_INVALID:'وضع التذكير المختار غير صالح.',
  REMINDER_REVISION_INVALID:'تغيّر إصدار التذكير. حدّث الصفحة.',
  RENDER_CHANNEL_CLOSED:'قناة التصيير مغلقة حاليًا.',
  RENDER_CHANNEL_LIMIT:'بلغت قناة التصيير الحد الأقصى.',
  RENDER_CHANNEL_UNAVAILABLE:'قناة التصيير غير متاحة حاليًا.',
  RENDER_SUPERVISOR_THREADS_FORBIDDEN:'تكوين خيوط مشرف التصيير غير مسموح.',
  SHARED_AUTHORIZATION_FORBIDDEN:'التفويض المشترك غير مسموح لهذا الإجراء.',
  SHARED_AUTHORIZATION_MODE_INVALID:'وضع التفويض المشترك غير صالح.',
  SHARED_AUTHORIZATION_PROVIDER_REQUIRED:'حدد مزود التفويض المشترك أولًا.',
  SHARED_AUTHORIZATION_UNAVAILABLE:'خدمة التفويض المشترك غير متاحة حاليًا.',
  SHARED_STRING_INVALID:'نص مشترك غير صالح داخل الملف.',
  SHARED_STRING_LIMIT:'تجاوز عدد النصوص المشتركة في الملف الحد المسموح.',
  SUPPORT_RATING_COMMENT_INVALID:'تعليق التقييم يتجاوز الطول المسموح أو غير صالح.',
  SUPPORT_RATING_INVALID:'اختر تقييم دعم صالحًا.',
  SUPPORT_REQUEST_KEY_INVALID:'مرجع طلب الدعم غير صالح.',
  SUPPORT_STATE_INVALID:'حالة تذكرة الدعم المختارة غير صالحة.',
  SUPPORT_TEXT_INVALID:'راجع نص تذكرة الدعم وأكمل المطلوب.',
  SUPPORT_TICKET_NOT_FOUND:'تذكرة الدعم غير موجودة أو غير متاحة.',
  USAGE_AMOUNT_INVALID:'قيمة الاستخدام يجب أن تكون عددًا صحيحًا موجبًا.',
  USAGE_CURSOR_INVALID:'تغيّر سجل الاستخدام. حدّث القائمة.',
  USAGE_PAGE_INVALID:'حد صفحة الاستخدام غير صالح.',
  USAGE_STORAGE_CATEGORY_INVALID:'صنف التخزين المطلوب غير صالح.',
  USAGE_STORAGE_PAGE_INVALID:'صفحة جرد التخزين غير صالحة.'
});
Object.assign(messages, {
  ACCEPTANCE_UNAVAILABLE:'بيئة التحقق أو القبول غير متاحة حاليًا.',
  ADMISSION_REGISTRATION_REQUIRED:'يلزم إتمام تسجيل الضيف قبل السماح بالدخول.',
  ANALYTICS_SCHEDULE_BATCH_INVALID:'حجم دفعة جدولة التحليلات غير صالح.',
  ANALYTICS_TIME_INVALID:'توقيت التحليلات المحدد غير صالح.',
  ANDROID_PREVIEW_UNAVAILABLE:'معاينة تطبيق Android غير متاحة حاليًا.',
  ANDROID_SECURITY_REVIEW_REQUIRED:'يتطلب إصدار Android مراجعة أمنية قبل المتابعة.',
  ANSWERS_INVALID:'الإجابات المرسلة غير صالحة أو غير مكتملة.',
  AUTHORITY_GENERATION_LIMIT:'بلغت سلسلة تحديث الصلاحيات الحد الأقصى.',
  BACKGROUND_DIMENSIONS_INVALID:'أبعاد صورة الخلفية غير صالحة.',
  BANK_MATCH_INVALID_SOURCE:'مصدر المطابقة البنكية غير صالح.',
  BOOLEAN_INVALID:'القيمة يجب أن تكون نعم أو لا.',
  BRANCH_RULE_INVALID:'قاعدة التفرّع الشرطي غير صالحة.',
  BROWSER_INPUT_INVALID:'مدخلات المتصفح غير صالحة.',
  CAPACITY_INVALID:'قيمة السعة المدخلة غير صالحة.',
  CELL_LIMIT:'تجاوز عدد خلايا الملف الحد المسموح.',
  CELL_REFERENCE_INVALID:'مرجع الخلية داخل الملف غير صالح.',
  CHECKPOINT_GUEST_TYPES_INVALID:'فئات الضيوف المسموحة لنقطة التحقق غير صالحة.',
  CHECKPOINT_INVALID:'إعداد نقطة التحقق غير صالح.',
  COLUMN_LIMIT_OR_DUPLICATE:'تجاوز عدد الأعمدة الحد المسموح أو يوجد عمود مكرر.',
  COMMITTEE_ROLE_INVALID:'دور اللجنة المحدد غير صالح.',
  CONFIG_REQUIRED:'يلزم استكمال إعدادات التهيئة أولًا.',
  CONTACT_CHANNEL_INVALID:'قناة التواصل المحددة غير صالحة.',
  CONTENT_LENGTH_INVALID:'حجم المحتوى المرسل غير صالح.',
  COUNTRY_CODE_INVALID:'رمز الدولة غير صالح.',
  CSRF_REQUIRED:'رمز الحماية (CSRF) مفقود. أعد تحميل الصفحة.',
  DATABASE_UNAVAILABLE:'قاعدة البيانات غير متاحة حاليًا.',
  DATA_SHEET_REQUIRED:'يلزم وجود ورقة بيانات صالحة داخل الملف.',
  DESIGN_CONFIG_INVALID:'إعدادات التصميم غير صالحة.',
  DEVICE_TOKEN_REQUIRED:'رمز اعتماد الطرفية مطلوب.',
  DEVICE_TYPE_INVALID:'نوع الطرفية المحدد غير صالح.',
  ENABLED_BOOLEAN_REQUIRED:'حدد حالة التفعيل بقيمة نعم أو لا.',
  ENTITLEMENT_NOT_FOUND:'الاستحقاق المطلوب غير موجود.',
  ENTRY_MODE_INVALID:'وضع الدخول المحدد غير صالح.',
  FORBIDDEN_EVENT_PERMISSION:'لا تملك صلاحية تنفيذ هذا الإجراء في الفعالية.',
  FORM_NOT_FOUND:'النموذج المطلوب غير موجود.',
  HOST_INVALID:'اسم المضيف غير صالح.',
  IDEMPOTENCY_BODY_CONFLICT:'سبق إرسال مرجع العملية ببيانات مختلفة.',
  IMAGE_COLOR_PROFILE_INVALID:'ملف تعريف ألوان الصورة غير صالح.',
  INTEGER_REQUIRED:'يلزم إدخال عدد صحيح.',
  INVOICE_NOT_FOUND:'الفاتورة المطلوبة غير موجودة.',
  JOURNAL_TEMPLATE_LINE_INVALID:'سطر قالب القيد المحاسبي غير صالح.',
  KEYS_INVALID:'المفاتيح المدخلة غير صالحة.',
  LAYOUT_SNAPSHOT_INVALID:'لقطة تخطيط الصفحة غير صالحة.',
  LINK_INPUT_INVALID:'بيانات الرابط المدخلة غير صالحة.',
  LINK_STATE_INVALID:'حالة الرابط غير صالحة.',
  MATRIX_ROWS_LIMIT:'تجاوز عدد صفوف المصفوفة الحد المسموح.',
  MEMBERSHIP_NOT_FOUND:'العضوية المطلوبة غير موجودة.',
  MEMBERSHIP_ROLE_INVALID:'دور العضوية المحدد غير صالح.',
  NUMBER_INVALID:'أدخل رقمًا صالحًا.',
  OPTIONS_LIMIT:'تجاوز عدد الخيارات الحد المسموح.',
  ORGANIZATION_NOT_FOUND:'المؤسسة المطلوبة غير موجودة.',
  ORIGIN_FORBIDDEN:'مصدر الطلب غير مسموح به.',
  PAGINATION_INVALID:'معاملات تقسيم الصفحات غير صالحة.',
  PARTICIPANT_INPUT_INVALID:'بيانات المشارك المدخلة غير صالحة.',
  PARTICIPATION_NOT_FOUND:'سجل المشاركة غير موجود.',
  PASS_TOKEN_INVALID:'رمز بطاقة الدخول غير صالح.',
  PDF_INVALID:'ملف PDF غير صالح أو تالف.',
  PDF_PAGE_INVALID:'صفحة ملف PDF المحددة غير صالحة.',
  PERSON_ACCOUNT_CONFLICT:'يتعارض هذا الشخص مع حساب دخول مرتبط.',
  PERSON_NOT_FOUND:'سجل الشخص غير موجود.',
  PLAN_REVISION_CONFLICT:'تغيّر إصدار الباقة. حدّث الصفحة قبل الحفظ.',
  PLAN_REVISION_INVALID:'رقم إصدار الباقة غير صالح.',
  PLAN_STORAGE_SCOPE_INVALID:'نطاق التخزين المحدد في الباقة غير صالح.',
  POLL_CHANGED_REFRESH_REQUIRED:'تغيّر الاستطلاع منذ فتحه. حدّث الصفحة قبل التصويت.',
  POLL_NOT_FOUND:'الاستطلاع المطلوب غير موجود.',
  POSTGRES_REQUIRED:'تتطلب هذه العملية قاعدة بيانات PostgreSQL.',
  PREFERENCES_INVALID:'تفضيلات الحساب المدخلة غير صالحة.',
  PREFLIGHT_LIMIT_INVALID:'حد فحص الجاهزية غير صالح.',
  PREVIEW_INPUT_INVALID:'مدخلات المعاينة غير صالحة.',
  PREVIEW_WRITES_FORBIDDEN:'لا يُسمح بالكتابة أو التعديل في وضع المعاينة.',
  QUEUE_STALE:'تغيّرت حالة قائمة الانتظار. حدّث الصفحة.',
  QUIZ_CORRECT_REQUIRED:'حدد الإجابة الصحيحة لسؤال الاختبار.',
  QUOTA_RESOURCE_INVALID:'المورد المحدد في الحصة غير صالح.',
  RATING_CRITERIA_INVALID:'معايير التقييم المدخلة غير صالحة.',
  RECORD_KIND_INVALID:'نوع السجل المحدد غير صالح.',
  RECT_INVALID:'إحداثيات أو أبعاد المستطيل غير صالحة.',
  REFUND_SOURCE_INVALID:'مصدر الاسترداد المحدد غير صالح.',
  REFUND_TOTAL_CONFLICT:'تعارض في إجمالي المبالغ المستردة. حدّث السجل.',
  REGISTRATION_MODE_INVALID:'وضع التسجيل المحدد غير صالح.',
  RELATIONSHIP_PATH_INVALID:'مسار العلاقة المحدد غير صالح.',
  RENDERER_VERSION_UNAVAILABLE:'إصدار محرك التصيير غير متاح حاليًا.',
  REQUESTED_ROLE_INVALID:'الدور المطلوب غير صالح.',
  REQUEST_NONCE_INVALID:'رمز عدم التكرار للطلب غير صالح.',
  REQUEST_OWNER_CHAIN_INVALID:'سلسلة ملكية الطلب غير صالحة.',
  REQUEST_STATUS_INVALID:'حالة الطلب المحددة غير صالحة.',
  REVIEW_DECISION_INVALID:'قرار المراجعة غير صالح.',
  REVISION_UNAVAILABLE:'الإصدار المطلوب غير متاح حاليًا.',
  ROOT_INVALID:'المسار الجذري المحدد غير صالح.',
  ROW_LIMIT_OR_ORDER:'تجاوز عدد الصفوف الحد المسموح أو ترتيبها غير صالح.',
  RSVP_RESPONSE_INVALID:'استجابة الدعوة غير صالحة.',
  SCALE_INVALID:'قيمة المقياس المحددة غير صالحة.',
  SCAN_MODE_INVALID:'وضع المسح الضوئي غير صالح.',
  SCAN_OBJECT_REQUIRED:'يلزم تمرير بيانات عملية المسح كاملة.',
  SECTIONS_INVALID:'إعدادات أقسام الصفحة غير صالحة.',
  SELECTION_MAX_EXCEEDED:'تجاوز عدد الاختيارات الحد الأقصى المسموح.',
  SELECTION_RANGE_INVALID:'نطاق الاختيارات المحدد غير صالح.',
  SETTLEMENT_SOURCE_REQUIRED:'يلزم تحديد مصدر التسوية.',
  SITE_NOT_FOUND:'الجهة أو الفعالية المطلوبة غير موجودة.',
  SLUG_INVALID:'استخدم رمز رابط إنجليزيًا بسيطًا (حروف/أرقام/شرطة).',
  SNAPSHOT_UNAVAILABLE:'اللقطة المطلوبة غير متاحة حاليًا.',
  STAMP_CONFIG_INVALID:'إعداد الختم غير صالح.',
  STATEMENT_AMOUNT_INVALID:'مبلغ الكشف غير صالح.',
  STATEMENT_BALANCE_MISMATCH:'رصيد الكشف غير متطابق مع الحركات.',
  STATEMENT_DATE_INVALID:'تاريخ حركة الكشف غير صالح.',
  SUBMISSION_OBJECT_REQUIRED:'يلزم إرسال بيانات النموذج كاملة.',
  TEXT_ALIGNMENT_INVALID:'محاذاة النص غير صالحة.',
  TEXT_COLOR_INVALID:'لون النص غير صالح.',
  TIMEZONE_OFFSET_REQUIRED:'يلزم تحديد فرق المنطقة الزمنية مع التاريخ.',
  VISIBILITY_INVALID:'خيار الظهور المحدد غير صالح.',
  XML_INVALID:'محتوى ملف XML غير صالح.',
  ZIP_ENTRY_LIMIT_OR_DUPLICATE:'تجاوز عدد ملفات الأرشيف الحد المسموح أو يوجد ملف مكرر.',
  ZIP_EXPANSION_LIMIT:'تجاوز الحجم المستخرج من الأرشيف الحد الآمن.',
  ZIP_PATH_INVALID:'مسار الملف داخل الأرشيف غير آمن أو غير صالح.',
  METADATA_ATTACHMENT_INVALID:'بيانات المرفق أو اسمه غير صالحة.',
  METADATA_ATTACHMENT_LIMIT:'بلغ السجل الحد الأقصى المسموح به للمرفقات (20 مرفقًا).',
  METADATA_ATTACHMENT_NOT_FOUND:'المرفق المطلوب غير موجود أو تم حذفه.',
  METADATA_ATTACHMENT_PAYLOAD_INVALID:'محتوى الملف لا يطابق نوعه المعلن أو تالف.',
  METADATA_ATTACHMENT_QUOTA:'بلغت المساحة الحد الأقصى لتخزين المرفقات.',
  METADATA_ATTACHMENT_SIZE_INVALID:'حجم المرفق يجب أن يكون أكبر من صفر ولا يتجاوز 5 ميغابايت.',
  METADATA_ATTACHMENT_TYPE_INVALID:'نوع الملف غير مسموح به. الأنواع المسموحة: PDF، PNG، JPEG، TXT، CSV، XLSX.',
  METADATA_ATTACHMENT_UNAVAILABLE:'تعذر قراءة المرفق المحفوظ أو التحقق من سلامته.',
  METADATA_COMPUTED_FIELD_NOT_FOUND:'الحقل المحسوب المطلوب غير موجود.',
  METADATA_EXT_CODE_INVALID:'الرمز يجب أن يبدأ بحرف إنجليزي صغير ويقتصر على الحروف والأرقام والشرطات.',
  METADATA_FORMULA_FIELD_INVALID:'الصيغة تشير إلى حقل غير موجود أو غير رقمي في هذا التعريف.',
  METADATA_FORMULA_INVALID:'الصيغة الحسابية غير صالحة أو تحتوي على عمليات غير مسموحة.',
  METADATA_MIGRATION_ALREADY_ROLLED_BACK:'تم التراجع عن دفعة الترحيل هذه مسبقًا.',
  METADATA_MIGRATION_EMPTY:'لا توجد سجلات مؤهلة للترحيل في الإصدار المصدر المحدد.',
  METADATA_MIGRATION_HAS_ERRORS:'توجد سجلات غير مطابقة للمخطط الهدف. عالج الأخطاء أو أضف قيمًا افتراضية أولًا.',
  METADATA_MIGRATION_INVALID:'بيانات طلب ترحيل الإصدار غير صالحة.',
  METADATA_MIGRATION_NOT_FOUND:'دفعة الترحيل المطلوبة غير موجودة.',
  METADATA_MIGRATION_ROLLBACK_CONFLICT:'تغيّر أحد السجلات بعد الترحيل؛ تعذر التراجع التلقائي دون تعارض.',
  METADATA_MIGRATION_STALE:'تغيّرت السجلات منذ المعاينة؛ أعد تشغيل المعاينة قبل الاعتماد.',
  METADATA_MIGRATION_VERSION_INVALID:'يلزم اختيار إصدارين مختلفين وصالحين للترحيل.',
  METADATA_WORKFLOW_ALREADY_VOTED:'سجّلت تصويتك بالفعل على هذا الفرع.',
  METADATA_WORKFLOW_BRANCHES_REQUIRED:'نمط الفروع المتوازية يتطلب فرعين على الأقل.',
  METADATA_WORKFLOW_BRANCH_INVALID:'فرع الموافقة المحدد غير موجود في هذا المسار.',
  METADATA_WORKFLOW_CLOSED:'مسار الموافقة مغلق ولا يقبل قرارات جديدة.',
  METADATA_WORKFLOW_INVALID:'إعدادات مسار الموافقات المتوازية غير صالحة.',
  METADATA_WORKFLOW_LIMIT:'بلغ التعريف الحد الأقصى لسياسات الموافقات المتوازية.',
  METADATA_WORKFLOW_NOT_FOUND:'سياسة أو مسار الموافقة المطلوب غير موجود.',
  METADATA_WORKFLOW_TRANSITION_INVALID:'الانتقال المحدد غير موجود في مخطط التعريف.',
  TENANT_BUSINESS_ROLE_CODE_EXISTS:'رمز الدور المخصص مستخدم بالفعل داخل هذه المساحة.',
  TENANT_BUSINESS_ROLE_INACTIVE:'الدور المخصص معطّل حاليًا ولا يمكن تعيين أعضاء عليه.',
  TENANT_BUSINESS_ROLE_INVALID:'بيانات الدور المخصص أو صلاحياته غير صالحة.',
  TENANT_BUSINESS_ROLE_LIMIT:'بلغت المساحة الحد الأقصى لعدد الأدوار المخصصة.',
  TENANT_BUSINESS_ROLE_NOT_FOUND:'الدور المخصص المطلوب غير موجود.',
  TENANT_DEPARTMENT_CODE_EXISTS:'رمز القسم مستخدم بالفعل داخل هذه المساحة.',
  TENANT_DEPARTMENT_CYCLE:'لا يمكن ربط القسم بنفسه أو بأحد أقسامه الفرعية.',
  TENANT_DEPARTMENT_INVALID:'بيانات القسم غير صالحة.',
  TENANT_DEPARTMENT_LIMIT:'بلغت المساحة الحد الأقصى لعدد الأقسام.',
  TENANT_DEPARTMENT_NOT_FOUND:'القسم المطلوب غير موجود.',
  TENANT_DEPARTMENT_PARENT_INVALID:'القسم الأب المحدد غير صالح أو غير موجود.',
  TENANT_ROLE_ALREADY_ASSIGNED:'العضو معيّن بالفعل على هذا الدور المخصص.',
  TENANT_ROLE_ASSIGNMENT_INVALID:'بيانات تعيين الدور غير صالحة.',
  TENANT_ROLE_ASSIGNMENT_NOT_FOUND:'تعيين الدور المطلوب غير موجود.'
});
Object.assign(messages,{
  SESSION_REF_INVALID:'استخدم رمزًا من 1 إلى 40 حرفًا إنجليزيًا أو رقمًا أو شرطة، وأضف الاسم المرتبط به.',
  SESSION_SPEAKER_REFS_INVALID:'أدخل رمزًا مختلفًا لكل متحدث وبنفس ترتيب الأسماء أو اترك الرموز فارغة.',
  SESSION_BUFFER_INVALID:'أدخل مدة تجهيز أو تنقل من صفر إلى 240 دقيقة لمورد محدد.',
  SESSION_WORKSPACE_REQUIRED:'اربط الفعالية بمساحة عمل قبل استخدام رموز الموارد المشتركة.',
  SESSION_WORKSPACE_ROOM_BUSY:'رمز القاعة محجوز في فعالية أخرى في المساحة خلال الموعد أو فترة التجهيز.',
  SESSION_WORKSPACE_SPEAKER_BUSY:'رمز المتحدث محجوز في فعالية أخرى في المساحة خلال الموعد أو فترة التنقل.',
  SESSION_RESOURCE_INVALID:'اكتب اسمًا واضحًا لا يتجاوز 100 حرف، دون رموز تحكّم أو فواصل عمودية داخل الاسم.',
  SESSION_SPEAKERS_INVALID:'أدخل حتى 12 اسمًا للمتحدثين.',
  SESSION_SPEAKER_DUPLICATE:'تكرّر اسم متحدث في الجلسة. ميّز الأسماء المتشابهة بإضافة اسم الجهة.',
  SESSION_ROOM_BUSY:'القاعة محجوزة لجلسة أخرى في الفترة نفسها.',
  SESSION_SPEAKER_BUSY:'أحد المتحدثين مرتبط بجلسة أخرى في الفترة نفسها.',
  SESSION_RESOURCE_TIMES_REQUIRED:'حدّد البداية والنهاية قبل تخصيص قاعة أو متحدث لجلسة مفعّلة.'
});
// Same label matching as app/domain/session_resources.py, scoped to this schedule.
export function sessionResourceKey(value){
  return String(value||'').normalize('NFKC').trim().replace(/\s+/gu,' ')
    .replace(/[\u0640\u064b-\u065f\u0670]/gu,'').replace(/[أإآٱ]/gu,'ا').replace(/ى/gu,'ي')
    .replace(/[٠-٩۰-۹]/gu,c=>String(c.charCodeAt(0)&15)).toLowerCase();
}
export function msg(e){if(e?.message==='DOWNLOAD_DAILY_LIMIT')return 'تجاوز التنزيل السقف اليومي للمساحة. راجع الاستخدام أو انتظر بداية يوم UTC التالي.';if(e?.name==='AbortError')return 'انتهت مهلة الاتصال. تحقق من الشبكة قبل إعادة المحاولة.';if(['Failed to fetch','Load failed','NetworkError when attempting to fetch resource.'].includes(e?.message))return 'تعذر الاتصال بالخادم. التسجيل والتحقق وتغيير كلمة المرور تحتاج اتصالًا؛ لم تُحفظ العملية للتنفيذ دون اتصال.';return messages[e?.message||e]||e?.message||String(e);}
export function toast(t,error=false){const el=h('div',{class:'toast'+(error?' error':'')},t);$('#toasts').append(el);setTimeout(()=>el.remove(),7000);}
// Disabling a focused trigger while it loads a dialog moves browser focus to body.
let pendingTrigger;
export function button(t,fn,cls='btn'){
  return h('button',{type:'button',class:cls,onclick:async ev=>{
    const b=ev.currentTarget;
    if(document.activeElement===b)pendingTrigger=b;
    try{b.disabled=true;await fn(ev);}
    catch(e){toast(msg(e),true);}
    finally{
      b.disabled=false;
      if(pendingTrigger===b)pendingTrigger=null;
    }
  }},t);
}
// Preserve native validation, including the browser's focus and submission handling.
let fieldErrorId=0;
function labelledField(label,input){
  const node=h('label',{class:'field'},h('span',{},label),input);
  let error,owner;
  function clear(){
    if(!error)return;
    owner?.removeEventListener('reset',clear);
    const descriptions=(input.getAttribute('aria-describedby')||'').split(/\s+/).filter(id=>id&&id!==error.id);
    if(descriptions.length)input.setAttribute('aria-describedby',descriptions.join(' '));
    else input.removeAttribute('aria-describedby');
    if(input.getAttribute('aria-errormessage')===error.id){
      input.removeAttribute('aria-invalid');
      input.removeAttribute('aria-errormessage');
    }
    error.remove();
    error=null;
    owner=null;
  }
  input.addEventListener('invalid',()=>{
    if(!input.form||(!error&&(input.hasAttribute('aria-errormessage')||input.hasAttribute('aria-invalid'))))return;
    const state=input.validity;
    const message=state.customError?input.validationMessage:
      state.badInput?(input.type==='number'?'أدخل رقمًا صحيح الصيغة.':'أكمل إدخال القيمة.'):
      state.patternMismatch?(input.title||'راجع صيغة هذا الحقل.'):
      state.stepMismatch?'اختر قيمة ضمن التدرّج المسموح.':
      state.valueMissing?'هذا الحقل مطلوب.':
      state.tooShort?'الحد الأدنى '+input.minLength+' حرفًا.':
      state.typeMismatch&&input.type==='email'?'أدخل بريدًا إلكترونيًا صحيحًا.':
      state.typeMismatch&&input.type==='url'?'أدخل رابطًا كاملًا يتضمن عنوان الموقع.':
      state.rangeUnderflow?'أقل قيمة مسموحة هي '+input.min+'.':
      state.rangeOverflow?'أكبر قيمة مسموحة هي '+input.max+'.':input.validationMessage;
    if(!error){
      error=h('small',{id:'field-error-'+(++fieldErrorId),class:'field-error'});
      node.append(error);
      input.setAttribute('aria-invalid','true');
      input.setAttribute('aria-errormessage',error.id);
      input.setAttribute('aria-describedby',[input.getAttribute('aria-describedby'),error.id].filter(Boolean).join(' '));
      owner=input.form;
      owner.addEventListener('reset',clear,{once:true});
    }
    error.textContent=message;
  });
  input.addEventListener('input',clear);
  input.addEventListener('change',clear);
  return {node,input,clearError:clear};
}
export function field(label,type='text',value='',attrs={}){
  const input=h(type==='textarea'?'textarea':'input',{type:type==='textarea'?undefined:type,value:value??'','aria-label':label,...attrs});
  return labelledField(label,input);
}
export function selectField(label,options,value){
  const input=h('select',{'aria-label':label});
  for(const option of options){
    const [key,text]=Array.isArray(option)?option:[option,option];
    input.append(h('option',{value:key},text));
  }
  input.value=value??'';
  return labelledField(label,input);
}
export function check(label,value=false){const el=h('input',{type:'checkbox',checked:value});return{node:h('label',{class:'check'},el,label),input:el};}
export function modal(title,body,wide=false){
  const invoker=document.activeElement===document.body&&pendingTrigger?pendingTrigger:document.activeElement;
  const id='dialog-'+newRequestKey();
  const close=button('×',()=>d.discard(),'icon-btn');
  close.title='إغلاق النافذة';
  close.setAttribute('aria-description','إغلاق النافذة بمفتاح الهروب أو بالضغط على هذا الزر');
  const d=h('dialog',{class:wide?'modal wide':'modal','aria-labelledby':id},
    h('header',{},h('h2',{id},title),close),body);
  let edited=false;
  function unload(e){e.preventDefault();e.returnValue='';}
  function canDiscard(){return !edited||confirm('لديك تعديلات غير محفوظة. هل تريد تجاهلها؟');}
  d.discard=()=>{if(canDiscard())d.close();};
  if(body.matches?.('form.editor,form.question-editor,form.form-card')){
    const mark=()=>{edited=true;window.addEventListener('beforeunload',unload);};
    body.addEventListener('input',mark);
    body.addEventListener('change',mark);
    d.addEventListener('cancel',event=>{if(!canDiscard())event.preventDefault();});
  }
  document.body.append(d);
  d.addEventListener('close',()=>{
    window.removeEventListener('beforeunload',unload);
    d.remove();
    // A subsequent dialog or an explicit focus change has priority.
    if(invoker?.isConnected&&document.activeElement===document.body)invoker.focus({preventScroll:true});
  });
  d.showModal();
  if(document.activeElement===close&&body.matches?.('form')){
    const first=[...body.querySelectorAll('input,select,textarea')].find(el=>
      !el.disabled&&!el.readOnly&&el.tabIndex>=0&&el.getClientRects().length);
    first?.focus({preventScroll:true});
  }
  return d;
}
export function download(name,data,type='application/json'){const a=h('a',{href:URL.createObjectURL(new Blob([data],{type})),download:name});a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);}
export const labels={participant:'المشاركون',sponsor:'الرعاة',session:'البرنامج والأحداث',place:'الأماكن والمخططات',fact:'الحقائق والإحصائيات',service:'الخدمات',question:'الأسئلة والاستبيانات',poll:'التصويت',offer:'العروض',ad:'الإعلانات',media:'مكتبة العرض',contact:'التواصل',news:'المستجدات'};
export const types={single_choice:'اختيار واحد',multiple_choice:'اختيارات متعددة',image_choice:'اختيار بالصور',yes_no:'نعم / لا',short_text:'نص قصير',long_text:'نص طويل',number:'رقم',rating:'تقييم رقمي',nps:'مؤشر التوصية NPS',slider:'شريط تدريجي',ranking:'ترتيب الخيارات',matrix:'مصفوفة تقييم',emoji:'تقييم تعبيري',date:'تاريخ',time:'وقت',datetime:'تاريخ ووقت',email:'بريد إلكتروني',phone:'رقم هاتف',url:'رابط',consent:'موافقة',allocation:'توزيع 100 نقطة',quiz:'اختبار / إجابة صحيحة'};
export function media(r,cls='record-media'){if(!r.media)return null;return r.media_type==='video'?h('video',{class:cls,src:r.media,controls:true,muted:true,preload:'metadata',playsinline:true}):h('img',{class:cls,src:r.media,alt:r.title||'',loading:'lazy',onerror:e=>{e.currentTarget.hidden=true;}});}
export function brand(title='إيفنتنا',mark='E',href='/'){return h('a',{href,class:'brand'},h('span',{class:'brandmark'},mark||'E'),h('span',{},title));}

export function isoToLocalInput(v){if(!v)return'';const d=new Date(v);if(Number.isNaN(d.getTime()))return String(v).slice(0,16);const z=n=>String(n).padStart(2,'0');return `${d.getFullYear()}-${z(d.getMonth()+1)}-${z(d.getDate())}T${z(d.getHours())}:${z(d.getMinutes())}`;}
export function localInputToISO(v){if(!v)return'';const d=new Date(v);if(Number.isNaN(d.getTime()))throw new Error('DATETIME_INVALID');return d.toISOString();}

export function newRequestKey(){const bytes=new Uint8Array(24);crypto.getRandomValues(bytes);return Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');}

export async function apiFile(path,body,json=false,method='POST',options={}){
 const ctl=new AbortController(),timer=setTimeout(()=>ctl.abort(),35000),abort=()=>ctl.abort();
 if(options.signal?.aborted)ctl.abort();else options.signal?.addEventListener('abort',abort,{once:true});
 try{
  const r=await fetch(path,{method,credentials:'same-origin',cache:'no-store',signal:ctl.signal,headers:{...(options.receipt?{'X-PX-Receipt':'v1'}:{}),...(csrf?{'X-CSRF':csrf}:{}),...(json?{'Content-Type':'application/json'}:{'Content-Type':'application/octet-stream'})},body:json?JSON.stringify(body):body});
  if(!r.ok){let x;try{x=await r.json();}catch{x={detail:'SERVER_RESPONSE_INVALID'};}const e=new Error(typeof x.detail==='string'?x.detail:'CERTIFICATE_INPUT_INVALID');e.status=r.status;throw e;}
  return r;
 }finally{clearTimeout(timer);options.signal?.removeEventListener('abort',abort);}
}

// Confirm the complete response body, independently of the browser save dialog.
export async function confirmReceivedBlob(base,response,blob){
  const id=response.headers.get('X-PX-Receipt');
  if(!id||!globalThis.crypto?.subtle)return false;
  try{
    const payload=await new Blob([id,blob]).arrayBuffer();
    const sum=await crypto.subtle.digest('SHA-256',payload);
    const digest=Array.from(new Uint8Array(sum),byte=>byte.toString(16).padStart(2,'0')).join('');
    // The ASGI send can finish just before its receipt transaction commits.
    for(const wait of [0,120,450,1200]){
      if(wait)await new Promise(resolve=>setTimeout(resolve,wait));
      try{
        const result=await api(base+'/usage/downloads/'+encodeURIComponent(id)+'/confirm',{digest});
        return result.confirmed===true;
      }catch(e){if(e.status!==409)return false;}
    }
  }catch{}
  return false;
}

export function eventConsentNotice(config, version) {
  if (!Number.isInteger(version) || version < 1) return null;
  const sections = [['privacy','الخصوصية','ar'],['privacy_en','Privacy notice','en'],
                    ['terms_ar','شروط الاستخدام','ar'],['terms_en','Terms of use','en']].filter(([key]) => config[key]);
  if (!sections.length) return null;
  const notice = h('details', {class:'event-consent-notice'},
    h('summary', {}, 'الخصوصية وشروط الاستخدام · إصدار ' + version));
  for (const [key,label,lang] of sections) {
    notice.append(h('section', {lang,dir:lang==='ar'?'rtl':'ltr'},
      h('h3',{},label), h('p',{style:'white-space:pre-line'},config[key])));
  }
  return notice;
}
