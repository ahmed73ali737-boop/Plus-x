import {api,field,h,selectField} from './ui.mjs';
import {conditionMatches,downloadResponse,empty,errorText,feedback,localButton,lockForm,present,refPath,requestKeyFor,statusNode,text,typedControl,valueText,when} from './metadata-common.mjs';
import {renderRecordAttachmentsPanel,renderRecordComputedCard,renderRecordWorkflowsPanel} from './metadata-extensions.mjs';

const HISTORY={create:'إنشاء السجل',update:'تعديل قيم السجل',assign:'تعيين عضو',comment:'تعليق',archive:'أرشفة السجل',transition:'انتقال حالة',propose:'طلب اعتماد انتقال',approve:'اعتماد انتقال',reject:'رفض طلب انتقال',cancel:'إلغاء طلب انتقال',expire:'انتهاء طلب انتقال',migrate:'ترحيل إصدار المخطط',migrate_rollback:'تراجع عن ترحيل المخطط'};
const queryString=filters=>new URLSearchParams(Object.fromEntries(Object.entries(filters).filter(([,value])=>value!==''&&value!==null&&value!==undefined))).toString();

function parseCsvRows(raw,fields){
 const lines=[];let row=[],cell='',inQuotes=false;
 const src=raw.replace(/^\uFEFF/,'');
 for(let i=0;i<src.length;i++){
  const ch=src[i];
  if(inQuotes){if(ch==='"'&&src[i+1]==='"'){cell+='"';i++;}else if(ch==='"'){inQuotes=false;}else{cell+=ch;}}
  else if(ch==='"'){inQuotes=true;}
  else if(ch===','){row.push(cell);cell='';}
  else if(ch==='\n'||ch==='\r'){if(ch==='\r'&&src[i+1]==='\n')i++;row.push(cell);if(row.some(c=>c.trim()!==''))lines.push(row);row=[];cell='';}
  else{cell+=ch;}
 }
 row.push(cell);if(row.some(c=>c.trim()!==''))lines.push(row);
 if(lines.length<2)throw new Error('ملف CSV يحتاج صف عناوين وصف بيانات واحد على الأقل.');
 const headers=lines[0].map(h=>h.trim()),byKey=new Map(fields.map(f=>[f.key,f]));
 return lines.slice(1).map(cols=>{
  const obj={};
  headers.forEach((key,idx)=>{
   const val=(cols[idx]??'').trim();if(val===''||!byKey.has(key))return;
   const kind=byKey.get(key).type;
   if(kind==='integer'){const n=Number(val);if(!Number.isSafeInteger(n))throw new Error('قيمة غير رقمية في العمود '+key);obj[key]=n;}
   else if(kind==='boolean'){obj[key]=['true','1','yes','نعم'].includes(val.toLowerCase());}
   else if(kind==='multienum'){obj[key]=val.split('|').map(x=>x.trim()).filter(Boolean);}
   else{obj[key]=val;}
  });
  return obj;
 });
}

