/** Event-scoped invitation administration and token-scoped public RSVP. */
import {h,root,api,field,selectField,check,button,modal,toast,brand,msg,download,isoToLocalInput,localInputToISO,eventConsentNotice} from './ui.mjs';

const statusNames={invited:'بانتظار الرد',pending:'بانتظار الاعتماد',pending_approval:'بانتظار الاعتماد',approved:'حضور معتمد',accepted:'تم التأكيد',rejected:'لم يُعتمد',declined:'اعتذر عن الحضور',revoked:'أُلغيت الدعوة',cancelled:'أُلغيت الدعوة',expired:'انتهت المهلة'};
const errors={EVENT_NOT_PUBLISHED:'لم تُنشر الفعالية بعد. تواصل مع المنظم أو حاول لاحقًا.',CAPACITY_BELOW_RESERVED:'السعة الجديدة أقل من عدد الحضور المعتمد. ارفع السعة أو راجع الدعوات أولًا.',DAY_HAS_APPROVALS:'هذا اليوم مرتبط بدعوات معتمدة، ولا يمكن حذفه الآن.',ENTRY_MODE_HAS_APPROVALS:'لا يمكن تغيير نمط الدخول بعد اعتماد دعوات.',TIMEZONE_HAS_APPROVALS:'لا يمكن تغيير المنطقة الزمنية بعد اعتماد دعوات.',ADMISSION_POLICY_HAS_APPROVALS:'توجد دعوات معتمدة مرتبطة بهذه الإعدادات. راجعها قبل التعديل.',UNDATED_APPROVALS_EXIST:'توجد دعوات معتمدة دون أيام محددة، وتحتاج إلى مراجعتها قبل إضافة الأيام.',REGISTRATION_WINDOW_INVALID:'يجب أن يكون إغلاق التسجيل بعد وقت فتحه.',DAY_NOT_IN_EVENT:'أحد الأيام غير موجود في جدول الفعالية.',DAY_INVALID_OR_DUPLICATE:'يوجد تاريخ غير صحيح أو مكرر.',DAYS_INVALID:'راجع تواريخ أيام الحضور.',INVITATION_NOT_PENDING_REVIEW:'حالة الدعوة تغيرت. حدّث القائمة قبل مراجعتها.',IMPORT_HEADERS_NAME_PHONE:'يجب أن يتضمن الملف عمودَي name وphone دون تكرار أسماء الأعمدة.',IMPORT_UNKNOWN_COLUMN:'يتضمن الملف أعمدة غير معروفة. استخدم القالب المرفق.',IMPORT_ONE_SHEET_REQUIRED:'استخدم ملف Excel بورقة واحدة للمدعوين.',IMPORT_XLSX_INVALID:'تعذر قراءة ملف Excel. احفظه بصيغة xlsx ثم حاول مجددًا.',IMPORT_CSV_INVALID:'تعذر قراءة ملف CSV. احفظه بترميز UTF-8.',IMPORT_COLUMN_COUNT:'بعض الصفوف تحتوي أعمدة أكثر من صف العناوين.',IMPORT_ALREADY_COMMITTED:'سبق استيراد هذه المعاينة. حدّث القائمة لمراجعة الدعوات.',IMPORT_PREVIEW_NOT_FOUND:'المعاينة غير موجودة. أعد فحص الملف.',GUEST_LIST_SCOPE:'قائمة المدعوين لا تنتمي إلى هذه الفعالية.',LEGACY_PASSES_REQUIRE_MIGRATION:'توجد بطاقات سابقة تحتاج إلى ترحيل قبل تفعيل هذا النظام. استخدم فعالية جديدة للحضور المنظّم أو اطلب ترحيل البطاقات القائمة.',INVITATION_REVISION_CONFLICT:'تغيّر رد المدعو. حدّث القائمة وراجع الرد الجديد قبل اعتماده.',ADMISSION_POLICY_REVISION_CONFLICT:'عدّل مستخدم آخر إعدادات الحضور. حدّث الصفحة ثم راجع التغييرات.',ADMISSION_REGISTRATION_DISABLED:'التسجيل مغلق حاليًا.',INVITATION_REQUIRED:'هذه فعالية خاصة. استخدم رابط دعوتك الشخصي.',INVITATION_INACTIVE:'هذه الدعوة غير نشطة. تواصل مع المنظم.',REGISTRATION_NOT_OPEN:'لم يبدأ التسجيل بعد.',REGISTRATION_CLOSED:'انتهت فترة التسجيل.',DAY_CAPACITY_FULL:'اكتملت السعة في أحد الأيام المختارة. اختر يومًا آخر.',ATTENDANCE_DAYS_REQUIRED_OR_INVALID:'اختر أيامًا من الأيام المسموحة في دعوتك.',GUEST_CONSENT_REQUIRED:'يلزم الموافقة على استخدام البيانات لتنظيم الحضور.',INVITATION_ALREADY_EXISTS:'هذا الهاتف لديه دعوة في الفعالية. ابحث في قائمة المدعوين.',MAX_COMPANIONS_INVALID:'عدد المرافقين يتجاوز الحد المسموح.',ATTENDANCE_ALREADY_STARTED:'بدأ استخدام بطاقة الدخول. تواصل مع الاستقبال لتعديل الحضور.',IMPORT_PREVIEW_EXPIRED:'انتهت مهلة المعاينة. أعد فحص الملف.',IMPORT_ERRORS_MUST_BE_FIXED:'صحح أخطاء الملف ثم أعد معاينته.',IMPORT_FILE_LIMIT:'يجب ألا يتجاوز حجم الملف 3 ميجابايت.',IMPORT_ROWS_1_TO_1000:'يجب أن يحتوي الملف من مدعو واحد إلى ألف مدعو.',GUEST_LIST_ALREADY_EXISTS:'توجد قائمة بهذا الاسم بالفعل.',DUPLICATE_PHONE_IN_FILE:'رقم الهاتف مكرر في الملف.',PHONE_INVALID:'أدخل رقم هاتف صحيحًا.',INVITATION_NOT_FOUND:'رابط الدعوة غير صالح أو استُبدل. تواصل مع المنظم للحصول على رابط جديد.',INVITATION_REVOKED:'ألغى المنظم هذه الدعوة.',INVITATION_EXPIRED:'انتهت صلاحية الدعوة.',RSVP_DEADLINE_PASSED:'انتهت مهلة تأكيد الحضور. تواصل مع المنظم.',RSVP_CLOSED:'أُغلق تأكيد الحضور لهذه الفعالية.',EVENT_PRIVATE:'هذه فعالية خاصة. استخدم رابط دعوتك الشخصي.',REGISTRATION_DISABLED:'التسجيل مغلق حاليًا.',DAY_CAPACITY_REACHED:'اكتملت السعة في أحد الأيام المختارة. اختر يومًا آخر أو تواصل مع المنظم.',DAY_CAPACITY_EXCEEDED:'لا توجد سعة كافية في أحد الأيام المختارة.',INVITATION_CAPACITY_EXCEEDED:'لا توجد سعة كافية في أحد الأيام المختارة.',CAPACITY_EXCEEDED:'لا توجد سعة كافية في أحد الأيام المختارة.',COMPANIONS_LIMIT:'عدد المرافقين يتجاوز العدد المسموح في دعوتك.',COMPANIONS_INVALID:'أدخل عددًا صحيحًا للمرافقين ضمن الحد المسموح.',INVITATION_DAYS_INVALID:'اختر أيامًا من الأيام المتاحة في دعوتك.',RSVP_DAYS_REQUIRED:'اختر يوم حضور واحدًا على الأقل.',GUEST_ALREADY_INVITED:'هذا الهاتف لديه دعوة في الفعالية. ابحث في قائمة المدعوين.',INVITATION_PHONE_EXISTS:'هذا الهاتف لديه دعوة في الفعالية.',IMPORT_INVALID:'صحح أخطاء الملف ثم أعد معاينته.',CONSENT_REQUIRED:'يلزم الموافقة على استخدام البيانات لتنظيم الحضور.'};
function friendly(error){return errors[error?.message]||msg(error);}
function statusBadge(status){return h('span',{class:'inv-status inv-status-'+String(status||'invited').replace(/[^a-z_]/g,'')},statusNames[status]||'قيد المتابعة');}
function dayLabel(date){if(!/^\d{4}-\d{2}-\d{2}$/.test(date)||Number.isNaN(Date.parse(date+'T12:00:00Z'))||new Date(date+'T12:00:00Z').toISOString().slice(0,10)!==date)return 'يوم غير صالح — راجع المنظم';try{return new Intl.DateTimeFormat('ar-YE',{weekday:'long',day:'numeric',month:'long',timeZone:'UTC'}).format(new Date(date+'T12:00:00Z'));}catch{return date;}}
function safePath(value){if(typeof value!=='string'||!value.trim())return '';try{const u=new URL(value,location.origin);return u.origin===location.origin?u.pathname+u.search+u.hash:'';}catch{return '';}}
function route(eventId){return '/api/admin/events/'+encodeURIComponent(eventId);}
function feedback(){return h('p',{class:'inv-feedback',role:'status','aria-live':'polite'});}
function lockInputs(scope){
  const controls=Array.from(scope.querySelectorAll?.('button,input,select,textarea')||[]).filter(control=>!control.disabled);
  scope.setAttribute('aria-busy','true');
  for(const control of controls)control.disabled=true;
  return ()=>{
    for(const control of controls)control.disabled=false;
    scope.setAttribute('aria-busy','false');
  };
}
function asyncForm(form,output,run,afterSave){
  let busy=false;
  form.addEventListener('input',()=>{
    if(!busy&&output.classList.contains?.('is-error')){
      output.classList.remove('is-error');
      output.textContent='';
    }
  });
  form.addEventListener('submit',async event=>{
    event.preventDefault();
    if(busy||!form.reportValidity())return;
    busy=true;
    const unlock=lockInputs(form);
    output.classList.remove('is-error');output.textContent='جارٍ الحفظ…';
    try{await run();}
    catch(error){output.classList.add('is-error');output.textContent=friendly(error);return;}
    finally{busy=false;unlock();}
    afterSave?.();
  });
}
function submit(label){return h('button',{type:'submit',class:'btn'},label);}
function loading(text='جارٍ تحميل الدعوات…'){return h('div',{class:'inv-empty',role:'status','aria-live':'polite'},h('span',{class:'inv-loader','aria-hidden':'true'}),h('p',{},text));}
function dayPicker(days,selected=[],legend='أيام الحضور',required=false){const set=new Set(selected);const items=days.map(day=>{const date=typeof day==='string'?day:day.date;const item=check(dayLabel(date),set.has(date));item.input.value=date;item.input.name='attendance_days';item.node.classList.add('inv-day');return item;});return{node:h('fieldset',{class:'inv-days',hidden:!items.length},h('legend',{},legend+(required?' *':'')),items.map(item=>item.node)),clear:()=>items.forEach(item=>item.input.checked=false),values:()=>items.filter(item=>item.input.checked).map(item=>item.input.value)};}
function panel(title,description,...children){return h('section',{class:'inv-panel'},h('div',{class:'inv-panel-heading'},h('h2',{},title),description?h('p',{class:'muted'},description):null),...children);}
function showLink(url,title='الدعوة جاهزة للمشاركة'){const path=safePath(url);if(!path)throw new Error('تعذر إنشاء رابط الدعوة.');const full=location.origin+path;const link=field('الرابط الشخصي','url',full,{readonly:true,dir:'ltr'});modal(title,h('div',{class:'inv-link-modal'},h('p',{class:'muted'},'أرسل هذا الرابط للمدعو نفسه؛ يتيح له تعديل الرد وعرض بطاقة الدخول بعد اعتماد الحضور.'),link.node,h('div',{class:'actions'},button('نسخ الرابط',async()=>{try{await navigator.clipboard.writeText(full);toast('نُسخ رابط الدعوة.');}catch{link.input.focus();link.input.select();toast('حدد الرابط لنسخه من المتصفح.');}}),h('a',{class:'btn secondary',href:path,target:'_blank',rel:'noopener noreferrer'},'فتح الدعوة'),navigator.share?button('مشاركة',async()=>{try{await navigator.share({title:'دعوتك إلى الفعالية',url:full});}catch(e){if(e.name!=='AbortError')throw e;}},'btn secondary'):null)));}
function confirmAction(title,description,label,action){const output=feedback();const dialog=modal(title,h('div',{},h('p',{},description),output,button(label,async()=>{try{await action();dialog.close();}catch(error){output.textContent=friendly(error);output.classList.add('is-error');}},'btn'),button('رجوع',()=>dialog.close(),'btn secondary')));}

