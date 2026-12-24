import {api,button,check,field,h,isoToLocalInput,localInputToISO,media,modal,msg,newRequestKey,selectField} from './ui.mjs';
import {registeredMediaUpload} from './registered-media.mjs';

const STATES={draft:'مسودة',submitted:'بانتظار مراجعة مستقلة',rejected:'مرفوضة — تحتاج تعديلًا',approved:'معتمدة — لم تُجدول',scheduled:'مجدولة',running:'تُعرض الآن',paused:'متوقفة مؤقتًا',revoked:'سُحب الاعتماد',ended:'منتهية',archived:'مؤرشفة',expired:'انتهت فترة العرض',authority_changed:'تحتاج اعتمادًا جديدًا',not_published:'مادة الإعلان غير منشورة'};
const ACTIONS={create:'إنشاء المسودة',save:'حفظ المسودة',submit:'تقديم للمراجعة',approve:'اعتماد المادة',reject:'رفض مع سبب',schedule:'جدولة العرض',pause:'إيقاف مؤقت',resume:'استئناف العرض',revise:'فتح مسودة جديدة',revoke:'سحب الاعتماد',end:'إنهاء الحملة',archive:'أرشفة الحملة'};
const SOURCES={web:'زوار الموقع',qr:'الدخول من رمز QR',kiosk:'الطرفية المشتركة'};
const FORMATS={spotlight:'إعلان بارز',banner:'شريط عريض',visual:'مرئي كبير',compact:'بطاقة مختصرة'};
const PLACEMENTS={offers:'الإعلانات والعروض',all:'فاصل واحد في الرئيسية',event:'الفعالية والمشاركون',facts:'الحقائق والأرقام',about:'عن الجهة',services:'الخدمات',questions:'الأسئلة',polls:'التصويت',ratings:'التقييم',contact:'التواصل',media:'الصور والفيديو'};
const REASONS={creative_changes:'تعديل النص أو الوسائط',targeting_changes:'تعديل مصادر العرض',schedule_changes:'تعديل فترة العرض',scope_changes:'تغيّر الصلاحيات أو نطاق الموقع',not_suitable:'المادة غير مناسبة',maintenance:'توقف تشغيلي مؤقت',withdrawn:'سحب من العرض أو المراجعة',completed:'اكتمال الحملة',other:'سبب آخر'};
const ERRORS={
  AD_CAMPAIGN_TENANT_MAPPING_REQUIRED:'يلزم ربط هذه الصفحة بمساحة مالك فعالة قبل إنشاء الحملات. راجع إعداد ملكية الموارد.',
  AD_CAMPAIGN_INPUT_INVALID:'راجع حقول الحملة؛ الاستهداف المتاح هو مصادر العرض المحددة فقط.',
  AD_CAMPAIGN_REVISION_INVALID:'إصدار الطلب غير صالح. أعد تحميل الحملة قبل حفظها.',
  AD_CAMPAIGN_REQUEST_KEY_INVALID:'تعذر تجهيز مرجع الطلب. أعد فتح العملية.',
  AD_CAMPAIGN_REVISION_CONFLICT:'تغيّرت الحملة في جلسة أخرى. بقيت مدخلاتك هنا؛ حمّل الحالة الحالية ثم راجعها قبل الحفظ.',
  AD_CAMPAIGN_SITE_REVISION_CONFLICT:'تغيّرت مسودة الموقع. حدّث قائمة المواد واختر الإعلان المحفوظ من جديد.',
  AD_CAMPAIGN_STATE_CONFLICT:'لم يعد هذا الإجراء متاحًا في الحالة الحالية. حدّث الحملة لمراجعة التغيير.',
  AD_CAMPAIGN_IDEMPOTENCY_CONFLICT:'مرجع الطلب مرتبط بعملية أخرى. حمّل الحالة الحالية قبل محاولة جديدة.',
  AD_CAMPAIGN_INDEPENDENT_REVIEW_REQUIRED:'يلزم مراجع مختلف عن منشئ الحملة وكل من حرّر هذه المسودة أو قدّمها.',
  AD_CAMPAIGN_RECORD_NOT_FOUND:'لم يعد الإعلان موجودًا في مسودة الموقع المحفوظة.',
  AD_CAMPAIGN_RECORD_ALREADY_BOUND:'هذه المادة مرتبطة بحملة بالفعل، حتى إن كانت الحملة مؤرشفة. افتح الحملة أو أنشئ مادة برمز جديد.',
  AD_CAMPAIGN_RECORD_MISMATCH:'رمز الإعلان ونوعه ثابتان بعد ربط الحملة.',
  AD_CAMPAIGN_CREATIVE_INVALID:'راجع حقول المادة الإعلانية المسموح بها.',
  AD_CAMPAIGN_CREATIVE_DISABLED:'فعّل المادة الإعلانية قبل تقديمها للمراجعة.',
  AD_CAMPAIGN_TARGETING_INVALID:'اختر مصدر عرض واحدًا على الأقل من الموقع أو QR أو الطرفية المشتركة.',
  AD_CAMPAIGN_SOURCE_INVALID:'مصدر العرض غير صالح.',
  AD_CAMPAIGN_PLACEMENT_INVALID:'اختر موضع العرض من القائمة.',
  AD_CAMPAIGN_WINDOW_REQUIRED:'حدّد بداية ونهاية لفترة العرض قبل تقديم الحملة.',
  AD_CAMPAIGN_WINDOW_INVALID:'يجب أن تسبق البداية النهاية، وألا تتجاوز الفترة ٣٦٦ يومًا.',
  AD_CAMPAIGN_WINDOW_EXPIRED:'انتهت فترة المادة. افتح مسودة جديدة بمواعيد جديدة ثم أعد المراجعة.',
  AD_CAMPAIGN_IMMUTABLE_MEDIA_REQUIRED:'ارفع الصورة أو الفيديو إلى الموقع، أو احذف الوسائط. الاعتماد يحتاج ملفًا محفوظًا ببصمة ثابتة.',
  AD_CAMPAIGN_MEDIA_TYPE_INVALID:'نوع الوسائط لا يطابق الملف؛ اختر صورة أو فيديو بحسب الملف المرفوع.',
  AD_CAMPAIGN_REASON_REQUIRED:'اختر سببًا للرفض أو سحب الاعتماد.',
  AD_CAMPAIGN_AUTHORITY_CHANGED:'تغيّرت ملكية المساحة أو عضوية المحرر أو المراجع أو صلاحيات الموقع. افتح مسودة جديدة وقدّمها لاعتماد جديد.',
  AD_CAMPAIGN_PUBLISH_REQUIRED:'انشر مادة إعلان مفعّلة بالرمز المرتبط في الموقع أولًا. الجدولة تستخدم المادة المعتمدة المحفوظة.',
  AD_CAMPAIGN_LIMIT:'وصل الموقع إلى حد ٢٠٠ حملة محفوظة. الأرشفة تحتفظ بالربط والسجل.',
  AD_CAMPAIGN_CONTRIBUTOR_LIMIT:'وصلت المسودة إلى حد عدد المحررين المسموح. راجع مسؤول الموقع.',
  AD_CAMPAIGN_NOT_FOUND:'الحملة غير متاحة في هذه الصفحة أو لصلاحياتك الحالية.',
  AD_CAMPAIGN_MEASUREMENT_WINDOW_INVALID:'اختر فترة استلام منتهية الآن أو قبله وبحد أقصى ٣٦٦ يومًا.',
  AD_CAMPAIGN_FILTER_INVALID:'راجع مرشحات القائمة ثم أعد المحاولة.'
};
const errorText=error=>ERRORS[error?.message]||msg(error);
const time=value=>value?new Date(value).toLocaleString('ar-YE',{dateStyle:'medium',timeStyle:'short'}):'غير محدد';
const number=value=>new Intl.NumberFormat('ar-YE',{maximumFractionDigits:2}).format(value);

