import {api,button,download,field,h} from './ui.mjs';

function domainValid(value){
  return value.length<=253 && /^[a-z0-9.-]+$/i.test(value) && /\.[a-z]{2,63}$/i.test(value) &&
    value.split('.').every(part=>/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(part));
}

function draft(settings){
  const current=new URL(settings.public_base).hostname;
  const domain=field('نطاق الخادم','text',domainValid(current)?current:'',{dir:'ltr',required:true,placeholder:'events.example.org',maxlength:253});
  const workers=field('عدد العمّال','number',settings.workers>=2?settings.workers:4,{min:2,max:128,required:true});
  const idle=field('مهلة الخمول بالثواني','number',settings.idle_seconds,{min:1,max:28800,required:true});
  const preview=h('pre',{dir:'ltr'}),note=h('p',{role:'status',class:'muted small'});
  const save=button('تنزيل مسودة الإعدادات',()=>{
    if(validate())download('eventna.env.example',preview.textContent,'text/plain');
  });
  function validate(){
    const name=domain.input.value.trim().toLowerCase();
    const valid=domainValid(name)&&workers.input.validity.valid&&idle.input.validity.valid;
    save.disabled=!valid;
    preview.hidden=!valid;
    preview.textContent=valid?['DOMAIN='+name,'WEB_WORKERS='+workers.input.valueAsNumber,
      'SESSION_IDLE_SECONDS='+idle.input.valueAsNumber,''].join('\n'):'';
    note.textContent=valid?'عنوان الجمهور المقترح  https://'+name:
      'أدخل نطاقًا دون بروتوكول أو مسار، ومن ٢ إلى ١٢٨ عاملًا، ومهلة من ثانية إلى ٢٨٨٠٠ ثانية.';
    return valid;
  }
  const form=h('section',{class:'card runtime-draft',oninput:validate},
    h('h2',{},'تجهيز إعدادات الإنتاج'),
    h('p',{},'تستخدم خدمة الإنتاج هذه القيم من ملف البيئة. راجعها مع مسؤول الخادم قبل الدمج، واحتفظ بالأسرار وموافقات التشغيل خارج المسودة.'),
    h('div',{class:'runtime-inputs'},domain.node,workers.node,idle.node),note,preview,save,
    h('p',{class:'muted small'},'التنزيل لا يغيّر الخادم. يحتاج التشغيل إلى نطاق بشهادة موثوقة وPostgreSQL واختبار ميداني معتمد.'));
  validate();
  return form;
}

export async function runtimePanel(host){
  const report=h('section',{'aria-live':'polite'}),setup=h('div',{});
  const retry=button('تحديث الحالة',inspect,'btn secondary');
  host.replaceChildren(h('header',{class:'admin-heading'},h('div',{},h('span',{class:'eyebrow'},'إدارة المنصة'),
    h('h1',{},'الخادم والربط'),h('p',{},'حالة النسخة التي تستخدمها الآن. نجاح الاتصال وحده لا يعني اعتماد الإنتاج.')),retry),report,setup);
  let lastBase;
  async function inspect(){
    retry.disabled=true;
    report.textContent='جارٍ فحص الخدمة وقاعدة البيانات…';
    try{
      const settings=await api('/api/admin/runtime-settings');
      if(!settings.public_base)throw new Error();
      const [info,live,ready]=await Promise.all(['/api/health','/api/health/live','/api/health/ready']
        .map(path=>api(path).catch(()=>null)));
      const url=new URL(settings.public_base);
      const sameBuild=!!info?.build&&[live,ready].every(row=>row?.build===info.build&&row.version===info.version);
      const ok=ready?.status==='ready',pg=ready?.database==='postgresql';
      const rows=[
        ['استجابة التطبيق',live?.status==='ok'?'متصل':'تعذّر الاتصال',live?.status==='ok'],
        ['جاهزية الخدمة',ok?'جاهزة للطلبات':'تعذّر تأكيد الجاهزية',ok],
        ['تطابق إصدارات الخدمة',sameBuild?'متطابقة':'تحقّق من نسخ التشغيل',sameBuild],
        ['بيئة التشغيل',settings.environment,settings.environment==='production'&&!settings.demo],
        ['قاعدة البيانات',ready?.database||info?.database||'غير مؤكدة',pg&&settings.postgres_required],
        ['ترحيلات القاعدة',pg?ready.migration_count+' / '+ready.migration_expected:
          ok?'قاعدة محلية دون سجل ترحيل':'غير مؤكدة',pg&&ready.schema_migrations_current===true],
        ['العمّال المهيّؤون',String(settings.workers),settings.workers>=2],
        ['عنوان الجمهور',settings.public_base,url.protocol==='https:'&&domainValid(url.hostname)],
        ['تطابق عنوان المتصفح',location.origin,location.origin===url.origin&&
          location.pathname.replace(/\/admin(?:\/.*)?$/,'')===url.pathname.replace(/\/$/,'')]
      ];
      report.replaceChildren(h('div',{class:'runtime-grid'},rows.map(([title,value,pass])=>
        h('article',{class:'card'},h('div',{},h('strong',{},title),h('small',{class:pass?'pass':'review'},pass?'سليم':'للمراجعة')),h('bdi',{},value)))),
        h('div',{class:'runtime-meta'},h('span',{},'الإصدار ',h('bdi',{},info?.version||'—')),
          h('span',{},'API ',info?.api_version||'—'),h('bdi',{},info?.build||'—'),
          h('span',{},'الموقع العام المنفصل · ',settings.public_site||'غير مهيّأ'),
          h('span',{},'الخمول · ',settings.idle_seconds,' ثانية'),h('span',{},settings.demo?'بيانات تجريبية مفعّلة':'البيانات التجريبية معطّلة')));
      if(lastBase!==settings.public_base){setup.replaceChildren(draft(settings));lastBase=settings.public_base;}
    }catch{
      setup.replaceChildren();lastBase=null;
      report.textContent='تعذّر قراءة إعدادات التشغيل. تحقّق من الاتصال وصلاحية مدير المنصة ثم أعد المحاولة.';
    }finally{retry.disabled=false;}
  }
  await inspect();
}