export async function renderInvitations({host,current,user}){
  const container=h('div',{class:'inv-admin',dir:'rtl'});host.append(container);
  if(current.kind!=='event'){container.append(h('p',{class:'notice'},'إدارة الدعوات متاحة لإدارة الفعالية والمنصة من مساحة الفعالية.'));return;}
  const base=route(current.id);let data,view='guests',permissions=[];const can=action=>permissions.includes(action);
  // Keep filters local to this event, including across guest list refreshes.
  const filters={query:'',status:'',list:'',page:0};
  async function refresh(){container.replaceChildren(loading());try{const permissionResult=current.permissions?{permissions:current.permissions}:await api(base+'/permissions');permissions=permissionResult.permissions||[];if(!can('invitations.manage')){container.replaceChildren(panel('إدارة الدعوات غير متاحة','حسابك لا يملك صلاحية إدارة الدعوات لهذه الفعالية.'));return;}const [policy,lists,invitations]=await Promise.all([api(base+'/admission-policy'),api(base+'/guest-lists'),api(base+'/invitations')]);data={policy:policy.policy||policy,lists:lists.lists||[],invitations:invitations.invitations||[],confirmed_people:invitations.confirmed_people,admission_uses:invitations.admission_uses};render();}catch(error){container.replaceChildren(panel('تعذر تحميل الدعوات',friendly(error),button('إعادة المحاولة',refresh)));}}
  function render(focusTab=false){container.replaceChildren();const rows=data.invitations;const totals=[['الدعوات',rows.length],['حضور معتمد',rows.filter(x=>x.status==='approved').length],['بانتظار الاعتماد',rows.filter(x=>['pending','pending_approval'].includes(x.status)).length],['المرافقون المؤكدون',rows.filter(x=>x.status==='approved').reduce((n,x)=>n+Number(x.companions||0),0)],['إجمالي الحضور المؤكد',data.confirmed_people??rows.filter(x=>x.status==='approved').reduce((n,x)=>n+1+Number(x.companions||0),0)],['دخول مسجل عبر الأيام',data.admission_uses??0]];
    container.append(h('section',{class:'inv-hero'},h('div',{},h('span',{class:'eyebrow'},'إدارة الحضور'),h('h2',{},'من الدعوة إلى الاستقبال'),h('p',{},'قوائم واضحة، ردود المدعوين، وبطاقة دخول بعد اعتماد الحضور.')),h('div',{class:'inv-hero-actions'},h('a',{class:'btn secondary',href:'/e/'+encodeURIComponent(current.slug)+'/scan',target:'_blank',rel:'noopener'},'طرفية الاستقبال'),data.policy.visibility!=='private'?h('a',{class:'btn secondary',href:'/e/'+encodeURIComponent(current.slug)+'/register',target:'_blank',rel:'noopener'},'صفحة التسجيل'):null)),h('div',{class:'inv-metrics'},totals.map(([label,value])=>h('div',{},h('span',{},label),h('strong',{},value)))));
    const tabs=h('div',{class:'inv-tabs',role:'tablist','aria-label':'إدارة الدعوات'});
    const body=h('div',{id:'inv-workspace',class:'inv-workspace',role:'tabpanel','aria-labelledby':'inv-tab-'+view});
    let activeTab;
    for(const [key,label]of[['guests','المدعوون'],...(can('policy.manage')?[['policy','إعدادات الحضور']]:[]),['import','استيراد المدعوين']]){
      const b=button(label,()=>{
        if(view===key)return;
        view=key;render(true);
      },'inv-tab'+(view===key?' active':''));
      b.id='inv-tab-'+key;
      b.tabIndex=view===key?0:-1;
      if(view===key)activeTab=b;
      b.setAttribute('role','tab');b.setAttribute('aria-selected',String(view===key));
      b.setAttribute('aria-controls',body.id);tabs.append(b);
    }
    tabs.addEventListener('keydown',event=>{
      const items=[...tabs.children],index=items.indexOf(event.target);
      const next={ArrowLeft:index+1,ArrowRight:index-1,Home:0,End:items.length-1}[event.key];
      if(typeof next!=='number')return;
      event.preventDefault();items[(next+items.length)%items.length].focus();
    });
    container.append(tabs,body);
    if(focusTab)activeTab?.focus();
    if(view==='policy')renderPolicy(body);else if(view==='import')renderImport(body);else renderGuests(body);
  }
  function renderPolicy(body){const p=data.policy;const visibility=selectField('ظهور الفعالية',[['public','عامة — تظهر للجمهور'],['private','خاصة — بالدعوة فقط'],['unlisted','غير مدرجة — عبر الرابط']],p.visibility||'public');const timezone=field('المنطقة الزمنية','text',p.timezone||'Asia/Aden',{required:true,dir:'ltr',placeholder:'Asia/Aden'});const mode=selectField('اعتماد طلب الحضور',[['auto','اعتماد تلقائي حسب السعة'],['manual','مراجعة واعتماد من المنظم']],p.registration_mode||'auto');const entryMode=selectField('صلاحية الدخول',[['single','دخول مرة واحدة للفعالية'],['daily','دخول مرة واحدة في كل يوم']],p.entry_mode||'daily');const opens=field('فتح التسجيل — اختياري','datetime-local',isoToLocalInput(p.registration_opens_at));const closes=field('إغلاق التسجيل — اختياري','datetime-local',isoToLocalInput(p.registration_closes_at));const companions=field('الحد الأقصى للمرافقين لكل دعوة','number',p.max_companions??0,{min:0,max:50,step:1,required:true});const deadline=field('آخر موعد للرد — اختياري','datetime-local',isoToLocalInput(p.rsvp_deadline));const enabled=check('فتح استقبال تأكيدات الحضور',p.enabled!==false);const daysBox=h('div',{class:'inv-policy-days'});let days=(p.days||[]).map(day=>({...day}));
    function drawDays(){daysBox.replaceChildren();days.forEach((day,index)=>{const date=field('تاريخ اليوم '+(index+1),'date',day.date,{required:true});const capacity=field('سعة اليوم — تشمل المرافقين، 0 دون حد','number',day.capacity??1000,{required:true,min:0,step:1,max:1000000});date.input.addEventListener('input',()=>{day.date=date.input.value;});capacity.input.addEventListener('input',()=>{day.capacity=Number(capacity.input.value);});daysBox.append(h('div',{class:'inv-policy-day'},date.node,capacity.node,button('حذف اليوم',()=>{days.splice(index,1);drawDays();},'btn secondary')));});}
    drawDays();const output=feedback();const form=h('form',{class:'inv-form'},h('div',{class:'inv-form-grid'},visibility.node,timezone.node,mode.node,entryMode.node,companions.node,opens.node,closes.node,deadline.node),h('p',{class:'muted small'},'موعد الرد يُعرض حسب توقيت هذا الجهاز، ويحفظ كلحظة محددة. أيام الحضور تتبع المنطقة الزمنية للفعالية.'),enabled.node,h('h3',{},'أيام الحضور وسعتها'),h('p',{class:'muted'},'يحتسب المدعو ومرافقوه ضمن سعة كل يوم مختار.'),daysBox,button('إضافة يوم',()=>{days.push({date:'',capacity:1000});drawDays();},'btn secondary'),output,submit('حفظ إعدادات الحضور'));
    asyncForm(form,output,async()=>{const dates=days.map(x=>x.date);if(new Set(dates).size!==dates.length)throw new Error('لا يمكن تكرار يوم الحضور.');try{new Intl.DateTimeFormat('ar',{timeZone:timezone.input.value});}catch{throw new Error('استخدم اسم منطقة زمنية صحيحًا مثل Asia/Aden.');}await api(base+'/admission-policy',{...p,visibility:visibility.input.value,timezone:timezone.input.value.trim(),registration_mode:mode.input.value,entry_mode:entryMode.input.value,registration_opens_at:opens.input.value?localInputToISO(opens.input.value):null,registration_closes_at:closes.input.value?localInputToISO(closes.input.value):null,max_companions:Number(companions.input.value),rsvp_deadline:deadline.input.value?localInputToISO(deadline.input.value):null,enabled:enabled.input.checked,days},'PUT');toast('حُفظت إعدادات الحضور.');await refresh();});body.append(panel('إعدادات الحضور','تُطبَّق هذه الإعدادات على التسجيل والدعوات الجديدة.',form));}
  function createList(){const name=field('اسم القائمة','text','',{required:true,maxlength:120,placeholder:'مثال: كبار الزوار'});const output=feedback();const form=h('form',{class:'inv-form'},name.node,output,submit('إنشاء القائمة'));const dialog=modal('قائمة مدعوين جديدة',form);asyncForm(form,output,async()=>{await api(base+'/guest-lists',{name:name.input.value.trim()});dialog.close();toast('أُنشئت القائمة.');await refresh();});name.input.focus();}
  function createInvitation(){const name=field('اسم المدعو','text','',{required:true,maxlength:160,autocomplete:'name'});const phone=field('رقم الهاتف','tel','',{required:true,maxlength:24,autocomplete:'tel',inputmode:'tel',dir:'ltr',placeholder:'+967 777 123 456'});const list=selectField('قائمة المدعوين',[['','دون قائمة'],...data.lists.map(x=>[x.id,x.name])],'');const companions=field('المرافقون المسموحون','number',0,{min:0,max:data.policy.max_companions??0,step:1,required:true});const days=dayPicker(data.policy.days||[],(data.policy.days||[]).map(x=>x.date),'الأيام المتاحة في الدعوة',true);const output=feedback();const form=h('form',{class:'inv-form'},h('div',{class:'inv-form-grid'},name.node,phone.node,list.node,companions.node),days.node,output,submit('إنشاء الدعوة'));const dialog=modal('دعوة مدعو',form);asyncForm(form,output,async()=>{if((data.policy.days||[]).length&&!days.values().length)throw new Error('اختر يومًا واحدًا على الأقل.');const result=await api(base+'/invitations',{name:name.input.value.trim(),phone:phone.input.value.trim(),list_id:list.input.value||null,max_companions:Number(companions.input.value),days:days.values()});dialog.close();await refresh();showLink(result.invitation_url||'/invite/'+encodeURIComponent(result.token));});name.input.focus();}
  function renderGuests(body){
    const search=field('البحث في المدعوين','search',filters.query,{placeholder:'الاسم أو رقم الهاتف',autocomplete:'off'});
    const state=selectField('حالة الدعوة',[['','كل الحالات'],...Object.entries(statusNames).filter(([key])=>!['pending','cancelled'].includes(key))],filters.status);
    const list=selectField('القائمة',[['','كل القوائم'],...data.lists.map(x=>[x.id,x.name])],data.lists.some(x=>x.id===filters.list)?filters.list:'');
    const results=h('div',{class:'inv-results'}),count=h('p',{class:'muted',role:'status','aria-live':'polite'});
    const reset=button('مسح التصفية',()=>{
      search.input.value=state.input.value=list.input.value='';page=0;draw();search.input.focus();
    },'btn secondary');
    let page=filters.page;const pageSize=25;
    const digits=value=>value.replace(/[٠-٩۰-۹]/g,digit=>String(digit.charCodeAt(0)%16)).replace(/[()+ .-]/g,'');
    const draw=()=>{
      const query=search.input.value.trim().toLowerCase(),phone=digits(query);
      const filtered=data.invitations.filter(x=>{
        const status=({pending:'pending_approval',cancelled:'revoked'})[x.status]||x.status;
        return (!query||(x.name||'').toLowerCase().includes(query)||(phone&&digits(x.phone||'').includes(phone)))
          &&(!state.input.value||status===state.input.value)&&(!list.input.value||x.list_id===list.input.value);
      });
      page=Math.min(page,Math.max(0,Math.ceil(filtered.length/pageSize)-1));
      Object.assign(filters,{page,query:search.input.value,status:state.input.value,list:list.input.value});
      reset.hidden=!query&&!filters.status&&!filters.list;
      count.textContent=filtered.length+' دعوة من '+data.invitations.length;
      results.replaceChildren();
      if(!filtered.length){
        results.append(h('div',{class:'inv-empty'},h('h3',{},data.invitations.length?'لا توجد نتائج مطابقة':'ابدأ بقائمة المدعوين'),
          h('p',{class:'muted'},data.invitations.length?'عدّل البحث أو التصفية.':'أضف مدعوًا أو استورد قائمة، ثم شارك الروابط الشخصية مع المدعوين.')));
        return;
      }
      const table=h('table',{class:'inv-table'},h('thead',{},h('tr',{},['المدعو','الحالة','الأيام والمرافقون','القائمة','الإجراء'].map(x=>h('th',{scope:'col'},x)))));const tbody=h('tbody');for(const row of filtered.slice(page*pageSize,(page+1)*pageSize)){const actions=h('div',{class:'inv-row-actions'});if(can('invitations.review')&&['pending','pending_approval'].includes(row.status)){actions.append(button('اعتماد',async()=>{await api(base+'/invitations/'+encodeURIComponent(row.id)+'/review',{decision:'approve',revision:row.revision});toast('اعتمد الحضور.');await refresh();},'btn small'),button('رفض',()=>confirmAction('عدم اعتماد الحضور','لن تكون بطاقة الدخول متاحة لهذا الطلب.','تأكيد الرفض',async()=>{await api(base+'/invitations/'+encodeURIComponent(row.id)+'/review',{decision:'reject',revision:row.revision});await refresh();}),'btn secondary small'));}if(row.status==='approved'&&safePath(row.pass_url||''))actions.append(h('a',{class:'btn secondary small',href:safePath(row.pass_url),target:'_blank',rel:'noopener noreferrer'},'بطاقة الدخول'));if(!['revoked','cancelled','rejected'].includes(row.status)){actions.append(button('رابط جديد',()=>confirmAction('إصدار رابط شخصي جديد','سيُلغى الرابط السابق. أرسل الرابط الجديد إلى المدعو بعد إصداره.','إصدار الرابط',async()=>{const result=await api(base+'/invitations/'+encodeURIComponent(row.id)+'/rotate',{});showLink(result.invitation_url||'/invite/'+encodeURIComponent(result.token));}),'btn secondary small'),button('إلغاء الدعوة',()=>confirmAction('إلغاء الدعوة','سيُمنع الرد واستخدام بطاقة هذه الدعوة.','تأكيد الإلغاء',async()=>{await api(base+'/invitations/'+encodeURIComponent(row.id)+'/revoke',{});await refresh();}),'text-btn'));}tbody.append(h('tr',{},h('td',{'data-label':'المدعو'},h('strong',{},row.name||'مدعو'),h('span',{class:'inv-phone',dir:'ltr'},row.phone||'')),h('td',{'data-label':'الحالة'},statusBadge(row.status)),h('td',{'data-label':'الحضور'},h('span',{},(row.days||[]).length+' يوم'),h('small',{class:'muted'},'المرافقون: '+(row.companions||0)+' / '+(row.max_companions||0))),h('td',{'data-label':'القائمة'},data.lists.find(x=>x.id===row.list_id)?.name||'—'),h('td',{'data-label':'الإجراء'},actions)));}table.append(tbody);results.append(h('div',{class:'inv-table-wrap'},table));if(filtered.length>pageSize){const previous=button('السابق',()=>{page--;draw();},'btn secondary');previous.disabled=page===0;const next=button('التالي',()=>{page++;draw();},'btn secondary');next.disabled=(page+1)*pageSize>=filtered.length;results.append(h('div',{class:'inv-pagination'},previous,h('span',{},'صفحة '+(page+1)+' من '+Math.ceil(filtered.length/pageSize)),next));}};
    for(const input of[search.input,state.input,list.input])input.addEventListener(input===search.input?'input':'change',()=>{page=0;draw();});body.append(panel('المدعوون وقوائم الحضور','تابع الردود واعتمد الطلبات من هذه الشاشة.',h('div',{class:'actions'},button('إضافة مدعو',createInvitation),button('قائمة جديدة',createList,'btn secondary'),button('تحديث الردود',refresh,'btn secondary')),h('div',{class:'inv-filters'},search.node,state.node,list.node),h('div',{class:'inv-result-tools'},count,reset),results));draw();}
  function renderImport(body){const file=field('ملف المدعوين','file','',{accept:'.csv,.xlsx'});const list=selectField('القائمة المستهدفة',[['','دون قائمة'],...data.lists.map(x=>[x.id,x.name])],'');const output=feedback();const preview=h('div',{class:'inv-import-preview'});let approvedRows=null,previewListId=null,importId=null,previewGeneration=0;
    const clear=()=>{previewGeneration++;approvedRows=null;importId=null;preview.replaceChildren();output.textContent='';};file.input.addEventListener('change',clear);list.input.addEventListener('change',clear);
    const form=h('form',{class:'inv-form'},h('div',{class:'inv-form-grid'},file.node,list.node),h('p',{class:'muted'},'الأعمدة: name وphone وmax_companions وdays. افصل أيام الحضور بفاصلة منقوطة، مثل 2026-10-20;2026-10-21.'),button('تنزيل قالب CSV',()=>download('eventna-invitations.csv','\ufeffname,phone,max_companions,days\n','text/csv;charset=utf-8'),'btn secondary'),output,submit('معاينة وفحص الملف'));asyncForm(form,output,async()=>{const generation=previewGeneration;const chosen=file.input.files?.[0];if(!chosen)throw new Error('اختر ملف CSV أو Excel أولًا.');if(chosen.size>3*1024*1024)throw new Error('يجب ألا يزيد حجم الملف عن 3 ميجابايت.');const content=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(new Error('تعذر قراءة الملف.'));reader.readAsDataURL(chosen);});const result=await api(base+'/invitations/import/preview',{filename:chosen.name,content_base64:content,list_id:list.input.value||null});if(generation!==previewGeneration){output.textContent='تغير الملف أو القائمة. أعد المعاينة قبل الاستيراد.';return;}const importErrors=result.errors||[];approvedRows=importErrors.length?null:result.rows||[];importId=result.import_id||null;previewListId=list.input.value||null;output.textContent=(result.valid_count??result.rows?.length??0)+' صف صالح · '+importErrors.length+' خطأ';preview.replaceChildren();if(importErrors.length)preview.append(h('div',{class:'notice inv-import-errors',role:'alert'},h('strong',{},'صحح الأخطاء ثم أعد معاينة الملف.'),h('ul',{},importErrors.slice(0,50).map(x=>h('li',{},typeof x==='string'?x:('صف '+(x.row??x.row_number??'')+': '+(errors[x.error]||x.message||x.error||JSON.stringify(x))))))));const rows=result.rows||[];if(rows.length)preview.append(h('div',{class:'inv-table-wrap'},h('table',{class:'inv-table'},h('thead',{},h('tr',{},['الاسم','الهاتف','المرافقون','الأيام'].map(x=>h('th',{scope:'col'},x)))),h('tbody',{},rows.slice(0,20).map(x=>h('tr',{},h('td',{},x.name),h('td',{dir:'ltr'},x.phone),h('td',{},x.max_companions??0),h('td',{},Array.isArray(x.days)?x.days.join('، '):x.days||'—')))))),h('p',{class:'muted'},'تظهر أول '+Math.min(rows.length,20)+' نتيجة للمعاينة.'));if(approvedRows?.length)preview.append(button('اعتماد استيراد '+approvedRows.length+' مدعوًا',async()=>{if(!approvedRows)return;try{const result=await api(base+'/invitations/import/commit',{import_id:importId,rows:approvedRows,list_id:previewListId});approvedRows=null;toast('حُفظت الدعوات المستوردة.');await refresh();const created=result.invitations||result.created||[];if(Array.isArray(created)&&created.length)showImportedLinks(created);}catch(error){output.textContent=friendly(error);output.classList.add('is-error');}},'btn'));});body.append(panel('استيراد قائمة المدعوين','تتم مراجعة الملف قبل إنشاء أي دعوة. لا يُعتمد الملف مع وجود أخطاء.',form,preview));}
  function showImportedLinks(items){const links=items.filter(x=>x.invitation_url||x.token);if(!links.length)return;const content=links.map(x=>({name:x.invitation?.name||x.name||'',url:location.origin+safePath(x.invitation_url||'/invite/'+encodeURIComponent(x.token))}));modal('روابط الدعوات المستوردة',h('div',{},h('p',{class:'muted'},'احتفظ بالروابط وشارك كل رابط مع صاحبه. لن تظهر الروابط الشخصية في القائمة بعد إغلاق هذه النافذة.'),button('تنزيل الروابط',()=>download('invitation-links.json',JSON.stringify(content,null,2)),'btn'),h('div',{class:'inv-import-links'},content.map(x=>h('p',{},h('strong',{},x.name),h('a',{href:x.url,target:'_blank',rel:'noopener noreferrer'},'فتح الدعوة'))))));}
  await refresh();
}