function dataTable(headers,rows){
  const head=h('thead',{},h('tr',{},headers.map(label=>h('th',{scope:'col'},label))));
  const body=h('tbody',{},rows.map(cells=>h('tr',{},cells.map(value=>h('td',{},value)))));
  return h('div',{class:'table-wrap'},h('table',{},head,body));
}

function previewCreative(record){
  const safeMedia=/^\/media\/[a-f0-9]{64}\.(png|jpg|webp|mp4)$/.test(record.media||'');
  return h('aside',{class:'campaign-creative advert advert-'+(FORMATS[record.format]?record.format:'spotlight'),'aria-label':'معاينة المادة المحفوظة'},
    h('span',{class:'ad-label'},'إعلان · معاينة دون قياس'),safeMedia?media(record,'ad-media'):null,
    record.media&&!safeMedia?h('p',{class:'notice small'},'الوسائط الحالية تحتاج رفعًا إلى الموقع قبل الاعتماد.'):null,
    h('div',{class:'ad-copy'},h('span',{class:'tag'},record.tag||'محتوى مميز'),h('h3',{},record.title),
      h('p',{class:'preserve-lines'},record.body||'لا يوجد نص إضافي.'),record.url?h('p',{class:'muted small',dir:'ltr'},record.url):null));
}