function valueForm(schema,values,{base,definitionId='',recordId='',creating=false,writableFields=[],isActive,onDirty=()=>{}}){
 const root=h('div',{class:'metadata-record-fields'}),controls=new Map(),dirty=new Set(),current={...values},status=statusNode(),sections=new Map();
 const fields=schema.fields||[],allowed=new Set(writableFields);let updating=false;
 const permitted=spec=>spec.writable===true||allowed.has(spec.key);
 const visible=spec=>spec.visible_when?conditionMatches(spec.visible_when,current,fields):spec.visible!==false;
 const required=spec=>Boolean(spec.required||(spec.required_when?conditionMatches(spec.required_when,current,fields):spec.required_now));
 root.append(status);
 function area(spec){const key=spec.section||'',section=(schema.sections||[]).find(item=>item.key===key);if(!sections.has(key)){const group=h('section',{class:'metadata-record-section'},section&&h('h3',{},text(section.label,key))),grid=h('div',{class:'metadata-grid'});group.append(grid);root.append(group);sections.set(key,{group,grid});}return sections.get(key).grid;}
 function update(){
  if(updating)return;updating=true;
  for(const [key,item]of controls){try{current[key]=item.control?item.control.read():values[key];}catch{current[key]=undefined;}}
  for(const spec of fields){const item=controls.get(spec.key),shown=visible(spec);item.wrapper.hidden=!shown;if(item.control){item.control.setDisabled(!shown);item.control.setRequired(shown&&required(spec));}}
  for(const {group,grid}of sections.values())group.hidden=[...grid.children].every(child=>child.hidden);
  updating=false;
 }
 for(const spec of fields){
  if(creating&&!Object.prototype.hasOwnProperty.call(current,spec.key)&&spec.visible!==false&&Object.prototype.hasOwnProperty.call(spec,'default'))current[spec.key]=spec.default;
  const wrapper=h('div',{class:'metadata-record-value'});
  if(permitted(spec)){
   const control=typedControl(spec,current[spec.key],{base,sourceDefinitionId:definitionId,recordId,required:required(spec),isActive,onChange:()=>{dirty.add(spec.key);onDirty();update();}});wrapper.append(control.node);controls.set(spec.key,{wrapper,control});
  }else{wrapper.append(h('strong',{},text(spec.label,spec.key)),h('p',{class:'metadata-value-text'},Object.prototype.hasOwnProperty.call(values,spec.key)?valueText(spec,values[spec.key]):'غير متاح للكتابة'));controls.set(spec.key,{wrapper,control:null});}
  area(spec).append(wrapper);
 }
 update();
 return{node:root,read(){
  update();const result={};
  for(const spec of fields){const item=controls.get(spec.key);if(!item.control||!visible(spec)||!permitted(spec))continue;
   const value=item.control.read();if(required(spec)&&!present(value)){feedback(status,'أكمل الحقل المطلوب: '+text(spec.label,spec.key),true);throw new Error('راجع الحقول المطلوبة الظاهرة.');}
   if(!item.control.valid())throw new Error('راجع قيمة الحقل '+text(spec.label,spec.key)+'.');
   if(creating){if(present(value)||value===false||value===0)result[spec.key]=value;}else if(dirty.has(spec.key))result[spec.key]=value;
  }
  feedback(status,'');return result;
 },get dirty(){return dirty.size>0;}};
}

