/** Scoped committee assignments and shift administration. */
import {newRequestKey,h,api,field,selectField,check,button,modal,toast,msg,isoToLocalInput,localInputToISO} from './ui.mjs';
const roleNames={event_manager:'مدير الفعالية',reception:'لجنة الاستقبال والتسجيل',scanner:'مسؤول مسح الدخول',committee_supervisor:'مشرف اللجان والدعوات',analyst:'محلل الحضور',auditor:'مدقق الحضور'};
const grantNames={
  'guests.read':'عرض الزوار','guests.register':'تسجيل الزوار','guests.checkin':'تأكيد الدخول والخروج',
  'guests.export':'تصدير بيانات الزوار','invitations.manage':'إدارة الدعوات','invitations.review':'مراجعة الردود',
  'policy.manage':'ضبط سياسة الدخول','committee.manage':'إدارة اللجنة',
  'certificates.manage':'إدارة الشهادات','certificates.issue':'إصدار الشهادات','certificates.revoke':'إلغاء الشهادات'
};
function preview(data,key){
  const grants=data.role_permissions?.[key];
  if(!Array.isArray(grants))return h('p',{class:'notice'},'تعذّرت قراءة صلاحيات هذا الدور. حدّث الصفحة لمراجعتها قبل الحفظ.');
  return h('div',{class:'notice committee-preview'},
    h('strong',{},'صلاحيات الحضور لهذا الدور'),
    h('div',{class:'actions'},grants.map(code=>h('span',{class:'tag'},grantNames[code]||code))),
    h('small',{},'تسري أثناء المناوبة بعد الموافقة. قد يملك العضو صلاحيات أخرى من تكليفات مختلفة.'));
}
function shiftLabel(row){
  if(row.status!=='active')return statusNames[row.status]||row.status;
  if(row.active===false||row.active===0)return 'الحساب معطّل';
  const now=Date.now();
  if(row.valid_until&&Date.parse(row.valid_until)<=now)return 'انتهت المناوبة';
  if(row.valid_from&&Date.parse(row.valid_from)>now)return 'مناوبة قادمة';
  return 'نشط';
}
const statusNames={active:'نشط',suspended:'موقوف',revoked:'ملغى'};
const errors={ASSIGNMENT_WINDOW_INVALID:'يجب أن تنتهي المناوبة بعد بدايتها.',USER_NAME_REQUIRED:'أدخل اسم العضو لإنشاء حسابه.',EMAIL_INVALID:'أدخل بريدًا إلكترونيًا صحيحًا.',ACTIVE_USER_NOT_FOUND:'لم يُعثر على حساب نشط بهذا البريد. أنشئ الحساب من إدارة الحسابات أولًا، ثم أضفه إلى اللجنة.',MEMBERSHIP_WINDOW_INVALID:'يجب أن تنتهي المناوبة بعد بدايتها.',COMMITTEE_WINDOW_INVALID:'يجب أن تنتهي المناوبة بعد بدايتها.',FORBIDDEN_PERMISSION:'لا تملك صلاحية إدارة اللجنة.',FORBIDDEN_SCOPE:'هذا التكليف خارج نطاق حسابك.'};
function message(error){return errors[error?.message]||msg(error);}
function schedule(value){return value?new Date(value).toLocaleString('ar-YE'):'دون تحديد';}
export async function renderCommittee({host,current,user}){
  const container=h('section',{class:'inv-admin committee-admin',dir:'rtl'});host.append(container);const base='/api/admin/events/'+encodeURIComponent(current.id);
  async function load(){container.replaceChildren(h('p',{class:'inv-empty',role:'status'},'جارٍ تحميل اللجنة…'));try{const access=current.permissions?{permissions:current.permissions}:await api(base+'/permissions');if(!(access.permissions||[]).includes('committee.manage')){container.replaceChildren(h('p',{class:'notice'},'إدارة اللجان غير متاحة لحسابك في هذه الفعالية.'));return;}const data=await api(base+'/committee');render(data);}catch(error){container.replaceChildren(h('div',{class:'inv-panel'},h('h2',{},'تعذر تحميل اللجنة'),h('p',{class:'muted'},message(error)),button('إعادة المحاولة',load)));}}
  function render(data){
    const rows=data.assignments||[];
    const roles=Array.isArray(data.roles)?data.roles:[];
    const add=button('إضافة عضو إلى اللجنة',()=>assign(data,roles));
    add.disabled=!roles.length;
    const active=rows.filter(row=>shiftLabel(row)==='نشط').length;
    container.replaceChildren(h('div',{class:'inv-hero'},h('div',{},h('span',{class:'eyebrow'},'فريق الفعالية'),h('h2',{},'اللجان ومناوبات العمل'),h('p',{},'امنح كل عضو صلاحية واضحة لهذه الفعالية وحدد متى يبدأ وينتهي تكليفه.')),add));container.append(h('div',{class:'inv-metrics'},[['التكليفات',rows.length],['ضمن المناوبة عند التحميل',active],['خارج المناوبة أو متوقفة',rows.length-active]].map(([label,value])=>h('div',{},h('span',{},label),h('strong',{},value)))));if(!roles.length)container.append(h('p',{class:'notice'},'تعذر تحميل قائمة الأدوار.'),button('تحديث الأدوار',load));if(!rows.length){container.append(h('div',{class:'inv-panel inv-empty'},h('h3',{},'كوّن فريق الاستقبال'),h('p',{class:'muted'},'أضف حساب عضو موجود وحدد دوره ومناوبته. لا يمنح التكليف وصولًا إلى فعاليات أخرى.')));return;}const table=h('table',{class:'inv-table'},h('thead',{},h('tr',{},['العضو','الدور','المناوبة','الحالة','الإجراء'].map(x=>h('th',{scope:'col'},x)))),h('tbody',{},rows.map(row=>h('tr',{},h('td',{'data-label':'العضو'},h('strong',{},row.name||'عضو'),h('small',{class:'muted',dir:'ltr'},row.phone||row.email),row.active===false?h('small',{class:'inv-feedback is-error'},'حساب العضو معطّل'):null),h('td',{'data-label':'الدور'},roleNames[row.role]||row.role),h('td',{'data-label':'المناوبة'},h('small',{},'من: '+schedule(row.valid_from)),h('small',{},'إلى: '+schedule(row.valid_until))),h('td',{'data-label':'الحالة'},h('span',{class:'inv-status inv-status-'+(shiftLabel(row)==='نشط'?'approved':row.status==='suspended'?'pending':'revoked')},shiftLabel(row))),h('td',{'data-label':'الإجراء'},button('تعديل التكليف',()=>edit(row,data),'btn secondary small'))))));container.append(h('section',{class:'inv-panel'},h('h2',{},'أعضاء اللجنة'),h('p',{class:'muted'},'التكليف النشط يعمل داخل مدة المناوبة فقط. تتبع التواريخ المعروضة توقيت هذا الجهاز.'),h('div',{class:'inv-table-wrap'},table)));}
  function membershipForm(title,fields,values,save){const status=h('p',{class:'inv-feedback',role:'status','aria-live':'polite'});const from=field('بداية المناوبة — اختياري','datetime-local',isoToLocalInput(values.valid_from));const until=field('نهاية المناوبة — اختياري','datetime-local',isoToLocalInput(values.valid_until));const submit=h('button',{type:'submit',class:'btn'},'حفظ التكليف');const form=h('form',{class:'inv-form'},fields,h('div',{class:'inv-form-grid'},from.node,until.node),h('p',{class:'muted small'},'الأوقات بحسب توقيت هذا الجهاز. ترك الوقت فارغًا يعني عدم تقييد بداية أو نهاية التكليف.'),status,submit);const dialog=modal(title,form);let busy=false,requestKey=newRequestKey();form.addEventListener('input',()=>{requestKey=newRequestKey();});form.addEventListener('submit',async event=>{event.preventDefault();if(busy||!form.reportValidity())return;status.classList.remove('is-error');try{if(from.input.value&&until.input.value&&from.input.value>=until.input.value)throw new Error('يجب أن تنتهي المناوبة بعد بدايتها.');busy=true;form.inert=true;submit.disabled=true;status.textContent='جارٍ حفظ التكليف…';const result=await save({request_key:requestKey,valid_from:from.input.value?localInputToISO(from.input.value):null,valid_until:until.input.value?localInputToISO(until.input.value):null});dialog.close();if(result)pending(result);else toast('تم تحديث التكليف.');await load();}catch(error){status.classList.add('is-error');status.textContent=message(error);}finally{busy=false;form.inert=false;submit.disabled=false;}});}
  function assign(data,roles){
    const phone=field('رقم هاتف العضو','tel','',{required:true,autocomplete:'tel',inputmode:'tel',dir:'ltr'});
    const create=check('طلب حساب محدود جديد إذا لم يوجد حساب بهذا الرقم',false);
    const name=field('اسم العضو الجديد','text','',{maxlength:120});
    name.node.hidden=true;
    name.input.disabled=true;
    create.input.addEventListener('change',()=>{
      name.node.hidden=!create.input.checked;
      name.input.disabled=!create.input.checked;
      name.input.required=create.input.checked;
    });
    const role=selectField('دور العضو',roles.map(key=>[key,roleNames[key]||key]),roles.includes('reception')?'reception':roles[0]);
    const detail=h('div',{'aria-live':'polite'});
    const quick=h('div',{class:'actions',role:'group','aria-label':'اختيار المهمة'});
    const presets=new Map();
    for(const [key,label] of [['reception','الاستقبال'],['scanner','مسح البطاقات'],['committee_supervisor','متابعة الدعوات'],['analyst','تحليل الحضور']]){
      if(!roles.includes(key))continue;
      const choice=h('button',{type:'button',onclick:()=>{
        role.input.value=key;
        role.input.dispatchEvent(new Event('input',{bubbles:true}));
        update();
      }},label);
      presets.set(key,choice);
      quick.append(choice);
    }
    function update(){
      for(const [key,item] of presets){
        const active=key===role.input.value;
        item.setAttribute('class',active?'btn small':'btn secondary small');
        item.setAttribute('aria-pressed',String(active));
      }
      detail.replaceChildren(preview(data,role.input.value));
    }
    role.input.addEventListener('change',update);
    update();
    membershipForm('إضافة عضو إلى اللجنة',h('div',{class:'inv-form'},
      phone.node,create.node,name.node,quick,role.node,detail),{},async window=>{
      if(create.input.checked&&!name.input.value.trim())throw new Error('أدخل اسم العضو الجديد.');
      return api(base+'/committee',{phone:phone.input.value.trim(),role:role.input.value,
        create_account:create.input.checked,name:create.input.checked?name.input.value.trim():'',...window});
    });
    phone.input.focus();
  }
  function pending(result){
    modal('طلب تكليف اللجنة',h('div',{class:'inv-form'},
      h('p',{},'بانتظار موافقة المشرف: '+result.supervisor_name),h('code',{},result.id),
      h('p',{},'لن يبدأ التكليف قبل الموافقة.'),
      h('a',{class:'btn secondary',href:'/account/request#'+encodeURIComponent(result.tracking_token),
        target:'_blank',rel:'noopener noreferrer'},'متابعة الطلب وتعيين كلمة المرور')));
  }
  function edit(row,data){
    const state=selectField('حالة التكليف',Object.entries(statusNames),row.status);
    membershipForm('تعديل تكليف '+(row.name||'العضو'),h('div',{class:'inv-form'},
      h('p',{},roleNames[row.role]||row.role),preview(data,row.role),state.node,
      h('p',{class:'muted small'},'لتغيير الدور، ألغِ هذا التكليف وأضف تكليفًا بالدور الجديد.')),row,
      async window=>{await api(base+'/committee/'+encodeURIComponent(row.id),{status:state.input.value,...window},'PATCH');});
  }
  await load();
}