function snapshotPanel(snapshot,title='الصورة المحفوظة للمراجعة'){
  if(!snapshot)return h('p',{class:'notice'},'لم تُقدّم صورة للمراجعة بعد. احفظ المسودة ثم قدّمها.');
  return h('section',{class:'card campaign-snapshot'},h('h3',{},title),
    h('p',{class:'muted'},'إصدار المادة '+snapshot.revision+' · '+time(snapshot.created_at)),
    previewCreative(snapshot.creative),
    h('dl',{class:'campaign-facts'},h('dt',{},'فترة العرض'),h('dd',{},time(snapshot.creative.start)+' ← '+time(snapshot.creative.end)),
      h('dt',{},'مصادر العرض'),h('dd',{},snapshot.sources.map(value=>SOURCES[value]||value).join(' · ')),
      h('dt',{},'الموضع والشكل'),h('dd',{},(PLACEMENTS[snapshot.creative.placement]||snapshot.creative.placement)+' · '+(FORMATS[snapshot.creative.format]||'')),
      h('dt',{},'رمز المادة'),h('dd',{},h('code',{},snapshot.record_code))),
    h('details',{},h('summary',{},'مرجع الصورة المعتمدة'),h('p',{class:'muted small'},'هذه البصمة تخص المادة وإعداداتها المحفوظة. تعديل مسودة الموقع لاحقًا لا يبدّلها.'),h('code',{class:'campaign-hash',dir:'ltr'},snapshot.snapshot_hash)));
}