function eventDateTime(value,timezone='Asia/Aden'){
  if(typeof value!=='string'||!value.trim()||!/(Z|[+-]\d{2}:\d{2})$/.test(value))return null;
  const date=new Date(value);if(Number.isNaN(date.getTime()))return null;
  const day=value.slice(0,10),calendar=new Date(day+'T00:00:00Z');
  if(!/^\d{4}-\d{2}-\d{2}T/.test(value)||Number.isNaN(calendar.getTime())||calendar.toISOString().slice(0,10)!==day)return null;
  try{return new Intl.DateTimeFormat('ar-YE',{timeZone:timezone,dateStyle:'long',timeStyle:'short'}).format(date);}catch{return null;}
}
function eventDetails(event,policy={}){
  const description=typeof event.description==='string'?event.description.trim():'';
  const location=typeof event.location==='string'?event.location.trim():'';
  let timezone=policy.timezone||'Asia/Aden';
  try{new Intl.DateTimeFormat('ar-YE',{timeZone:timezone});}catch{timezone='UTC';}
  const dateTime=value=>{const label=eventDateTime(value,timezone);return label?h('time',{datetime:value},label):null;};
  const start=dateTime(event.start),end=dateTime(event.end);
  if(!description&&!location&&!start&&!end)return null;
  return h('section',{class:'inv-public-card inv-event-details','aria-label':'تفاصيل الفعالية'},
    h('h2',{},'تفاصيل الفعالية'),
    description?h('p',{class:'inv-event-description'},description):null,
    h('dl',{class:'inv-event-meta'},start?h('div',{},h('dt',{},'بداية الجدول العام المنشور'),h('dd',{},start)):null,end?h('div',{},h('dt',{},'نهاية الجدول العام المنشور'),h('dd',{},end)):null,location?h('div',{class:'inv-event-location'},h('dt',{},'المكان'),h('dd',{},location)):null),
    start||end?h('p',{class:'inv-event-timezone'},'المواعيد بتوقيت '+(timezone==='Asia/Aden'?'عدن':timezone)):null,
    (start||end)&&(policy.days||[]).length?h('p',{class:'notice'},'الجدول العام المنشور مستقل عن أيام صلاحية الدعوة. اعتمد أيام الحضور المحددة في دعوتك؛ وعند اختلافها راجع المنظم.'):null);
}

