import {api,apiFile,check,download,field,h,msg,newRequestKey,selectField} from './ui.mjs';

export const ROLES={owner:'مالك المساحة',member:'عضو المساحة',creator:'منشئ السجل',assignee:'المكلّف بالسجل'};
export const FAMILIES={party:'طرف',product:'منتج',request:'طلب',order:'أمر',operation:'عملية',asset:'أصل',document:'مستند',custom:'تعريف مخصص'};
export const FIELD_TYPES={text:'نص قصير',long_text:'نص طويل',integer:'عدد صحيح',decimal:'عدد عشري دقيق',boolean:'نعم / لا',date:'تاريخ',datetime:'تاريخ ووقت',email:'بريد إلكتروني',phone:'هاتف',url:'رابط',enum:'خيار واحد',multienum:'خيارات متعددة',reference:'مرجع داخل المساحة'};
export const ACCESS_ACTIONS={read:'قراءة السجلات',create:'إنشاء سجل',update:'تعديل القيم',transition:'تنفيذ انتقال',archive:'أرشفة سجل',assign:'تعيين عضو',comment:'إضافة تعليق',export:'تصدير السجلات'};
export const DEFINITION_STATES={draft:'مسودة',submitted:'بانتظار المراجع',published:'منشور',rejected:'أعيد للمراجعة',archived:'مؤرشف'};
export const text=(value,fallback='')=>typeof value==='string'?value:value?.ar||value?.en||fallback;
export const copy=value=>structuredClone(value);
export const when=value=>value?new Date(value).toLocaleString('ar-YE'):'غير مسجل';
export const roleNames=values=>(values||[]).map(role=>ROLES[role]||role).join('، ')||'لا أحد ضمن هذه القائمة';
export const apiBase=tenantId=>'/api/account/tenants/'+encodeURIComponent(tenantId)+'/metadata';
export const refPath=(base,kind,definitionId='',query='',recordId='')=>base+'/references?'+new URLSearchParams({kind,...(definitionId?{definition_id:definitionId}:{}),...(recordId?{record_id:recordId}:{}),...(query?{q:query}:{})});