export function renderCampaigns({host,current,user,isActive=()=>true,onOpenAds}){
  if(!document.querySelector('[data-campaign-styles]'))document.head.append(h('link',{rel:'stylesheet',href:'/assets/admin-campaigns.css','data-campaign-styles':true}));
  let disposed=false,listSequence=0,detailSequence=0,selectedId=null,listData=null,mutationAttempt=null,mutationBusy=false;
  const base='/api/admin/sites/'+encodeURIComponent(current.id)+'/ad-campaigns';
  const summary=h('div'),list=h('div',{class:'campaign-list'}),detail=h('div',{class:'campaign-detail'});
  const listStatus=h('p',{class:'notice small',role:'status','aria-live':'polite'},'جارٍ تحميل الحملات…');
  const state=selectField('حالة الحملة',[['','كل الحالات'],...Object.entries(STATES).filter(([key])=>!['running','expired','authority_changed','not_published'].includes(key))]);
  const createButton=button('إنشاء حملة من إعلان محفوظ',()=>createForm());createButton.disabled=true;
  const toolbar=h('div',{class:'actions'},state.node,createButton,button('تحديث القائمة',()=>loadList(),'btn secondary'));
  if(onOpenAds)toolbar.append(button('مواد الإعلانات والعروض',()=>onOpenAds(),'text-btn'));
  const container=h('section',{class:'campaign-workspace'},h('p',{class:'lead'},'جهّز المادة، قدّمها لمراجع مستقل، ثم اختر متى وأين تظهر داخل هذه الصفحة.'),
    h('p',{class:'notice small'},'ربط الإعلان بحملة يوقف عرضه العام حتى الاعتماد والجدولة. تبقى المواد غير المرتبطة بالحملات على إعداد نشرها المعتاد.'),
    toolbar,listStatus,summary,h('div',{class:'campaign-layout'},list,detail));
  host.append(container);
  const active=()=>!disposed&&container.isConnected&&isActive();
  state.input.addEventListener('change',()=>{void loadList();});

  function showFailure(target,error,reload){
    target.replaceChildren(h('p',{},errorText(error)));
    if([401,403,404].includes(error.status))target.append(h('p',{class:'muted small'},'قد تكون جلسة الدخول أو صلاحيات الصفحة قد تغيّرت. أعد فتح مساحة العمل عند الحاجة.'));
    if(error.status===409&&reload)target.append(button('تحميل الحالة الحالية',reload,'btn secondary small'));
    if(!error.status||error.status>=500)target.append(h('p',{class:'muted small'},'تعذر التأكد من وصول الطلب. أعد نفس العملية دون تغيير الحقول لإعادة استخدام مرجعها، أو حدّث الحالة أولًا.'));
  }

  async function loadList(after=''){
    const sequence=++listSequence,chosenState=state.input.value;
    listStatus.textContent='جارٍ تحميل الحملات…';
    if(!after)list.replaceChildren();
    const query=new URLSearchParams({limit:'50'});if(chosenState)query.set('state',chosenState);if(after)query.set('after',after);
    try{
      const data=await api(base+'?'+query);
      if(!active()||sequence!==listSequence)return;
      listData=data;createButton.disabled=!data.available||!data.can_manage;
      listStatus.textContent=data.available?'المصدر: الحالة المحفوظة الآن · '+time(new Date().toISOString()):errorText(new Error(data.reason));
      summary.replaceChildren(h('div',{class:'campaign-counts'},Object.entries(data.counts||{}).map(([key,count])=>h('span',{class:'tag'},(STATES[key]||key)+' · '+number(count)))));
      list.querySelector('[data-next-page]')?.remove();
      if(!data.campaigns.length&&!after)list.append(h('div',{class:'card mini'},h('h3',{},data.available?'لا توجد حملات في هذا الاختيار':'الحملات غير متاحة لهذه الصفحة'),h('p',{class:'muted'},data.available?'ابدأ من إعلان محفوظ، أو غيّر مرشح الحالة.':errorText(new Error(data.reason)))));
      for(const campaign of data.campaigns){
        const item=button('',()=>openDetail(campaign.id),'card campaign-row');
        item.dataset.campaignId=campaign.id;
        item.setAttribute('aria-pressed',String(selectedId===campaign.id));
        item.append(h('strong',{},campaign.name),h('span',{class:'tag'},STATES[campaign.delivery_state]||campaign.state),
          h('small',{class:'muted'},campaign.record_code+' · إصدار '+campaign.revision),
          campaign.state==='submitted'?h('small',{},campaign.independent_review?'متاحة لمراجعتك':'تحتاج مراجعًا آخر'):null);
        list.append(item);
      }
      if(data.next_after){const next=button('تحميل المزيد',()=>loadList(data.next_after),'btn secondary');next.dataset.nextPage='true';list.append(next);}
      if(!selectedId)detail.replaceChildren(h('div',{class:'card mini'},h('h2',{},'اختر حملة لعرض تفاصيلها'),h('p',{class:'muted'},'تظهر هنا المسودة، المادة المقدمة للمراجعة، إجراءات الحالة، القياس المحلي، وسجل التغييرات.')));
    }catch(error){if(active()&&sequence===listSequence){createButton.disabled=true;if([401,403,404].includes(error.status)){detailSequence++;selectedId=null;detail.replaceChildren();list.replaceChildren();}showFailure(listStatus,error,()=>loadList());}}
  }

  async function openDetail(id){
    const sequence=++detailSequence;selectedId=id;
    for(const row of list.querySelectorAll('[data-campaign-id]'))row.setAttribute('aria-pressed',String(row.dataset.campaignId===id));
    detail.replaceChildren(h('p',{class:'notice',role:'status'},'جارٍ تحميل الحملة…'));
    try{const data=await api(base+'/'+encodeURIComponent(id));if(active()&&sequence===detailSequence)renderDetail(data.campaign);}
    catch(error){if(active()&&sequence===detailSequence)showFailure(detail,error,()=>openDetail(id));}
  }

  async function mutate(id,action,body,status){
    if(mutationBusy)return null;
    const path=action==='create'?base:base+'/'+encodeURIComponent(id)+(action==='save'?'/draft':'/actions/'+action);
    const method=action==='save'?'PUT':'POST',signature=JSON.stringify({path,method,body});
    if(mutationAttempt?.signature!==signature)mutationAttempt={signature,body:{...body,request_key:newRequestKey()}};
    const selectedAtStart=selectedId,detailAtStart=detailSequence;
    mutationBusy=true;status.textContent='جارٍ حفظ العملية…';
    try{
      const result=await api(path,mutationAttempt.body,method);
      mutationAttempt=null;
      if(!active())return null;
      status.textContent=result.replayed?'عُرض إيصال العملية السابقة؛ لم تتكرر.':'حُفظت العملية.';
      if(selectedId===selectedAtStart&&detailSequence===detailAtStart){selectedId=result.campaign.id;detailSequence++;renderDetail(result.campaign);}void loadList();
      return result;
    }catch(error){if(active()){showFailure(status,error,()=>id?openDetail(id):loadList());if([401,403,404].includes(error.status)){detail.replaceChildren(h('p',{class:'notice'},errorText(error)));detailSequence++;}}return null;}
    finally{mutationBusy=false;}
  }

  function createForm(){
    if(!listData?.available||!listData.can_manage)return;
    const records=(listData.records||[]).filter(record=>!record.bound);
    if(!records.length){
      const body=h('div',{},h('p',{},'لا توجد مادة إعلان محفوظة وغير مرتبطة بحملة. أضف مادة من «الإعلانات والعروض»، احفظ المسودة، ثم حدّث هذه القائمة.'),h('p',{class:'muted small'},'المواد المؤرشفة تبقى مرتبطة بسجل حملتها. أنشئ مادة برمز جديد لحملة جديدة.'));
      const dialog=modal('اختر مادة الإعلان أولًا',body);
      if(onOpenAds)body.append(button('فتح مواد الإعلانات',()=>{dialog.close();onOpenAds();},'btn secondary'));
      return;
    }
    const record=selectField('الإعلان في مسودة الموقع المحفوظة',records.map(item=>[item.code,item.title+' · '+item.code]),records[0].code);
    const name=field('اسم الحملة الداخلي','text',records[0].title.slice(0,160),{required:true,maxlength:160});
    const sources=Object.fromEntries(Object.entries(SOURCES).map(([key,label])=>[key,check(label,true)]));
    const status=h('div',{class:'notice small',role:'status','aria-live':'polite'});
    const createBtn=h('button',{type:'submit',class:'btn'},'إنشاء مسودة الحملة');
    const form=h('form',{class:'campaign-form'},record.node,name.node,h('fieldset',{},h('legend',{},'مصادر العرض في هذه الصفحة'),Object.values(sources).map(item=>item.node)),
      h('p',{class:'notice small'},'بعد الربط، لن يعود هذا الرمز إلى العرض العام غير المراجع. تنشر الحملة صورتها المعتمدة عند الجدولة فقط.'),status,createBtn);
    record.input.addEventListener('change',()=>{name.input.value=records.find(item=>item.code===record.input.value).title.slice(0,160);});
    const dialog=modal('إنشاء حملة محلية',form,true);
    let creating=false;
    form.addEventListener('submit',async event=>{
      event.preventDefault();if(creating||!form.reportValidity())return;
      const chosen=Object.keys(sources).filter(key=>sources[key].input.checked);
      if(!chosen.length){status.textContent=ERRORS.AD_CAMPAIGN_TARGETING_INVALID;return;}
      creating=true;createBtn.disabled=true;
      try{
        const result=await mutate(null,'create',{revision:0,site_revision:listData.site_revision,record_code:record.input.value,name:name.input.value,sources:chosen},status);
        if(result)dialog.close();
      }finally{creating=false;createBtn.disabled=false;}
    });
  }

  function renderDetail(campaign){
    if(!active()||selectedId!==campaign.id)return;
    const id=campaign.id,actions=campaign.actions||[],status=h('div',{class:'notice small',role:'status','aria-live':'polite'});
    const actionBar=h('div',{class:'actions campaign-actions'});let dirty=false;
    const heading=h('div',{class:'between'},h('div',{},h('h2',{},campaign.name),h('p',{class:'muted'},'الإصدار '+campaign.revision+' · '+(STATES[campaign.delivery_state]||campaign.state))),button('تحميل الحالة الحالية',()=>openDetail(id),'btn secondary small'));
    detail.replaceChildren(heading,h('p',{class:'muted small'},'رمز المادة: '+campaign.record_code+' · آخر تغيير: '+time(campaign.updated_at)),status);
    if(campaign.reason_code)detail.append(h('p',{class:'notice'},'سبب آخر إجراء: '+(REASONS[campaign.reason_code]||campaign.reason_code)));
    if(campaign.state==='submitted'&&!campaign.independent_review)detail.append(h('p',{class:'notice'},'هذه المسودة تحتاج مراجعًا آخر لديه صلاحية إدارة الصفحة وعضوية المساحة. منشئها ومحرروها ومقدّمها لا يعتمدونها أو يرفضونها.'));
    if(campaign.delivery_state==='authority_changed')detail.append(h('p',{class:'notice'},ERRORS.AD_CAMPAIGN_AUTHORITY_CHANGED));
    if(!campaign.site_record_published)detail.append(h('p',{class:'notice'},'مادة الإعلان المرتبطة غير منشورة ومفعّلة الآن. احفظ مادة الإعلان في الموقع ثم انشرها حتى يمكن جدولة عرضها.'));

    if(actions.includes('save')){
      const original=campaign.draft.creative;
      const fields={name:field('اسم الحملة الداخلي','text',campaign.draft.name,{required:true,maxlength:160}),
        title:field('عنوان الإعلان','text',original.title,{required:true,maxlength:1000}),
        body:field('نص الإعلان','textarea',original.body,{maxlength:6000,rows:5}),
        tag:field('عبارة قصيرة أعلى العنوان','text',original.tag,{maxlength:100}),
        url:field('الرابط المرتبط — اختياري','text',original.url,{maxlength:2048,dir:'ltr'}),
        media:field('مسار صورة أو فيديو محفوظ','text',original.media,{maxlength:2048,dir:'ltr'}),
        format:selectField('شكل الإعلان',Object.entries(FORMATS),original.format),
        placement:selectField('موضع العرض',Object.entries(PLACEMENTS),original.placement),
        media_type:selectField('نوع الوسائط',[['image','صورة'],['video','فيديو']],original.media_type),
        order:field('ترتيب المادة','number',original.order,{min:0,max:10000}),
        start:field('بداية العرض — توقيت جهازك','datetime-local',isoToLocalInput(original.start)),
        end:field('نهاية العرض — توقيت جهازك','datetime-local',isoToLocalInput(original.end))};
      const enabled=check('المادة مفعّلة',original.enabled),sources=Object.fromEntries(Object.entries(SOURCES).map(([key,label])=>[key,check(label,campaign.draft.sources.includes(key))]));
      const saveBtn=h('button',{type:'submit',class:'btn'},'حفظ مسودة الحملة');
      const draftPreview=h('div'),form=h('form',{class:'card campaign-form'},h('h3',{},'تحرير مسودة الحملة'),
        h('p',{class:'muted small'},'هذه نسخة الحملة من المادة المرتبطة. تغييرها لا يبدّل مسودة الموقع أو أي صورة معتمدة سابقة.'),fields.name.node,fields.title.node,fields.body.node,
        h('div',{class:'grid two'},fields.tag.node,fields.url.node,fields.format.node,fields.placement.node,fields.start.node,fields.end.node,fields.order.node,fields.media_type.node),
        fields.media.node,uploadControl(fields.media,fields.media_type,()=>markDirty()),enabled.node,
        h('fieldset',{},h('legend',{},'مصادر العرض — لا تُستخدم بيانات أشخاص للاستهداف'),Object.values(sources).map(item=>item.node)),
        h('p',{class:'muted small'},'الفترة تشمل البداية وتستثني النهاية. يلزم تاريخان قبل التقديم، وبحد أقصى ٣٦٦ يومًا. الصور والفيديوهات المعتمدة تُرفع إلى الموقع.'),
        saveBtn,draftPreview);
      function rawCreative(){return {...original,...Object.fromEntries(['title','body','tag','url','media','format','placement','media_type'].map(key=>[key,fields[key].input.value])),order:Number(fields.order.input.value),enabled:enabled.input.checked,start:localInputToISO(fields.start.input.value),end:localInputToISO(fields.end.input.value)};}
      function markDirty(){dirty=true;status.textContent='لديك تغييرات غير محفوظة. احفظ المسودة قبل تقديمها أو تنفيذ إجراء على الحملة.';for(const item of actionBar.querySelectorAll('button'))item.disabled=true;draftPreview.replaceChildren(previewCreative({...original,title:fields.title.input.value,body:fields.body.input.value,tag:fields.tag.input.value,media:fields.media.input.value,media_type:fields.media_type.input.value,format:fields.format.input.value,url:fields.url.input.value}));}
      form.addEventListener('input',markDirty);form.addEventListener('change',markDirty);
      let saving=false;
      form.addEventListener('submit',async event=>{
        event.preventDefault();if(saving||!form.reportValidity())return;
        saving=true;saveBtn.disabled=true;
        try{
          const record=rawCreative(),chosen=Object.keys(sources).filter(key=>sources[key].input.checked);
          if(!chosen.length)throw new Error('AD_CAMPAIGN_TARGETING_INVALID');
          if(record.start&&record.end&&Date.parse(record.start)>=Date.parse(record.end))throw new Error('AD_CAMPAIGN_WINDOW_INVALID');
          await mutate(id,'save',{revision:campaign.revision,name:fields.name.input.value,creative:record,sources:chosen},status);
        }catch(error){showFailure(status,error);}
        finally{saving=false;saveBtn.disabled=false;}
      });
      draftPreview.append(previewCreative(original));detail.append(form);
    }
    if(campaign.snapshot)detail.append(snapshotPanel(campaign.snapshot,campaign.approved_revision?'المادة المعتمدة المحفوظة':'المادة المقدمة للمراجعة'));
    else if(!actions.includes('save'))detail.append(h('section',{class:'card'},h('h3',{},'آخر مسودة محفوظة'),previewCreative(campaign.draft.creative)));
    for(const action of actions.filter(action=>action!=='save'))actionBar.append(button(ACTIONS[action],()=>{
      if(dirty){status.textContent='احفظ المسودة قبل تنفيذ الإجراء.';return;}
      actionForm(campaign,action);
    },['reject','revoke','end','archive'].includes(action)?'btn secondary':'btn'));
    if(actionBar.childElementCount)detail.append(h('section',{class:'card mini'},h('h3',{},'الإجراءات المتاحة الآن'),actionBar));
    else detail.append(h('p',{class:'notice small'},campaign.state==='archived'?'الحملة مؤرشفة. بقيت المادة المعتمدة وسجل القرارات محفوظين.':'لا توجد إجراءات تغيير متاحة لحسابك في هذه الحالة.'));
    detail.append(measurementPanel(campaign),historyPanel(campaign));
  }

  function uploadControl(path,type,onChange){
    return registeredMediaUpload({siteId:current.id,onUploaded(result){
      if(!active()||!path.node.isConnected)return;
      path.input.value=result.url;type.input.value=result.type;onChange();
    }});
  }

  function actionForm(campaign,action){
    const notes={submit:'ستُحفظ صورة ثابتة من المسودة الحالية للمراجعة. لا يبدأ العرض بهذا الإجراء.',approve:'راجع النص والوسائط والرابط ومصادر العرض والفترة. يُسجل اعتمادك لهذه الصورة وحدها؛ تبدأ الإتاحة بعد الجدولة.',reject:'يبقى الإعلان محجوبًا عن الجمهور. اختر ما يحتاج تعديله ليعيد المحرر تقديم مسودة.',schedule:'سيظهر الإعلان داخل نافذة الصورة المعتمدة ومصادرها، ما دام رمز الإعلان منشورًا ومفعّلًا وصلاحيات الاعتماد سارية.',pause:'يتوقف العرض عند تحديث الصفحة العامة التالي. لا تتغير المادة المعتمدة، ويمكن استئنافها أثناء فترة صلاحيتها.',resume:'سيُستأنف عرض الصورة المعتمدة نفسها داخل فترتها ومصادرها، بعد إعادة التحقق من الصلاحيات.',revise:'يُسحب العرض أو طلب المراجعة الحالي، وتبدأ مسودة جديدة تحتاج مراجعة مستقلة وجدولة جديدة.',revoke:'يسقط اعتماد الحملة ويُسحب عرضها. لا تُعاد للعرض إلا بمسودة ومراجعة جديدتين.',end:'ينتهي عرض الحملة. يمكنك مراجعة قياسها ثم أرشفتها؛ الاستئناف بعد الإنهاء غير متاح.',archive:'تُحفظ الحملة للرجوع إلى قراراتها وقياسها، ويبقى رمز إعلانها مرتبطًا بها. الأرشفة لا تعيد الإعلان إلى النشر غير المراجع.'};
    const status=h('div',{class:'notice small',role:'status','aria-live':'polite'}),form=h('form',{},h('p',{},notes[action]),status);
    if(['submit','approve','schedule','resume'].includes(action))form.append(campaign.snapshot?snapshotPanel(campaign.snapshot):previewCreative(campaign.draft.creative));
    const reason=['reject','revoke','pause','end','revise','archive'].includes(action)?selectField('سبب الإجراء',[['','اختر السبب'],...Object.entries(REASONS)],action==='end'?'completed':''):null;
    if(reason)form.append(reason.node);
    const reviewed=action==='approve'?check('راجعت المادة وإعداداتها وأعتمد هذه الصورة المحفوظة.'):null;if(reviewed)form.append(reviewed.node);
    const actBtn=h('button',{type:'submit',class:'btn'},ACTIONS[action]);
    form.append(h('div',{class:'actions'},actBtn));
    const dialog=modal(ACTIONS[action]+' · '+campaign.name,form,true);
    let acting=false;
    form.addEventListener('submit',async event=>{
      event.preventDefault();if(acting)return;
      if(reviewed&&!reviewed.input.checked){status.textContent='أكد مراجعتك للمادة قبل اعتمادها.';return;}
      if(['reject','revoke'].includes(action)&&!reason.input.value){status.textContent=ERRORS.AD_CAMPAIGN_REASON_REQUIRED;return;}
      acting=true;actBtn.disabled=true;
      try{
        const result=await mutate(campaign.id,action,{revision:campaign.revision,...(reason?{reason_code:reason.input.value}:{})},status);
        if(result)dialog.close();
      }finally{acting=false;actBtn.disabled=false;}
    });
  }

  function measurementPanel(campaign){
    const from=field('الاستلام من — توقيت جهازك','datetime-local'),until=field('الاستلام قبل — توقيت جهازك','datetime-local');
    const revision=field('إصدار المادة المعتمدة — فارغ لكل الإصدارات','number','',{min:1,step:1});
    const result=h('div'),status=h('p',{class:'muted small',role:'status','aria-live':'polite'});
    const form=h('form',{},h('div',{class:'grid two'},from.node,until.node,revision.node),h('button',{type:'submit',class:'btn secondary small'},'تحديث القياس'));
    const section=h('section',{class:'card campaign-measurement'},h('h3',{},'القياس المحلي المستلم'),
      h('p',{class:'muted small'},'أعداد ظهور ونقرات معلنة من المتصفح، وليست وصولًا موثّقًا أو عدد أشخاص. تُنسب فقط السجلات المقبولة لهذه الحملة وصورتها المعتمدة؛ لا تُضم الإعلانات القديمة غير المرتبطة.'),form,status,result);let sequence=0;
    async function load(){
      const request=++sequence;status.textContent='جارٍ تحميل الأعداد…';result.replaceChildren();
      try{
        const query=new URLSearchParams();if(from.input.value)query.set('received_from',localInputToISO(from.input.value));if(until.input.value)query.set('received_until',localInputToISO(until.input.value));if(revision.input.value)query.set('revision',revision.input.value);
        const data=await api(base+'/'+encodeURIComponent(campaign.id)+'/measurement?'+query);
        if(!active()||!section.isConnected||selectedId!==campaign.id||request!==sequence)return;
        const totals=data.totals||{};
        status.textContent='من '+time(data.received_from)+' إلى ما قبل '+time(data.received_until)+' · آخر استلام: '+time(totals.latest_received_at);
        result.append(h('div',{class:'kpi-grid'},[['ظهور معلن من المتصفح',totals.views],['نقرات مستلمة',totals.clicks],['نقرات ÷ ظهور',data.click_to_view_ratio===null?'غير متاح':number(data.click_to_view_ratio*100)+'٪']].map(([label,value])=>h('div',{class:'kpi compact'},h('span',{},label),h('strong',{},typeof value==='number'?number(value):value)))));
        if(!totals.views&&!totals.clicks)result.append(h('p',{class:'notice small'},'لا توجد سجلات منسوبة لهذه الحملة ضمن الفترة. لا يعني ذلك عدم مشاهدة الصفحة؛ تظهر هنا السجلات المقبولة عند وصولها فقط.'));
        if(data.breakdown?.length)result.append(dataTable(['إصدار المادة','المصدر','الظهور','النقرات'],
          data.breakdown.map(row=>[row.approved_revision,SOURCES[row.source]||row.source,number(row.views),number(row.clicks)])));
        if(data.breakdown_truncated)result.append(h('p',{class:'notice small'},'عُرض أحدث ١٠٠ صف تفصيلي. الإجماليات تشمل كل الفترة؛ اختر إصدارًا أو فترة أقصر للتفصيل.'));
      }catch(error){if(active()&&request===sequence){showFailure(status,error);result.replaceChildren();}}
    }
    form.addEventListener('submit',event=>{event.preventDefault();if(form.reportValidity())void load();});
    queueMicrotask(()=>{if(active()&&section.isConnected)void load();});return section;
  }

  function historyPanel(campaign){
    const rows=h('ol',{class:'campaign-history'}),more=h('div'),status=h('p',{class:'muted small',role:'status'});
    const section=h('section',{class:'card'},h('h3',{},'سجل التغييرات'),h('p',{class:'muted small'},'يسجّل الإجراء والإصدار والسبب ومرجع الصورة؛ لا تُنسخ النصوص والروابط إلى السجل العام.'),rows,more,status);
    function append(items){for(const item of items)rows.append(h('li',{},h('strong',{},ACTIONS[item.action]||item.action),h('span',{},' · إصدار '+item.revision+' · '+(STATES[item.to_state]||item.to_state)),h('small',{class:'muted'},time(item.created_at)+(item.actor_id===user.id?' · أنت':'')),item.reason_code?h('p',{},REASONS[item.reason_code]||item.reason_code):null,item.snapshot_revision?button('عرض المادة '+item.snapshot_revision,async()=>{try{const data=await api(base+'/'+encodeURIComponent(campaign.id)+'/snapshots/'+item.snapshot_revision);if(active())modal('المادة المحفوظة '+item.snapshot_revision,snapshotPanel(data.snapshot),true);}catch(error){status.textContent=errorText(error);}},'text-btn'):null));}
    function next(before){more.replaceChildren();if(before)more.append(button('تغييرات أقدم',async()=>{try{const data=await api(base+'/'+encodeURIComponent(campaign.id)+'/history?before='+before);if(active()&&section.isConnected){append(data.history);next(data.before);}}catch(error){status.textContent=errorText(error);}},'btn secondary small'));}
    append(campaign.history||[]);next(campaign.history_before);return section;
  }

  void loadList();
  return()=>{disposed=true;listSequence++;detailSequence++;mutationAttempt=null;};
}