function publicShell(title){document.documentElement.dir='rtl';document.documentElement.lang='ar';document.title=title+' | إيفنتنا';document.body.classList.add('invitation-surface');root.replaceChildren();const main=h('main',{class:'inv-public',dir:'rtl'});root.append(h('header',{class:'inv-public-header'},brand('إيفنتنا'),h('span',{class:'muted'},'دعوة وحضور')),main);return main;}
function renderPublicError(host,error,retry){host.replaceChildren(h('section',{class:'inv-public-card inv-empty'},h('span',{class:'inv-symbol','aria-hidden':'true'},'!'),h('h1',{},'تعذر فتح الدعوة'),h('p',{class:'muted'},friendly(error)),button('إعادة المحاولة',retry,'btn secondary')));}
function renderResponse(host,token,view,refresh){const invitation=view.invitation||{},event=view.event||{},policy=view.policy||{};const status=invitation.status||'invited';const active=!['revoked','cancelled','rejected','expired'].includes(status)&&policy.enabled!==false;const explicitDays=invitation.allowed_days||view.allowed_days;const daysAllowed=explicitDays?.length?explicitDays:(policy.days||[]).map(x=>typeof x==='string'?x:x.date);const title=event.title||'دعوتك إلى الفعالية';document.title=title+' | تأكيد الحضور';host.replaceChildren(h('section',{class:'inv-public-hero',tabindex:-1},h('span',{class:'eyebrow'},'دعوة خاصة بك'),h('h1',{},title),h('p',{},invitation.name?'أهلًا '+invitation.name+'، يسعدنا حضورك.':'يسعدنا حضورك.'),statusBadge(status)));const details=eventDetails(event,policy);if(details)host.append(details);
  const approved=status==='approved'&&invitation.response!=='declined';const qrPath=approved?safePath(view.qr_image_url||invitation.qr_image_url||''):'';const passPath=approved?safePath(view.pass_url||invitation.pass_url||''):'';if(approved){host.append(h('section',{class:'inv-pass inv-public-card'},h('div',{},h('span',{class:'eyebrow'},'بطاقة الحضور'),h('h2',{},'ننتظرك في الفعالية'),h('p',{class:'muted'},'اعرض هذه البطاقة عند الاستقبال. اعتماد الدعوة لا يعني تسجيل الدخول؛ يلزم تأكيد الخادم عند المسح.'),h('p',{class:'inv-pass-number',dir:'ltr'},view.guest_number||invitation.guest_number||'')),qrPath?h('img',{class:'inv-qr',src:qrPath,alt:'رمز QR لدخول '+(event.title||'الفعالية'),referrerpolicy:'no-referrer'}):h('p',{class:'notice'},'يجري تجهيز بطاقة الدخول. حدّث الدعوة أو تواصل مع المنظم.'),h('div',{class:'inv-pass-days'},(invitation.days||[]).map(d=>h('span',{class:'tag'},dayLabel(d)))),h('p',{},'المرافقون: '+(invitation.companions||0)),h('div',{class:'actions'},passPath?h('a',{class:'btn',href:passPath,rel:'noreferrer'},'عرض بطاقة الدخول'):null,button('طباعة البطاقة',()=>window.print(),'btn secondary'),button('تحديث الحالة',refresh,'btn secondary'))));}
  if(['pending','pending_approval'].includes(status))host.append(h('div',{class:'inv-public-notice',role:'status'},h('strong',{},'تم استلام ردك، وهو قيد مراجعة المنظم.'),h('p',{},'تظهر بطاقة الدخول هنا بعد الاعتماد. احتفظ برابطك وعد إليه لمعرفة الحالة.'),button('تحديث حالة الطلب',refresh,'btn secondary')));
  if(!active){host.append(h('section',{class:'inv-public-card'},h('h2',{},policy.enabled===false?'تعديل الرد غير متاح حاليًا':statusNames[status]||'تأكيد الحضور غير متاح'),h('p',{class:'muted'},'تواصل مع المنظم إذا احتجت إلى مساعدة.')));return;}
  const declined=status==='declined'||invitation.response==='declined';
  if(declined)host.append(h('section',{class:'inv-public-notice',role:'status'},
    h('strong',{},'تم تسجيل اعتذارك.'),
    h('p',{},'بطاقة الدخول غير متاحة. إذا تغيّرت خططك، يمكنك طلب الحضور مجددًا ضمن المهلة والسعة المتاحتين.')));
  const companions=field('عدد المرافقين','number',invitation.companions||0,{required:true,min:0,max:invitation.max_companions||0,step:1,inputmode:'numeric'});
  const days=dayPicker(daysAllowed,invitation.days?.length?invitation.days:daysAllowed,'اختر أيام حضورك',true);
  const consent=check('أوافق على استخدام بياناتي لتنظيم الدعوة والحضور.',false);
  const noticeConsent=event.published_notice?check('اطلعت على الخصوصية وشروط الاستخدام المعروضة وأوافق عليها، الإصدار '+event.published_notice.version+'.',false):null;
  const output=feedback();
  const summary=h('div',{class:'inv-response-summary','aria-live':'polite','aria-atomic':'true'});
  function updateSummary(){
    const selected=days.values();
    const total=companions.input.value!==''&&Number.isInteger(Number(companions.input.value))&&
      Number(companions.input.value)>=0&&Number(companions.input.value)<=(invitation.max_companions||0)
      ?String(1+Number(companions.input.value)):'—';
    summary.replaceChildren(h('strong',{},'عدد الحضور معك '+total),
      daysAllowed.length?h('span',{},selected.length?selected.map(dayLabel).join('، '):'لم تحدد يومًا بعد'):null);
  }
  const actions=h('div',{class:'inv-response-actions'},submit(approved?'حفظ تعديل الحضور':'تأكيد الحضور'));
  const form=h('form',{class:'inv-form'},days.node,companions.node,
    h('p',{class:'muted small'},'المسموح: '+(invitation.max_companions||0)+' مرافق'+(policy.registration_mode==='manual'?' · تُراجع التعديلات من المنظم قبل اعتمادها.':'')),
    summary,event.published_notice?eventConsentNotice(event.published_notice,event.published_notice.version):null,
    noticeConsent?.node,consent.node,output,actions);
  form.addEventListener('input',updateSummary);
  updateSummary();
  let saving=false;
  async function save(body){
    if(saving||!form.isConnected)return;
    saving=true;
    const unlock=lockInputs(host);
    try{
      const result=await api('/api/public/invitations/'+encodeURIComponent(token)+'/rsvp',body);
      if(!form.isConnected)return;
      // The POST returns the authorised view, including any change to the pass.
      if(result?.invitation)renderResponse(host,token,result,refresh);
      else await refresh();
      host.querySelector('.inv-public-hero')?.focus();
    }catch(error){
      if(error.status&&error.status<500&&![403,404,410].includes(error.status))throw error;
      // If a reply was lost the change may already have invalidated the old pass.
      if(form.isConnected)host.replaceChildren(h('section',{class:'inv-public-card',role:'alert'},
        h('h2',{},'تعذّر التحقق من حالة الدعوة'),
        h('p',{},'حدّث الحالة قبل إعادة الرد أو استخدام بطاقة الدخول. لن يُعاد إرسال طلبك تلقائيًا.'),
        button('التحقق من حالة الدعوة',refresh,'btn secondary')));
    }finally{saving=false;unlock();}
  }
  if(!declined)actions.append(button('أعتذر عن الحضور',()=>{
    if(saving)return;
    confirmAction('الاعتذار عن الحضور','سيُحدّث ردك ويُلغى استحقاق الدخول لهذه الدعوة.','تأكيد الاعتذار',
      ()=>save({response:'declined',companions:0,days:[],answers:{}}));
  },'btn secondary'));
  asyncForm(form,output,async()=>{
    if(!consent.input.checked)throw new Error('يلزم الموافقة على استخدام البيانات لتنظيم الحضور.');
    if(noticeConsent&&!noticeConsent.input.checked)throw new Error('اقرأ النص المعروض وأقرّ موافقتك على إصدار الخصوصية والشروط.');
    const selected=days.values();
    if(daysAllowed.length&&!selected.length)throw new Error('اختر يوم حضور واحدًا على الأقل.');
    const body={response:'accepted',companions:Number(companions.input.value),days:selected,consent:true,
      notice_version:event.published_notice?.version,...(noticeConsent?.input.checked===true?{notice_consent:true}:{}),answers:{}};
    if(approved&&body.companions===invitation.companions&&selected.length===invitation.days?.length&&selected.every(day=>invitation.days.includes(day))){
      output.textContent='لم يتغيّر عدد المرافقين أو أيام الحضور.';
      return;
    }
    if(approved&&policy.registration_mode==='manual'){
      output.textContent='';
      confirmAction('مراجعة تعديل الحضور','ستتوقف بطاقة الدخول الحالية عند تغيير الأيام أو المرافقين حتى يوافق المنظم من جديد.','إرسال التعديل للمراجعة',()=>save(body));
      return;
    }
    await save(body);
  });
  const guidance=policy.rsvp_deadline
    ?'آخر موعد للرد: '+(eventDateTime(policy.rsvp_deadline,policy.timezone||'Asia/Aden')||'تواصل مع المنظم للتحقق من الموعد')
    :daysAllowed.length?'اختر الأيام وأكّد عدد المرافقين.':'أكّد عدد المرافقين.';
  host.append(panel(approved?'تعديل ردك':declined?'طلب الحضور مجددًا':'هل ستنضم إلينا؟',guidance,form));
  host.append(h('p',{class:'inv-privacy-note'},'رابط الدعوة شخصي. لا تشاركه مع غير المدعو.'));
}
export async function invitationPage(token){const host=publicShell('دعوتك');async function refresh(){host.replaceChildren(loading('جارٍ فتح دعوتك…'));try{const view=await api('/api/public/invitations/'+encodeURIComponent(token));renderResponse(host,token,view,refresh);}catch(error){renderPublicError(host,error,refresh);}}await refresh();}
export async function invitationRegistrationPage(slug){const host=publicShell('تسجيل الحضور');async function load(){host.replaceChildren(loading('جارٍ تحميل تفاصيل الحضور…'));try{const view=await api('/api/public/events/'+encodeURIComponent(slug)+'/registration');const policy=view.policy||{},event=view.event||{};host.replaceChildren(h('section',{class:'inv-public-hero'},h('span',{class:'eyebrow'},'تسجيل الحضور'),h('h1',{},event.title||'انضم إلى الفعالية'),h('p',{},policy.registration_mode==='manual'?'أرسل طلبك، ثم تابع اعتماد الحضور وبطاقة الدخول من رابطك الشخصي.':'اختر أيام الزيارة واحصل على بطاقة حضورك حسب السعة المتاحة.')));const details=eventDetails(event,policy);if(details)host.append(details);if(policy.enabled===false){host.append(panel('التسجيل مغلق حاليًا','يرجى العودة لاحقًا أو التواصل مع المنظم.'));return;}const name=field('الاسم','text','',{required:true,autocomplete:'name',maxlength:160});const phone=field('رقم الهاتف','tel','',{required:true,autocomplete:'tel',inputmode:'tel',dir:'ltr',maxlength:24,placeholder:'+967 777 123 456'});const companions=field('عدد المرافقين','number',0,{required:true,min:0,max:policy.max_companions||0,step:1});const days=dayPicker(policy.days||[],[],'أيام الزيارة',true);const consent=check('أوافق على استخدام بياناتي لتنظيم الحضور.',false);const noticeConsent=event.published_notice?check('اطلعت على الخصوصية وشروط الاستخدام المعروضة وأوافق عليها، الإصدار '+event.published_notice.version+'.',false):null;const output=feedback();const form=h('form',{class:'inv-form'},name.node,phone.node,days.node,companions.node,event.published_notice?eventConsentNotice(event.published_notice,event.published_notice.version):null,noticeConsent?.node,consent.node,output,submit(policy.registration_mode==='manual'?'إرسال طلب الحضور':'تأكيد التسجيل'));asyncForm(form,output,async()=>{if(!consent.input.checked)throw new Error('يلزم الموافقة على استخدام البيانات لتنظيم الحضور.');if(noticeConsent&&!noticeConsent.input.checked)throw new Error('اقرأ النص المعروض وأقرّ موافقتك على إصدار الخصوصية والشروط.');if((policy.days||[]).length&&!days.values().length)throw new Error('اختر يوم حضور واحدًا على الأقل.');const result=await api('/api/public/events/'+encodeURIComponent(slug)+'/registration',{name:name.input.value.trim(),phone:phone.input.value.trim(),response:'accepted',companions:Number(companions.input.value),days:days.values(),consent:true,notice_version:event.published_notice?.version,...(noticeConsent?.input.checked===true?{notice_consent:true}:{}),answers:{}});const path=safePath(result.invitation_url||('/invite/'+encodeURIComponent(result.token)));if(result.verification_required)throw new Error('هذا الهاتف مسجل بالفعل. افتح رابط دعوتك السابق أو راجع الاستقبال للتحقق واستعادة الوصول.');if(!path||(!result.token&&!result.invitation_url))throw new Error('تعذر إظهار الدعوة. تواصل مع المنظم قبل تكرار التسجيل.');location.assign(path);});host.append(panel('بيانات حضورك','لا تحتاج إلى تثبيت تطبيق.',form));}catch(error){renderPublicError(host,error,load);}}await load();}

