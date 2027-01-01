import {api,button,field,h,newRequestKey,selectField} from './ui.mjs';

const checks={camera:'اختبار الكاميرا والمسح',printer:'اختبار الطابعة',offline_recovery:'اختبار انقطاع الشبكة والاستعادة'};
const labels={active:'الجهاز نشط',tenant_binding_valid:'ارتباط المساحة صحيح',shift_active:'ضمن نافذة العمل',heartbeat_fresh:'اتصال خلال ٥ دقائق',sync_fresh:'مزامنة خلال ١٥ دقيقة',backlog_empty:'لا عمليات معلقة'};

export async function renderDeviceOperations({host,current,devices}){
  const base='/api/admin/sites/'+encodeURIComponent(current.id)+'/devices';
  const panel=h('section',{class:'card device-operations'});
  host.append(panel);
  if(!devices)devices=(await api(base)).devices;
  if(!devices.length){panel.append(h('p',{},'أضف طرفية لعرض تشخيص التشغيل وتسجيل الاختبارات.'));return;}
  const picker=selectField('الطرفية',devices.map(d=>[d.id,d.name]),devices[0].id);
  const content=h('div');
  panel.append(h('h3',{},'جاهزية التشغيل ومحضر الاختبارات'),picker.node,content);
  let serial=0;
  async function load(){
    const sequence=++serial;
    const path=base+'/'+encodeURIComponent(picker.input.value);
    // Never let a previous report accept edits while the selected report is loading.
    content.replaceChildren(h('p',{role:'status'},'جارٍ تحميل تشخيص الطرفية ومحضرها…'));
    const report=await api(path+'/operations');
    if(sequence!==serial)return;
    const status=report.acceptance.status;
    const evidence=report.acceptance.evidence;
    const summary=h('p',{role:'status'},'الفحوص الآلية: '+(report.automatic.ready?'جاهزة':'تحتاج متابعة')+' · محضر المشغل: '+({not_recorded:'لم يسجل',recorded:'مسجل لهذه الإعدادات',stale:'قديم — أعد الاختبارات'}[status]||status));
    const facts=h('ul');
    for(const [key,label] of Object.entries(labels))facts.append(h('li',{},label+': '+(report.automatic[key]?'نعم':'لا')));
    const previous=h('details',{},h('summary',{},'عرض المحضر المسجل'));
    if(evidence)for(const [key,item] of Object.entries(evidence.checks||{}))previous.append(h('p',{},(checks[key]||key)+': '+item.result+' — '+item.notes));
    const forms={};
    const form=h('div');
    for(const [key,label] of Object.entries(checks)){
      const old=evidence?.checks?.[key];
      const result=selectField(label,[['not_tested','لم يختبر'],['pass','نجح حسب المشغل'],['fail','فشل حسب المشغل'],['not_applicable','لا ينطبق — اذكر السبب']],status==='recorded'?old?.result||'not_tested':'not_tested');
      const notes=field('دليل المشغل / الملاحظات (دون أسرار)','textarea',status==='recorded'?old?.notes||'':'');
      notes.input.maxLength=2000;
      forms[key]={result,notes}; form.append(result.node,notes.node);
    }
    // Keep keys across network retries, and mint a new key only when intent changes.
    const pending={};
    function payload(operation,extra={}){
      const body={expected_revision:report.revision,expected_fingerprint:report.fingerprint,...extra};
      const intent=JSON.stringify(body);
      if(pending[operation]?.intent!==intent)pending[operation]={intent,key:newRequestKey()};
      return {...body,request_key:pending[operation].key};
    }
    const secret=h('div',{role:'status'});
    let working=false;
    async function run(action){if(working)return;working=true;try{await action();}finally{working=false;}}
    content.replaceChildren(summary,h('p',{class:'muted'},'الاتصال والمزامنة معلومات آلية؛ نجاح الكاميرا والطابعة والعمل دون شبكة شهادة المشغل فقط. هذا المحضر لا يمنح صلاحية دخول ولا يتجاوز قيود البوابة.'),facts,
      h('p',{},'آخر اتصال: '+(report.last_seen_at||'لم يتصل')+' · آخر مزامنة: '+(report.last_sync_at||'لم يزامن')+' · المعلق: '+report.pending_count),
      evidence?h('div',{},h('p',{},'المحضر السابق: '+evidence.recorded_at+' · المشغل: '+evidence.actor_id),previous):h('span'),form,
      button('حفظ محضر الاختبارات',()=>run(async()=>{
        const values=Object.fromEntries(Object.entries(forms).map(([key,{result,notes}])=>[key,{result:result.input.value,notes:notes.input.value}]));
        await api(path+'/acceptance',payload('record',{checks:values}),'PUT');await load();
      })),button('إعادة ضبط المحضر',()=>run(async()=>{await api(path+'/acceptance',payload('reset',{reset:true}),'PUT');await load();}),'btn secondary'),
      button('تحديث التشخيص',load,'btn secondary'),button('تدوير رمز الطرفية',()=>run(async()=>{
        if(!confirm('سيُلغى الرمز الحالي فورًا ويصبح المحضر قديمًا. احفظ الرمز الجديد ثم أعد ربط الطرفية. هل تريد المتابعة؟'))return;
        const result=await api(path+'/rotate-token',payload('rotate'));
        // Never write the token to storage, URLs, logging, or the acceptance notes.
        secret.replaceChildren(h('p',{},result.device_token?'احفظ الرمز الآن؛ يظهر مرة واحدة فقط.':'تمت هذه العملية سابقًا. لا يمكن استرجاع الرمز؛ حدّث التشخيص ثم دوّر مرة جديدة إذا فُقد.'),result.device_token?h('code',{},result.device_token):h('span'),button('إخفاء الرمز وتحديث',load,'btn secondary'));
      }),'btn secondary'),secret);
  }
  picker.input.addEventListener('change',()=>load().catch(error=>{content.replaceChildren(h('p',{role:'alert'},error.message));}));
  await load();
}