export function renderMetadataRecords({host,base,definitions=[],isActive=()=>true}){
 let disposed=false,sequence=0,filters={definition_id:'',state:'',q:''},offset=0,limit=50,listData=null,recordData=null,recordDirty=false;
 const page=h('section',{class:'metadata-records'}),status=statusNode(),navigation=h('div',{class:'metadata-record-nav'}),content=h('div');
 page.append(navigation,status,content);host.replaceChildren(page);
 const active=()=>!disposed&&page.isConnected&&isActive();
 const authorized=error=>{if(error.status===401||error.status===403&&!['SUBSCRIPTION_INACTIVE','UNSUBSCRIBED_GRACE_ENDED','TENANT_FEATURE_DISABLED'].includes(error.message)){recordData=null;listData=null;recordDirty=false;content.replaceChildren(empty('انتهى عرض البيانات لأن الحساب أو صلاحية هذا النطاق تغيرا.'));feedback(status,errorText(error),true);return false;}return true;};
 function leave(){return!recordDirty||window.confirm('لديك قيم سجل غير محفوظة. مغادرة المحرر دون حفظها؟');}
 function listNavigation(){navigation.replaceChildren(h('h2',{},'السجلات والإجراءات'),h('p',{class:'muted'},'سجلات أعمال داخل المساحة. القيم والأفعال والمراجع المعروضة تتبع صلاحياتك الحالية؛ لا تغيير تلقائي للحسابات أو الأنظمة المالية.'));}
 function backButton(){return localButton('العودة إلى قائمة السجلات',async()=>{if(leave())await loadList();});}
 function summaryPanel(data){
  const cards=[['السجلات المتاحة',data.total],['غير المؤرشفة',data.active],['المؤرشفة',data.archived],['طلبات اعتماد مفتوحة',data.pending?.open??0],['طلبات انتهت مهلة اعتمادها',data.pending?.expired??0]];
  const node=h('section',{class:'metadata-summary','aria-label':'ملخص السجلات المسموحة'},...cards.map(([label,count])=>h('div',{class:'metadata-stat'},h('strong',{},count),h('span',{},label))));
  if(data.by_state?.length){const states=listData?.form?.schema?.states||[];node.append(h('div',{class:'metadata-state-counts'},...data.by_state.map(item=>h('span',{class:'metadata-badge'},text(states.find(state=>state.key===item.state)?.label,item.state)+': '+item.count))));}
  return node;
 }
 async function loadList(nextOffset=0){
  const generation=++sequence;recordData=null;recordDirty=false;listNavigation();offset=nextOffset;content.replaceChildren(empty('جارٍ تحميل السجلات المسموحة…'));feedback(status,'');
  const params=queryString({...filters,offset,limit}),summaryParams=queryString(filters);
  const results=await Promise.allSettled([api(base+'/records?'+params),api(base+'/records-summary?'+summaryParams)]);
  if(!active()||generation!==sequence)return;
  if(results[0].status==='rejected'){const error=results[0].reason;if(authorized(error))content.replaceChildren(empty(errorText(error)),localButton('إعادة تحميل السجلات',()=>loadList(offset)));return;}
  listData=results[0].value;content.replaceChildren();
  if(results[1].status==='fulfilled')content.append(summaryPanel(results[1].value));else if(!authorized(results[1].reason))return;else content.append(h('p',{class:'notice'},'تعذر تحميل ملخص الأعداد. القائمة أدناه متاحة؛ الأعداد غير المحملة لا تعني صفرًا.'));
  const definition=selectField('تعريف السجلات',[['','كل التعريفات المتاحة'],...definitions.filter(row=>row.published_version).map(row=>[row.id,text(row.label||row.published_schema?.label,row.code)])],filters.definition_id),states=listData.form?.schema?.states||[],state=selectField('حالة السجل',[['','كل الحالات'],...states.map(item=>[item.key,text(item.label,item.key)])],filters.state),q=field('بحث في القيم المسموحة','search',filters.q,{maxlength:120});
  const form=h('form',{class:'metadata-filter-form'},h('div',{class:'metadata-grid'},definition.node,state.node,q.node),h('button',{type:'submit',class:'btn'},'تطبيق مرشحات السجلات'));
  definition.input.addEventListener('change',()=>{state.input.value='';});
  form.addEventListener('submit',event=>{event.preventDefault();filters={definition_id:definition.input.value,state:definition.input.value===filters.definition_id?state.input.value:'',q:q.input.value.trim()};void loadList();});
  content.append(form);
  const actions=h('div',{class:'actions'}),canCreate=Boolean(listData.form?.permissions?.create);
  if(canCreate)actions.append(localButton('إنشاء سجل جديد',createView,'btn'),localButton('استيراد سجلات',importView));
  else actions.append(h('p',{class:'muted small'},listData.form?.admission?.allowed===false?'إنشاء سجل جديد متوقف حاليًا: '+errorText({message:listData.form.admission.code}):filters.definition_id?'إنشاء سجل غير متاح في هذا التعريف ضمن حالتك وصلاحياتك الحالية.':'اختر تعريفًا منشورًا لعرض نموذج الإنشاء المتاح لك.'));
  const exportAllowed=listData.form?.permissions?.export??listData.permissions?.export;
  if(exportAllowed===true)actions.append(localButton('تنزيل السجلات المسموحة CSV',async()=>{const token=sequence;try{await downloadResponse(base+'/records-export?'+queryString(filters),'metadata-records.csv','text/csv;charset=utf-8',()=>active()&&token===sequence);}catch(error){if(active()&&token===sequence)feedback(status,errorText(error),true);}}));
  content.append(actions);
  if(!listData.records.length)content.append(empty('لا توجد سجلات متاحة تطابق هذه المرشحات.'));
  else{
   const schema=listData.form?.schema,columns=(schema?.list_columns||[]).map(key=>schema.fields.find(field=>field.key===key)).filter(Boolean);
   const table=h('table',{class:'metadata-table'},h('thead',{},h('tr',{},h('th',{scope:'col'},'الرقم'),h('th',{scope:'col'},'العنوان المتاح'),h('th',{scope:'col'},'الحالة'),...columns.map(field=>h('th',{scope:'col'},text(field.label,field.key))),h('th',{scope:'col'},'آخر تحديث'),h('th',{scope:'col'},'التفاصيل')))),rows=h('tbody');
   for(const record of listData.records){const open=localButton('فتح السجل '+(record.display_number||record.number),()=>loadRecord(record.id),'btn secondary small');rows.append(h('tr',{},h('td',{},record.display_number||record.number),h('td',{},record.title||'عنوان غير متاح'),h('td',{},record.archived?'مؤرشف':text(states.find(state=>state.key===record.state)?.label,record.state)),...columns.map(field=>h('td',{},Object.prototype.hasOwnProperty.call(record.values||{},field.key)?valueText(field,record.values[field.key],record.reference_labels?.[field.key]):'محجوب أو غير متاح')),h('td',{},when(record.updated_at)),h('td',{},open)));}
   table.append(rows);content.append(h('div',{class:'table-wrap'},table));
  }
  const previous=localButton('الصفحة السابقة',()=>loadList(Math.max(0,offset-limit))),next=localButton('الصفحة التالية',()=>loadList(offset+limit));previous.disabled=offset===0;next.disabled=offset+listData.records.length>=listData.total;
  content.append(h('nav',{class:'metadata-pagination','aria-label':'صفحات السجلات'},previous,h('span',{},'المعروض '+listData.records.length+' من '+listData.total),next));
 }
 function importView(){
  const generation=++sequence, current=()=>active()&&sequence===generation;
  const mode=selectField('صيغة الاستيراد',[['json','JSON (مصفوفة سجلات)'],['csv','CSV (صف عناوين بمفاتيح الحقول)']],'json');
  const filePicker=h('input',{type:'file',accept:'.json,.csv,text/csv,application/json','aria-label':'رفع ملف JSON أو CSV'});
  const input=h('textarea',{rows:8,dir:'ltr','aria-label':'صفوف السجلات JSON أو CSV',maxlength:65536});
  const notice=statusNode(),keys=requestKeyFor(),id=filters.definition_id;
  const writableFields=listData.form.schema.fields.filter(f=>f.writable===true);
  let validated=null;
  filePicker.addEventListener('change',async()=>{
   const f=filePicker.files?.[0];if(!f)return;
   if(f.name.toLowerCase().endsWith('.csv'))mode.input.value='csv';
   else if(f.name.toLowerCase().endsWith('.json'))mode.input.value='json';
   input.value=await f.text();recordDirty=true;validated=null;keys.reset();apply.disabled=true;feedback(notice,'تم تحميل الملف: '+f.name+' · اضغط معاينة الاستيراد.');
  });
  const preview=localButton('معاينة الاستيراد',async()=>{
   validated=null;apply.disabled=true;
   let rows;
   try{
    const raw=input.value.trim();
    if(mode.input.value==='csv'||(!raw.startsWith('[')&&raw.includes(','))){rows=parseCsvRows(raw,writableFields);}
    else{rows=JSON.parse(raw);}
   }catch(err){feedback(notice,err?.message&&mode.input.value==='csv'?err.message:'راجع صيغة JSON أو CSV قبل المعاينة.',true);return;}
   const body={rows,definition_id:id,request_key:keys.value};
   input.disabled=true;
   try{
    const result=await api(base+'/records-import-preview',body);
    if(!current())return;
    validated={...body,preview_hash:result.preview_hash};
    feedback(notice,'عدد السجلات الصالحة '+result.count+' · إصدار التعريف '+result.version+' · لم تُحفظ بعد.');
    apply.disabled=false;
   }catch(error){
    const row=/^METADATA_ROW_(\d+)_/.exec(error.message);
    if(current()&&authorized(error))feedback(notice,row?'راجع قيم الصف '+row[1]+' ونوع كل حقل.':errorText(error),true);
   }finally{input.disabled=false;}
  });
  const apply=localButton('تأكيد استيراد الدفعة',async()=>{
   if(!validated||!current())return;
   input.disabled=preview.disabled=true;
   try{
    const result=await api(base+'/records-import',validated);
    if(!current())return;
    recordDirty=false;validated=null;
    await loadList();
    if(active())feedback(status,'تم حفظ '+result.record_ids.length+' من السجلات.');
   }catch(error){
    if(current()&&authorized(error))feedback(notice,error.message==='METADATA_IMPORT_STALE'?'تغيّر التعريف أو الصلاحيات. أعد المعاينة.':errorText(error),true);
   }finally{input.disabled=preview.disabled=false;}
  });
  apply.disabled=true;
  input.addEventListener('input',()=>{recordDirty=true;validated=null;keys.reset();apply.disabled=true;feedback(notice,'');});
  navigation.replaceChildren(backButton(),h('h2',{},'استيراد سجلات (JSON / CSV)'));
  content.replaceChildren(h('section',{class:'metadata-card'},
   h('p',{},'ارفع ملف CSV أو JSON أو ألصق من سجل واحد إلى 25 سجلًا باستخدام مفاتيح الحقول الموضحة. تُحفظ الدفعة كاملة أو تُلغى كاملة دون أثر جزئي.'),
   h('p',{dir:'ltr'},writableFields.map(f=>f.key+' ('+f.type+')').join(', ')),
   h('div',{class:'metadata-inline-row'},mode.node,filePicker),
   input,notice,h('div',{class:'actions'},preview,apply)));
 }
 function createView(){
  if(!listData?.form?.permissions?.create)return;
  ++sequence;recordDirty=false;const schema=listData.form.schema;
  navigation.replaceChildren(backButton(),h('h2',{},'إنشاء سجل · '+text(schema.label)),h('p',{class:'muted'},'يُثبت السجل على الإصدار المنشور الحالي. الحقول المحجوبة لا تدخل الطلب.'));
  const form=h('form',{class:'metadata-card'}),notice=statusNode(),keys=requestKeyFor(form),fields=valueForm(schema,{}, {base,definitionId:filters.definition_id,creating:true,writableFields:listData.form.permissions.writable_fields||[],isActive:active,onDirty:()=>{recordDirty=true;keys.reset();}});
  const assignee=listData.form.permissions.assign?typedControl({key:'assignee',type:'reference',label:{ar:'عضو مكلّف عند الإنشاء — اختياري',en:'Initial assignee'},reference:{kind:'member'}},null,{base,sourceDefinitionId:filters.definition_id,isActive:active,onChange:()=>{recordDirty=true;keys.reset();}}):null;
  form.append(fields.node,...(assignee?[assignee.node]:[]),notice,h('button',{type:'submit',class:'btn'},'حفظ السجل الجديد'));let busy=false;
  form.addEventListener('submit',async event=>{event.preventDefault();if(busy||!active())return;
   let values;try{values=fields.read();}catch(error){feedback(notice,error.message,true);return;}
   busy=true;const unlock=lockForm(form);feedback(notice,'جارٍ إنشاء السجل…');
   try{const assigned=assignee?.read(),result=await api(base+'/records',{definition_id:filters.definition_id,values,...(assigned?{assignee_id:assigned}:{}),request_key:keys.value});if(!active())return;recordDirty=false;keys.reset();if(result.access_lost||result.record.readable===false){await loadList();if(active())feedback(status,'حُفظ السجل، لكن السياسة الحالية لا تمنحك قراءة تفاصيله.');}else await loadRecord(result.record.id);}catch(error){if(active()&&authorized(error))feedback(notice,errorText(error),true);}finally{busy=false;unlock();}
  });content.replaceChildren(form);feedback(status,'');
 }
 async function loadRecord(id){
  const generation=++sequence;recordDirty=false;content.replaceChildren(empty('جارٍ تحميل السجل وصلاحياته…'));feedback(status,'');
  try{const data=await api(base+'/records/'+encodeURIComponent(id));if(!active()||generation!==sequence)return;recordData=data;drawRecord();}catch(error){if(active()&&generation===sequence&&authorized(error))content.replaceChildren(empty(errorText(error)),backButton(),localButton('إعادة تحميل السجل',()=>loadRecord(id)));}
 }
 async function mutate(path,body,form,notice,keys,method='POST'){
  if(!active()||!recordData)return;if(path&&recordDirty&&!window.confirm('توجد قيم غير محفوظة في محرر السجل. متابعة هذا الإجراء وإعادة تحميل السجل دون حفظها؟'))return;const id=recordData.record.id,revision=recordData.record.revision,generation=sequence,unlock=lockForm(form);feedback(notice,'جارٍ تسجيل العملية…');
  try{const result=await api(base+'/records/'+encodeURIComponent(id)+path,{...body,revision,request_key:keys.value},method);if(!active()||generation!==sequence)return;keys.reset();recordDirty=false;if(result.access_lost||result.record?.readable===false){recordData=null;await loadList();if(active())feedback(status,'سُجلت العملية وتغير نطاق القراءة؛ لم تعد تفاصيل هذا السجل متاحة لك.');}else await loadRecord(id);}catch(error){if(active()&&generation===sequence&&authorized(error))feedback(notice,errorText(error)+(error.status===409?' حدّث السجل؛ لن يعاد تطبيق الطلب تلقائيًا على إصدار مختلف.':''),true);}finally{unlock();}
 }
 function recordValues(data){
  const node=h('div',{class:'metadata-detail-values'}),record=data.record;
  for(const spec of data.schema.fields||[]){if(!Object.prototype.hasOwnProperty.call(record.values||{},spec.key))continue;node.append(h('section',{class:'metadata-value-card'},h('h3',{},text(spec.label,spec.key)),h('p',{class:'metadata-value-text'},valueText(spec,record.values[spec.key],record.reference_labels?.[spec.key]))));}
  if(!node.childElementCount)node.append(empty('لا توجد قيم حقول متاحة للعرض في هذا السجل.'));
  if(record.redacted_fields?.length)node.append(h('p',{class:'notice'},'بعض الحقول محجوبة بحسب الصلاحيات أو شروط الظهور الحالية. لا تعرض القيم ولا تدرج في التصدير.'));
  return node;
 }
 function updateForm(data){
  const form=h('form',{class:'metadata-card'}),notice=statusNode(),keys=requestKeyFor(form),values=valueForm(data.schema,data.record.values||{}, {base,definitionId:data.record.definition_id,recordId:data.record.id,writableFields:data.permissions.writable_fields||[],isActive:active,onDirty:()=>{recordDirty=true;keys.reset();}});
  form.append(h('h3',{},'تعديل القيم المتاحة'),h('p',{class:'muted small'},'ترسل فقط القيم التي غيرتها وكانت ظاهرة وقابلة للكتابة. الحقول المحجوبة تبقى خارج الطلب.'),values.node,notice,h('button',{type:'submit',class:'btn'},'حفظ تعديل السجل'));
  let busy=false;form.addEventListener('submit',async event=>{event.preventDefault();if(busy)return;let patch;try{patch=values.read();}catch(error){feedback(notice,error.message,true);return;}if(!Object.keys(patch).length){feedback(notice,'لا توجد قيم ظاهرة معدلة للحفظ.');return;}busy=true;try{await mutate('',{values:patch},form,notice,keys,'PATCH');}finally{busy=false;}});return form;
 }
 function assignmentForm(data){
  const form=h('form',{class:'metadata-card'}),notice=statusNode(),keys=requestKeyFor(form),spec={key:'assignee',type:'reference',label:{ar:'العضو المكلّف',en:'Assignee'},reference:{kind:'member'}},control=typedControl(spec,data.record.assignee_id,{base,sourceDefinitionId:data.record.definition_id,recordId:data.record.id,isActive:active,onChange:()=>keys.reset()});
  form.append(h('h3',{},'تعيين المسؤول'),control.node,h('p',{class:'muted small'},'اختر عضوًا حاليًا من الخيارات المسموحة. الخيار الفارغ يسحب التكليف دون حذف السجل.'),notice,h('button',{type:'submit',class:'btn secondary'},'حفظ التكليف'));let busy=false;form.addEventListener('submit',async event=>{event.preventDefault();if(busy)return;busy=true;try{await mutate('/assign',{assignee_id:control.read()},form,notice,keys);}finally{busy=false;}});return form;
 }
 function commentForm(){
  const text=field('نص التعليق','textarea','',{required:true,minlength:1,maxlength:2000}),form=h('form',{class:'metadata-card'},h('h3',{},'إضافة تعليق'),h('p',{class:'muted small'},'يظهر التعليق للمخولين بقراءة السجل؛ لا تنسخ إليه قيمة حقل محجوب عنهم.'),text.node),notice=statusNode(),keys=requestKeyFor(form);form.append(notice,h('button',{type:'submit',class:'btn secondary'},'تسجيل التعليق'));let busy=false;form.addEventListener('submit',async event=>{event.preventDefault();if(busy||!text.input.reportValidity())return;busy=true;try{await mutate('/comments',{text:text.input.value.trim()},form,notice,keys);}finally{busy=false;}});return form;
 }
 function transitionForm(data){
  const available=data.actions||[];if(data.admission?.actions?.allowed===false)return h('p',{class:'notice'},'تنفيذ انتقال جديد متوقف حاليًا: '+errorText({message:data.admission.actions.code})+' تبقى قرارات الرفض أو الإلغاء أو تثبيت الانتهاء متاحة بحسب صلاحيتك.');if(!available.length)return empty('لا توجد انتقالات متاحة الآن. قد تمنعها الحالة أو القيم المطلوبة أو الصلاحية الحالية.');
  const selected=selectField('الانتقال المطلوب',available.map(action=>[action.key,text(action.label,action.key)]),available[0].key),details=h('div'),form=h('form',{class:'metadata-card'},h('h3',{},'إجراء على السجل'),selected.node,details),notice=statusNode(),keys=requestKeyFor(form),send=h('button',{type:'submit',class:'btn'},'تنفيذ الانتقال');let reason,reviewer,busy=false;
  function draw(){const action=available.find(item=>item.key===selected.input.value);reason=field('سبب الانتقال','textarea','',{required:Boolean(action.require_reason),maxlength:2000});reviewer=null;details.replaceChildren(reason.node);
   if(action.required_fields?.length)details.append(h('p',{class:'muted small'},'حقول يجب اكتمالها: '+action.required_fields.map(key=>text(data.schema.fields.find(field=>field.key===key)?.label,'حقل مطلوب')).join('، ')));
   send.disabled=false;send.textContent=action.requires_approval?'إرسال الانتقال لمراجع مستقل':'تنفيذ الانتقال';
   if(action.requires_approval){const choices=action.reviewers||[];reviewer=selectField('المراجع المستقل',[['','اختر مراجعًا مؤهلًا'],...choices.map(item=>[item.id,text(item.label,item.id)])]);reviewer.input.required=true;details.append(reviewer.node,h('p',{class:'notice'},'يرتبط الطلب بهذا الإصدار والقيم الحالية. لا يطبق الانتقال حتى موافقة المراجع المستقل ضمن المهلة.'));if(!choices.length){send.disabled=true;details.append(h('p',{role:'alert'},'لا يوجد مراجع مستقل مؤهل الآن. راجع مالك التعريف لإتاحة دور مراجع مستقل أو أكمل العضوية والصلاحيات؛ لم يُرسل طلب ولم يكتمل الانتقال.'));}}
  }
  selected.input.addEventListener('change',()=>{keys.reset();draw();});draw();form.append(notice,send);form.addEventListener('submit',async event=>{event.preventDefault();if(busy||send.disabled||!form.reportValidity())return;busy=true;try{await mutate('/actions',{transition:selected.input.value,...(reason.input.value.trim()?{reason:reason.input.value.trim()}:{}),...(reviewer?{reviewer_id:reviewer.input.value}:{})},form,notice,keys);}finally{busy=false;}});return form;
 }
 function pendingPanel(data){
  const pending=data.pending;if(!pending)return null;const panel=h('section',{class:'metadata-card'},h('h3',{},'طلب انتقال محفوظ'),h('p',{},text(pending.label,pending.transition)),h('p',{},'الحالة: '+({open:'بانتظار القرار',pending:'بانتظار القرار',approved:'معتمد',rejected:'مرفوض',cancelled:'ملغى',expired:'منتهي',invalidated:'تغيّر التفويض؛ ألغ الطلب ثم أعد تقديمه'}[pending.status]||pending.status)),h('p',{},'ينتهي: '+when(pending.expires_at)),h('p',{class:'muted small'},'الاعتماد مرتبط بالسجل وإصداره وشروطه وقت الطلب، ولا يمنح المراجع قراءة حقول محجوبة.'));
  if(pending.can_decide){const decision=selectField('قرار المراجع',[['','اختر القرار'],...(pending.can_approve===false?[]:[['approve','اعتماد الانتقال']]),...(pending.can_reject===false?[]:[['reject','رفض الانتقال']])]),reason=field('سبب قرار المراجعة','textarea','',{required:true,maxlength:2000}),form=h('form',{},decision.node,reason.node),notice=statusNode(),keys=requestKeyFor(form);decision.input.required=true;if(pending.can_approve===false)form.append(h('p',{class:'notice'},'الاعتماد متوقف حاليًا: '+errorText({message:pending.approve_blocked_code||'SUBSCRIPTION_INACTIVE'})+' يمكنك تسجيل الرفض إذا كان متاحًا لدورك.'));form.append(notice,h('button',{type:'submit',class:'btn'},'تسجيل قرار المراجعة'));let busy=false;form.addEventListener('submit',async event=>{event.preventDefault();if(busy||!form.reportValidity())return;busy=true;try{await mutate('/decision',{pending_id:pending.id,decision:decision.input.value,reason:reason.input.value.trim()},form,notice,keys);}finally{busy=false;}});panel.append(form);}
  if(pending.can_cancel){const reason=field('سبب إلغاء طلب الانتقال','textarea','',{required:true,maxlength:2000}),form=h('form',{},reason.node),notice=statusNode(),keys=requestKeyFor(form);form.append(notice,h('button',{type:'submit',class:'btn secondary'},'إلغاء طلب الانتقال'));let busy=false;form.addEventListener('submit',async event=>{event.preventDefault();if(busy||!form.reportValidity())return;busy=true;try{await mutate('/cancel',{pending_id:pending.id,reason:reason.input.value.trim()},form,notice,keys);}finally{busy=false;}});panel.append(form);}
  if(pending.can_expire){const form=h('form',{},h('p',{class:'notice'},'انتهت المهلة. تثبيت الانتهاء يحفظ الطلب وإيصاله ولا ينفذ الانتقال.')),notice=statusNode(),keys=requestKeyFor(form);form.append(notice,h('button',{type:'submit',class:'btn secondary'},'تثبيت انتهاء طلب الانتقال'));let busy=false;form.addEventListener('submit',async event=>{event.preventDefault();if(busy)return;busy=true;try{await mutate('/expire',{pending_id:pending.id},form,notice,keys);}finally{busy=false;}});panel.append(form);}
  if(!pending.can_decide&&!pending.can_cancel&&!pending.can_expire)panel.append(h('p',{class:'muted'},'لا يتاح لك قرار على هذا الطلب الآن. حدّث السجل لمتابعة حالته أو راجع المراجع المحدد.'));return panel;
 }
 function archiveForm(){const reason=field('سبب أرشفة السجل','textarea','',{required:true,maxlength:2000}),form=h('form',{class:'metadata-card'},h('h3',{},'أرشفة السجل'),h('p',{class:'notice'},'الأرشفة تحفظ الرقم والتاريخ. لا يوجد حذف نهائي أو تعديل تلقائي لسجل آخر.'),reason.node),notice=statusNode(),keys=requestKeyFor(form);form.append(notice,h('button',{type:'submit',class:'btn secondary'},'أرشفة السجل مع حفظ تاريخه'));let busy=false;form.addEventListener('submit',async event=>{event.preventDefault();if(busy||!form.reportValidity()||!window.confirm('تأكيد أرشفة هذا السجل مع إبقاء قيمه وتاريخه؟'))return;busy=true;try{await mutate('/archive',{reason:reason.input.value.trim()},form,notice,keys);}finally{busy=false;}});return form;}
 function historyPanel(data){
  const list=h('ol',{class:'metadata-history'}),notice=statusNode();let before=data.history_next_before;
  function append(rows){for(const item of rows){const label=HISTORY[item.kind]||'إجراء محفوظ',states=data.schema.states||[];list.append(h('li',{},h('strong',{},label),h('time',{datetime:item.at},when(item.at)),item.actor_id&&h('p',{class:'muted small'},'الفاعل: '+item.actor_id),item.text&&h('p',{class:'metadata-value-text'},item.text),item.from_state&&h('p',{},'من '+text(states.find(state=>state.key===item.from_state)?.label,item.from_state)+' إلى '+text(states.find(state=>state.key===item.to_state)?.label,item.to_state))));}}
  append(data.history||[]);
  const more=localButton('المزيد من أحداث السجل',async()=>{const token=sequence;try{const page=await api(base+'/records/'+encodeURIComponent(data.record.id)+'/history?'+queryString({before,limit:50}));if(!active()||token!==sequence)return;append(page.history||[]);before=page.next_before;more.hidden=!before;feedback(notice,'حُمّلت صفحة أخرى من التاريخ المتاح.');}catch(error){if(active()&&token===sequence&&authorized(error))feedback(notice,errorText(error),true);}});more.hidden=!before;
  return h('section',{class:'metadata-card'},h('h3',{},'التاريخ والتعليقات'),list.childElementCount?list:empty('لا توجد وقائع متاحة في هذه الصفحة من السجل.'),notice,more,h('p',{class:'muted small'},'التاريخ يعرض وقائع آمنة بصفحات؛ لا يعرض نسخًا قديمة لقيم محجوبة.'));
 }
 function drawRecord(){
  const data=recordData,record=data.record,permissions=data.permissions||{},state=(data.schema.states||[]).find(item=>item.key===record.state);
  navigation.replaceChildren(backButton(),h('h2',{},(record.display_number||record.number)+' · '+(record.title||'عنوان غير متاح')),h('p',{class:'muted'},'إصدار التعريف '+record.definition_version+' · مراجعة السجل '+record.revision+' · '+(record.archived?'مؤرشف':text(state?.label,record.state))),localButton('تحديث السجل والصلاحيات',async()=>{if(leave())await loadRecord(record.id);}));
  const parts=[
   recordValues(data),
   renderRecordComputedCard({base,recordId:record.id,isActive:active}),
   renderRecordAttachmentsPanel({base,recordId:record.id,isActive:active}),
   renderRecordWorkflowsPanel({base,recordId:record.id,isActive:active,onTransitionApplied:()=>{if(active())void loadRecord(record.id);}}),
   pendingPanel(data)
  ];
  if(permissions.update)parts.push(updateForm(data));if(permissions.assign)parts.push(assignmentForm(data));if(!record.archived)parts.push(transitionForm(data));if(permissions.comment)parts.push(commentForm());if(permissions.archive&&!record.archived)parts.push(archiveForm());parts.push(historyPanel(data));
  content.replaceChildren(...parts.filter(Boolean));feedback(status,'');
 }
 void loadList();
 return{get dirty(){return recordDirty;},dispose(){disposed=true;sequence++;recordData=null;listData=null;page.remove();},refresh:()=>loadList(offset)};
}