const ERRORS={
 SUBSCRIPTION_INACTIVE:'عقد المساحة لا يمنح استخدامًا جديدًا الآن. راجع الاشتراك؛ القراءة والرفض والإلغاء تبقى حسب صلاحياتك.',
 UNSUBSCRIBED_GRACE_ENDED:'انتهت المهلة المعلنة للعمليات الجديدة. راجع سياسة الإتاحة أو الاشتراك؛ هذا لا يعني فقد دورك في المساحة.',
 TENANT_FEATURE_DISABLED:'الميزة المطلوبة ليست ضمن إصدار الباقة النافذ. راجع العقد مع مالك المساحة.',
 METADATA_SCHEMA_INVALID:'راجع بنية التعريف والحقول والحالات والصلاحيات؛ لم تُحفظ المسودة.',
 METADATA_DEFINITION_NOT_FOUND:'التعريف غير متاح في نطاقك الحالي. ارجع إلى القائمة وحدّثها.',
 METADATA_RECORD_NOT_FOUND:'السجل غير متاح ضمن صلاحياتك الحالية. ارجع إلى القائمة وحدّثها.',
 METADATA_REVISION_CONFLICT:'تغير الإصدار منذ فتح الشاشة. احتفظ بتعديلاتك وافتح النسخة الحالية قبل إعادة الإرسال.',
 METADATA_DEFINITION_CONFLICT:'تغير التعريف منذ فتحه. حدّث النسخة وراجعها قبل إعادة الحفظ.',
 METADATA_RECORD_CONFLICT:'تغير السجل أو طلب المراجعة. افتح النسخة الحالية قبل اتخاذ إجراء جديد.',
 METADATA_REVIEW_INDEPENDENCE_REQUIRED:'يلزم مراجع نشط مستقل عن إعداد هذه النسخة وإرسالها.',
 METADATA_INDEPENDENT_REVIEW_REQUIRED:'اختر مراجعًا مستقلًا من الخيارات المتاحة؛ المساهم لا يعتمد عمله.',
 METADATA_REVIEWER_UNAVAILABLE:'المراجع لم يعد متاحًا أو مستقلًا. حدّث القائمة واختر مراجعًا مؤهلًا.',
 METADATA_REFERENCE_INVALID:'اختر مرجعًا متاحًا من المساحة نفسها؛ لا تدخل معرّفًا خارجيًا.',
 METADATA_FORBIDDEN:'صلاحياتك الحالية لا تسمح بهذه العملية. حدّث النطاق قبل المتابعة.',
 METADATA_FIELD_FORBIDDEN:'بعض الحقول لم تعد قابلة للكتابة. حدّث السجل وراجع الحقول المتاحة.',
 METADATA_CONDITION_INVALID:'راجع شروط الظهور والإلزام والحراسة ومراجع الحقول.',
 METADATA_PENDING_EXPIRED:'انتهت صلاحية طلب المراجعة. ثبّت انتهاءه ثم راجع الحالة قبل طلب جديد.',
 METADATA_PENDING_EXISTS:'يوجد طلب انتقال قيد المراجعة. راجعه أو ألغِه قبل إجراء جديد.',
 METADATA_EXPORT_TOO_LARGE:'النتائج تتجاوز حد التصدير. ضيّق التعريف أو الحالة أو البحث ثم أعد المحاولة.',
 METADATA_DEFINITION_NOT_PUBLISHED:'يلزم تعريف منشور وفعال لإنشاء سجلات جديدة.',
 METADATA_REQUEST_KEY_REUSED:'مرجع المحاولة مستخدم بمحتوى مختلف. راجع النتيجة الحالية قبل إنشاء محاولة مستقلة.'
};
Object.assign(ERRORS,{
 METADATA_RECORD_CHANGED:'تغير السجل. افتح نسخته الحالية قبل إعادة إرسال القيم أو اتخاذ قرار.',
 METADATA_IDEMPOTENCY_CONFLICT:'اختلف محتوى المحاولة المحفوظة. راجع النتيجة الحالية قبل إنشاء طلب جديد.',
 METADATA_RECEIPT_AUTHORITY_CHANGED:'تغيرت صلاحية المحاولة المحفوظة. حدّث المساحة وراجع العملية الحالية.',
 METADATA_FIELD_NOT_WRITABLE:'أحد الحقول لم يعد قابلًا للكتابة. حدّث النموذج والحقول المسموحة.',
 METADATA_FIELD_HIDDEN:'شرط الظهور أو الصلاحية يحجب حقلًا أُرسل. حدّث النموذج ولا ترسل قيمة محجوبة.',
 METADATA_REQUIRED_VALUE:'أكمل القيم المطلوبة الظاهرة قبل الحفظ أو الانتقال.',
 METADATA_REFERENCE_UNAVAILABLE:'لم يعد المرجع متاحًا. ابحث عن خيار مخوّل في المساحة نفسها.',
 METADATA_ASSIGNEE_UNAVAILABLE:'المكلّف لم يعد عضوًا مؤهلًا. حدّث خيارات التكليف.',
 METADATA_STATE_READ_ONLY:'حالة السجل الحالية لا تسمح بتعديل القيم. راجع الانتقالات المتاحة.',
 METADATA_APPROVAL_PENDING:'يوجد طلب اعتماد معلق؛ راجعه أو ألغِه قبل إجراء متعارض.',
 METADATA_APPROVAL_EXPIRED:'انتهت مهلة الاعتماد؛ ثبّت انتهاء الطلب قبل تقديمه مجددًا.',
 METADATA_APPROVAL_AUTHORITY_CHANGED:'تغيرت صلاحيات الطلب أو نسخته. ألغِ الطلب القديم وراجع شروط تقديم طلب جديد.',
 METADATA_APPROVAL_NOT_EXPIRED:'لم تنته مهلة الطلب بعد؛ لا يمكن تثبيت انتهائه الآن.',
 METADATA_REVIEWER_MUST_BE_INDEPENDENT:'يلزم مراجع مستقل عن إنشاء السجل والمساهمة فيه وطلب الانتقال.',
 METADATA_TRANSITION_REQUIRED_VALUES:'أكمل قيم الحقول التي يتطلبها الانتقال ثم حدّث الإجراءات.',
 METADATA_TRANSITION_GUARD:'شرط الانتقال غير متحقق في القيم الحالية.',
 METADATA_TRANSITION_PRIVATE_FIELDS:'يتطلب الانتقال حقولًا غير مخولة لك؛ راجع مسؤول التعريف دون طلب كشف قيمها.',
 METADATA_RECORD_LIMIT:'بلغت النتائج حد التشغيل. ضيّق المرشحات أو راجع مالك المساحة.',
 METADATA_EXPORT_ROW_LIMIT:'التصدير يتجاوز 2000 سجل مخوّل. ضيّق المرشحات؛ لم ينزل ملف مبتور.',
 METADATA_EXPORT_BYTE_LIMIT:'حجم التصدير يتجاوز 4 ميغابايت. ضيّق المرشحات؛ لم ينزل ملف جزئي.'
});
export function errorText(error){
 if(error?.status===401)return'انتهت جلسة الدخول. سجّل الدخول مجددًا ثم افتح المساحة.';
 if(error?.status===403)return ERRORS[error.message]||'لم تعد العملية متاحة لصلاحياتك الحالية. حدّث الصفحة أو راجع مالك المساحة.';
 if(ERRORS[error?.message])return ERRORS[error.message];
 if(/^METADATA_[A-Z0-9_]+$/.test(error?.message||''))return(error.status===409?'تغيرت الحالة أو الصلاحيات؛ افتح النسخة الحالية.':'تعذر إتمام العملية؛ راجع الحقول والخيارات المتاحة.')+' رمز المتابعة: '+error.message;
 return msg(error);
}
export function localButton(label,task,cls='btn secondary'){
 const node=h('button',{type:'button',class:cls,onclick:async()=>{if(node.disabled)return;node.disabled=true;try{await task();}finally{if(node.isConnected)node.disabled=false;}}},label);
 return node;
}
export function statusNode(){return h('p',{class:'metadata-status',role:'status','aria-live':'polite'});}
export function feedback(node,message,error=false){node.textContent=message;node.setAttribute('role',error?'alert':'status');node.classList.toggle('is-error',error);}
export function lockForm(form){const entries=[...form.querySelectorAll('input,select,textarea,button')].map(input=>[input,input.disabled]);for(const [input]of entries)input.disabled=true;form.setAttribute('aria-busy','true');return()=>{for(const [input,disabled]of entries)if(input.isConnected)input.disabled=disabled;form.removeAttribute('aria-busy');};}
export function requestKeyFor(form){let key=newRequestKey();const reset=()=>{key=newRequestKey();};form?.addEventListener('input',reset);form?.addEventListener('change',reset);return{get value(){return key;},reset};}
export function heading(title,description){return h('div',{class:'metadata-heading'},h('h2',{},title),description&&h('p',{class:'muted'},description));}
export function empty(message){return h('p',{class:'metadata-empty'},message);}
export function rolesEditor(label,value,onChange){
 const selected=new Set(value||[]),group=h('fieldset',{class:'metadata-role-set'},h('legend',{},label));
 for(const [key,name]of Object.entries(ROLES)){const control=check(name,selected.has(key));control.input.addEventListener('change',()=>{control.input.checked?selected.add(key):selected.delete(key);onChange([...selected]);});group.append(control.node);}
 return group;
}
export function bilingual(label,value,onChange,{required=false,max=120,multiline=false}={}){
 const ar=field(label+' — العربية',multiline?'textarea':'text',value?.ar||'',{maxlength:max,required,dir:'rtl'}),en=field(label+' — English',multiline?'textarea':'text',value?.en||'',{maxlength:max,required,dir:'ltr'});
 const change=()=>onChange({ar:ar.input.value,en:en.input.value});ar.input.addEventListener('input',change);en.input.addEventListener('input',change);
 return h('div',{class:'metadata-grid'},ar.node,en.node);
}
export function canonicalDecimal(value){
 const raw=String(value).trim();if(!/^-?\d+(?:\.\d+)?$/.test(raw))throw new Error('أدخل عددًا عشريًا دون صيغة أسية أو فواصل تجميع.');
 const negative=raw[0]==='-',parts=(negative?raw.slice(1):raw).split('.');const integer=parts[0].replace(/^0+(?=\d)/,'');const fraction=(parts[1]||'').replace(/0+$/,'');
 if(fraction.length>6||integer.length>13||(integer.length===13&&(integer>'1000000000000'||integer==='1000000000000'&&fraction)))throw new Error('العدد العشري حتى 6 منازل وقيمته المطلقة لا تتجاوز 1000000000000.');
 return(negative&&(integer!=='0'||fraction)?'-':'')+integer+(fraction?'.'+fraction:'');
}
export function present(value){return value!==undefined&&value!==null&&value!==''&&(!Array.isArray(value)||value.length>0);}
function compareDecimal(left,right){
 try{const a=canonicalDecimal(left),b=canonicalDecimal(right);if(a===b)return 0;const na=a[0]==='-',nb=b[0]==='-';if(na!==nb)return na?-1:1;const [ai,af='']=(na?a.slice(1):a).split('.'),[bi,bf='']=(nb?b.slice(1):b).split('.');const direction=na?-1:1;if(ai.length!==bi.length)return(ai.length>bi.length?1:-1)*direction;if(ai!==bi)return(ai>bi?1:-1)*direction;const width=Math.max(af.length,bf.length);return(af.padEnd(width,'0')>bf.padEnd(width,'0')?1:-1)*direction;}catch{return null;}
}
export function conditionMatches(condition,values,fields=[]){
 if(!condition)return true;
 if(Array.isArray(condition.all))return condition.all.every(item=>conditionMatches(item,values,fields));
 if(Array.isArray(condition.any))return condition.any.some(item=>conditionMatches(item,values,fields));
 if(condition.not)return!conditionMatches(condition.not,values,fields);
 const value=values[condition.field],expected=condition.value,op=condition.op;
 if(op==='present')return present(value);if(op==='absent')return!present(value);
 if(!present(value))return op==='ne'||op==='not_in';
 const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 if(op==='eq')return equal(value,expected);if(op==='ne')return!equal(value,expected);
 if(op==='in')return Array.isArray(expected)&&expected.some(item=>equal(item,value));
 if(op==='not_in')return Array.isArray(expected)&&!expected.some(item=>equal(item,value));
 if(op==='contains')return Array.isArray(value)?value.some(item=>equal(item,expected)):typeof value==='string'&&typeof expected==='string'&&value.includes(expected);
 const kind=fields.find(item=>item.key===condition.field)?.type;
 const order=['integer','decimal'].includes(kind)?compareDecimal(value,expected):value===expected?0:value>expected?1:-1;
 if(order===null)return false;return({gt:order>0,gte:order>=0,lt:order<0,lte:order<=0})[op]??false;
}
export function valueText(field,value,referenceLabel=''){
 if(value===undefined||value===null)return'غير محدد';
 if(field.type==='boolean')return value?'نعم':'لا';
 if(field.type==='reference')return referenceLabel||String(value);
 if(field.type==='enum')return text((field.options||[]).find(option=>option.value===value)?.label,String(value));
 if(field.type==='multienum')return(value||[]).map(item=>text((field.options||[]).find(option=>option.value===item)?.label,String(item))).join('، ')||'لا خيارات';
 if(field.type==='datetime')return when(value);
 return String(value);
}