/** Small reception surface for accounts with guests.register; no invitation list access. */
export async function renderReception({host,current,user}){
  const container=h('section',{class:'inv-admin inv-reception',dir:'rtl'});host.append(container);const base=route(current.id);container.append(loading('جارٍ تجهيز التسجيل في الموقع…'));
  try{const access=current.permissions?{permissions:current.permissions}:await api(base+'/permissions');const permissions=access.permissions||[];if(!permissions.includes('guests.register')){container.replaceChildren(h('p',{class:'notice'},'التسجيل في الموقع غير متاح لحسابك.'));return;}const view=await api(base+'/on-site-registration');const policy=view.policy||{};const notice=view.event?.published_notice;const name=field('اسم الزائر','text','',{required:true,autocomplete:'off',maxlength:160});const phone=field('رقم هاتف الزائر','tel','',{required:true,autocomplete:'off',inputmode:'tel',dir:'ltr',maxlength:24});const companions=field('المرافقون الحاضرون','number',0,{required:true,min:0,max:policy.max_companions||0,step:1});const days=dayPicker(policy.days||[],[],'أيام الحضور',true);const consent=check('حصلت على موافقة الزائر على تسجيل بياناته للحضور.',false);const noticeConsent=notice?check('عرضت الخصوصية والشروط على الزائر وحصلت على موافقته على الإصدار '+notice.version+'. هذا إثبات إفادتي بصفتي موظفًا.',false):null;const approval=permissions.includes('invitations.review')&&policy.registration_mode==='manual'?check('اعتماد الحضور الآن بصفتي مخولًا بالمراجعة',false):null;const output=feedback();const receipt=h('div',{class:'inv-reception-receipt','aria-live':'polite'});const form=h('form',{class:'inv-form'},h('div',{class:'inv-form-grid'},name.node,phone.node,companions.node),days.node,notice?eventConsentNotice(notice,notice.version):null,noticeConsent?.node,consent.node,approval?.node,output,submit('تسجيل الزائر وإصدار الدعوة'));container.replaceChildren(panel('التسجيل الفوري في الموقع','سجّل الزائر ومرافقيه، ثم سلّمه رابط الدعوة أو بطاقة الحضور بعد الاعتماد.',form),receipt);
    form.addEventListener('input',()=>{
      receipt.replaceChildren();
      output.textContent='';
    });
    asyncForm(form,output,async()=>{if(!consent.input.checked)throw new Error('احصل على موافقة الزائر قبل تسجيل بياناته.');if(noticeConsent&&!noticeConsent.input.checked)throw new Error('اعرض النص المعتمد على الزائر وسجّل موافقته الصريحة أولًا.');if((policy.days||[]).length&&!days.values().length)throw new Error('اختر يوم حضور واحدًا على الأقل.');const result=await api(base+'/on-site-registration',{name:name.input.value.trim(),phone:phone.input.value.trim(),companions:Number(companions.input.value),days:days.values(),consent:true,notice_version:notice?.version,...(noticeConsent?.input.checked===true?{notice_consent:true}:{}),answers:{},approve:approval?.input.checked===true});const invite=result.invitation||{};output.textContent='حُفظ تسجيل الزائر.';receipt.replaceChildren(h('div',{class:'inv-panel inv-pass'},h('h2',{},invite.name||name.input.value),statusBadge(invite.status),result.qr_image_url&&safePath(result.qr_image_url)?h('img',{class:'inv-qr',src:safePath(result.qr_image_url),alt:'بطاقة حضور الزائر'}):h('p',{class:'muted'},'طلب الحضور بانتظار الاعتماد من المنظم.'),result.guest_number?h('p',{class:'inv-pass-number',dir:'ltr'},result.guest_number):null,h('div',{class:'actions'},result.pass_url&&safePath(result.pass_url)?h('a',{class:'btn',href:safePath(result.pass_url),target:'_blank',rel:'noopener noreferrer'},'فتح البطاقة وطباعتها'):null,result.invitation_url||result.token?button('تسليم رابط الدعوة',()=>showLink(result.invitation_url||'/invite/'+encodeURIComponent(result.token)),'btn secondary'):null)));name.input.value='';phone.input.value='';companions.input.value='0';consent.input.checked=false;if(noticeConsent)noticeConsent.input.checked=false;if(approval)approval.input.checked=false;days.clear();},()=>name.input.focus());}catch(error){container.replaceChildren(panel('تعذر تجهيز التسجيل',friendly(error),button('إعادة المحاولة',async()=>{container.remove();await renderReception({host,current,user});},'btn secondary')));}
}