/** A typed value control. References can only be selected from authorized choices. */
export function typedControl(spec,value,{base='',required=false,disabled=false,onChange=()=>{},isActive=()=>true,referenceLabel='',sourceDefinitionId='',recordId='',label=text(spec.label,spec.key)}={}){
 const root=h('div',{class:'metadata-typed'}),inputs=[];let input,read,clear,requiredNow=required,disabledNow=disabled;
 if(spec.type==='multienum'){
  const group=h('fieldset',{class:'metadata-options'},h('legend',{},label));const selected=new Set(Array.isArray(value)?value:[]);
  for(const option of spec.options||[]){const item=check(text(option.label,option.value),selected.has(option.value));inputs.push(item.input);item.input.addEventListener('change',()=>{item.input.checked?selected.add(option.value):selected.delete(option.value);onChange();});group.append(item.node);}
  root.append(group);read=()=>[...selected];clear=()=>{selected.clear();for(const el of inputs)el.checked=false;};
 }else if(spec.type==='reference'){
  const chosen=selectField(label,[['','اختر مرجعًا متاحًا']],value||'');input=chosen.input;inputs.push(input);if(present(value)){input.append(h('option',{value},referenceLabel||'المرجع المحفوظ · '+value));input.value=value;}
  const query=field('البحث في خيارات '+label,'search','',{maxlength:120}),status=statusNode();inputs.push(query.input);let sequence=0;
  const load=async()=>{const kind=spec.reference?.kind||'member';if(kind==='member'&&!sourceDefinitionId){feedback(status,'احفظ التعريف أولًا، ثم افتحه لاختيار مراجع الأعضاء ضمن نطاقه.');return;}const generation=++sequence;feedback(status,'جارٍ تحميل الخيارات…');try{const data=await api(refPath(base,kind,kind==='record'?spec.reference?.definition_id||'':kind==='member'?sourceDefinitionId:'',query.input.value.trim(),kind==='member'?recordId:''));if(!isActive()||generation!==sequence||!root.isConnected)return;const current=input.value,items=data.items||[];input.replaceChildren(h('option',{value:''},'اختر مرجعًا متاحًا'),...items.map(item=>h('option',{value:item.id},text(item.label,item.id))));if(current&&!items.some(item=>item.id===current))input.append(h('option',{value:current},'مرجع محفوظ خارج نتائج البحث الحالية'));input.value=current;feedback(status,items.length?'اختر من النتائج المسموحة.'+(data.truncated?' تظهر أول '+(data.limit||200)+' نتيجة؛ ضيّق البحث لخيارات أخرى.':''):'لا توجد خيارات متاحة بهذا البحث.');}catch(error){if(isActive()&&generation===sequence)feedback(status,errorText(error),true);}};
  const search=localButton('بحث الخيارات',load);inputs.push(search);input.addEventListener('change',onChange);root.append(chosen.node,h('div',{class:'metadata-reference-search'},query.node,search),status);
  read=()=>input.value||null;clear=()=>{input.value='';};
  queueMicrotask(()=>{if(!disabledNow&&isActive()&&root.isConnected)void load();});
 }else if(spec.type==='boolean'||spec.type==='enum'){
  const options=spec.type==='boolean'?[['','غير محدد'],['true','نعم'],['false','لا']]:[['','اختر قيمة'],...(spec.options||[]).map(option=>[option.value,text(option.label,option.value)])];
  const control=selectField(label,options,value===undefined||value===null?'':String(value));input=control.input;inputs.push(input);root.append(control.node);input.addEventListener('change',onChange);read=()=>input.value===''?null:spec.type==='boolean'?input.value==='true':input.value;clear=()=>{input.value='';};
 }else{
  const kind={long_text:'textarea',integer:'number',date:'date',datetime:'datetime-local',email:'email',phone:'tel',url:'url'}[spec.type]||'text';
  const initial=spec.type==='datetime'&&value&&!Number.isNaN(new Date(value).getTime())?new Date(value).toISOString().slice(0,19):value??'';
  const attrs={...(spec.max_length?{maxlength:spec.max_length}:{}),...(spec.type==='integer'?{step:1,min:spec.min??-1000000000000,max:spec.max??1000000000000}:{}),...(spec.type==='decimal'?{inputmode:'decimal',dir:'ltr',pattern:'-?[0-9]+(\\.[0-9]+)?'}:{}),...(spec.type==='datetime'?{step:1}:{}),...(['email','url','phone','date'].includes(spec.type)?{dir:'ltr'}:{})};
  const control=field(label,kind,initial,attrs);input=control.input;inputs.push(input);root.append(control.node);input.addEventListener('input',onChange);
  if(spec.type==='datetime')root.append(h('p',{class:'muted small'},'الوقت بتوقيت UTC، وليس التوقيت المحلي للجهاز.'));
  read=()=>{const current=input.value;if(current==='')return null;if(spec.type==='integer'){const number=Number(current);if(!Number.isSafeInteger(number))throw new Error('أدخل عددًا صحيحًا آمنًا للحقل '+label+'.');return number;}if(spec.type==='decimal')return canonicalDecimal(current);if(spec.type==='datetime'){const date=new Date(current+'Z');if(Number.isNaN(date.getTime()))throw new Error('اختر وقت UTC صالحًا للحقل '+label+'.');return date.toISOString();}return current;};clear=()=>{input.value='';};
 }
 if(text(spec.help))root.append(h('p',{class:'muted small'},text(spec.help)));
 function setRequired(next){requiredNow=next;if(input)input.required=next;root.dataset.required=String(next);}
 function setDisabled(next){disabledNow=next;for(const control of inputs)control.disabled=next;}
 setRequired(required);setDisabled(disabled);
 return{node:root,inputs,read,clear,setRequired,setDisabled,valid(){if(requiredNow&&!present(read()))return false;return inputs.every(control=>typeof control.reportValidity!=='function'||control.reportValidity());}};
}
export async function downloadResponse(path,name,type,isActive=()=>true){const response=await apiFile(path,undefined,false,'GET');const data=await response.text();if(isActive())download(name,data,type||response.headers.get('content-type')||'text/plain');}
