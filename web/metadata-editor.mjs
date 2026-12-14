import {check,field,h,selectField} from './ui.mjs';
import {ACCESS_ACTIONS,FAMILIES,FIELD_TYPES,ROLES,bilingual,copy,errorText,feedback,localButton,lockForm,present,requestKeyFor,rolesEditor,statusNode,text,typedControl} from './metadata-common.mjs';
import {conditionEditor} from './metadata-conditions.mjs';

const label=(ar,en)=>({ar,en});
const identifierAttrs={required:true,maxlength:48,pattern:'[a-z][a-z0-9_]{0,47}',dir:'ltr'};
const optionalNumber=(control,target,key)=>{const raw=control.input.value;if(raw==='')delete target[key];else target[key]=Number(raw);};
const nextIndex=(items,prefix,property='key')=>{let number=items.length+1;while(items.some(item=>item[property]===prefix+number))number++;return number;};
export function blankDefinition(){return{
 schema_version:1,code:'',family:'custom',label:label('',''),description:label('',''),title_field:'title',
 fields:[{key:'title',label:label('العنوان','Title'),help:label('',''),type:'text',required:true,max_length:200,section:'main',read_roles:['owner'],write_roles:['owner'],visible_when:null,required_when:null}],
 sections:[{key:'main',label:label('البيانات الأساسية','General')}],list_columns:['title'],numbering:{prefix:'REC',pad:6},
 states:[{key:'draft',label:label('مسودة','Draft'),initial:true,terminal:false,editable:true}],transitions:[],
 access:Object.fromEntries(Object.keys(ACCESS_ACTIONS).map(action=>[action,['owner']]))
};}
function issues(schema){
 const errors=[],fields=schema.fields||[],keys=new Set(fields.map(field=>field.key)),states=new Set((schema.states||[]).map(state=>state.key));
 if(!/^[a-z][a-z0-9-]{0,63}$/.test(schema.code))errors.push('رمز التعريف يبدأ بحرف إنجليزي صغير ويستخدم حروفًا وأرقامًا وشرطات، حتى 64 حرفًا.');
 if(!schema.label?.ar?.trim()||!schema.label?.en?.trim())errors.push('أكمل اسم التعريف بالعربية والإنجليزية.');
 if(!fields.length||fields.length>64||keys.size!==fields.length)errors.push('يلزم من 1 إلى 64 حقلًا بمفاتيح غير مكررة.');
 const title=fields.find(field=>field.key===schema.title_field);if(!title||title.type!=='text'||!title.required||title.visible_when||title.required_when)errors.push('حقل العنوان يجب أن يكون نصًا قصيرًا مطلوبًا دون شرط ظهور أو إلزام.');
 if((schema.states||[]).filter(state=>state.initial).length!==1)errors.push('اختر حالة بداية واحدة فقط.');
 if(states.size!==(schema.states||[]).length)errors.push('مفاتيح الحالات يجب ألا تتكرر.');
 if(new Set((schema.sections||[]).map(section=>section.key)).size!==(schema.sections||[]).length)errors.push('مفاتيح الأقسام يجب ألا تتكرر.');
 for(const item of fields){if(!item.label?.ar?.trim()||!item.label?.en?.trim())errors.push('أكمل تسمية الحقل '+item.key+' باللغتين.');if(item.section&&!(schema.sections||[]).some(section=>section.key===item.section))errors.push('اختر قسمًا موجودًا للحقل '+item.key+'.');if(['enum','multienum'].includes(item.type)){const values=(item.options||[]).map(option=>option.value);if(!values.length||values.length>64||new Set(values).size!==values.length)errors.push('خيارات الحقل '+item.key+' تحتاج قيمًا فريدة من 1 إلى 64.');}if(item.type==='reference'&&item.reference?.kind==='record'&&!item.reference.definition_id)errors.push('اختر تعريف السجلات المرجعية للحقل '+item.key+'.');}
 for(const transition of schema.transitions||[]){if(!transition.from?.length||transition.from.some(state=>!states.has(state))||!states.has(transition.to))errors.push('راجع حالات البداية والنهاية للانتقال '+transition.key+'.');if((transition.required_fields||[]).some(key=>!keys.has(key)))errors.push('الانتقال '+transition.key+' يتطلب حقلًا غير موجود.');}
 return errors;
}

/** Visual schema editor. All schema changes remain a draft until independent approval. */
export function renderDefinitionEditor({host,schema,base,definitions=[],definitionId='',readonly=false,immutable=false,onSave,onDirty=()=>{},onCancel=()=>{}}){
 let draft=copy(schema||blankDefinition()),dirty=false,disposed=false,busy=false,validators=[];
 const form=h('form',{class:'metadata-definition-editor',dir:'rtl'}),status=statusNode(),body=h('div'),openKeys=new Set(['general','fields','field-0']);
 const key=requestKeyFor(form);const save=h('button',{type:'submit',class:'btn'},immutable?'حفظ مسودة التعريف':'إنشاء التعريف كمسودة');
 const controlFor=(spec,value,options)=>typedControl(spec,value,{sourceDefinitionId:definitionId,disabled:readonly,...options});
 const changed=()=>{dirty=true;key.reset();onDirty(copy(draft));};
 const refresh=()=>{for(const node of body.querySelectorAll('details[data-editor-key]'))node.open?openKeys.add(node.dataset.editorKey):openKeys.delete(node.dataset.editorKey);draw();};
 const section=(id,title,...children)=>h('details',{'data-editor-key':id,class:'metadata-editor-section',open:openKeys.has(id)},h('summary',{},title),h('div',{class:'metadata-section-body'},...children));
 const change=(control,apply,event='input')=>{control.input.addEventListener(event,()=>{apply(control.input);changed();});return control.node;};
 const move=(items,index,offset)=>{const target=index+offset;if(target<0||target>=items.length)return;[items[index],items[target]]=[items[target],items[index]];changed();refresh();};
 function controls(items,index,onRemove){const up=localButton('تقديم',()=>move(items,index,-1),'text-btn'),down=localButton('تأخير',()=>move(items,index,1),'text-btn');up.disabled=index===0;down.disabled=index===items.length-1;return h('div',{class:'metadata-row-actions'},up,down,localButton('إزالة',onRemove,'text-btn danger'));}
 function chooseFields(title,selected,apply,{max=64}={}){const group=h('fieldset',{class:'metadata-options'},h('legend',{},title)),values=new Set(selected||[]);for(const item of draft.fields){const control=check(text(item.label,item.key)+' · '+item.key,values.has(item.key));control.input.addEventListener('change',()=>{if(control.input.checked&&values.size>=max){control.input.checked=false;feedback(status,'الحد الأقصى لهذا الاختيار '+max+' حقول.',true);return;}control.input.checked?values.add(item.key):values.delete(item.key);apply([...values]);changed();});group.append(control.node);}return group;}
 function condition(title,value,apply,fields=draft.fields){const editor=conditionEditor({label:title,value,fields,base,sourceDefinitionId:definitionId,readonly,onChange:value=>{apply(value);changed();}});validators.push(()=>editor.validate());return editor.node;}
 function general(){
  const code=field('رمز التعريف الثابت','text',draft.code,{required:true,maxlength:64,pattern:'[a-z][a-z0-9\\-]{0,63}',dir:'ltr',disabled:immutable}),family=selectField('عائلة التعريف',Object.entries(FAMILIES),draft.family);family.input.disabled=immutable;
  const title=selectField('الحقل المستخدم عنوانًا للسجل',[['','اختر حقل العنوان'],...draft.fields.filter(item=>item.type==='text').map(item=>[item.key,text(item.label,item.key)])],draft.title_field);title.input.required=true;
  const prefix=field('بادئة رقم السجل','text',draft.numbering?.prefix||'',{maxlength:16,pattern:'[A-Za-z0-9_\\-]*',dir:'ltr'}),pad=field('عدد خانات رقم السجل','number',draft.numbering?.pad??6,{required:true,min:1,max:12,step:1});
  return section('general','هوية التعريف وترقيم السجلات',h('p',{class:'notice'},'هذا تعريف لسجلات أعمال محلية. لا ينشئ حساب دخول أو دور منصة أو فاتورة ضريبية أو حركة مالية أو تفعيل جهاز.'),
   h('div',{class:'metadata-grid'},change(code,input=>draft.code=input.value),change(family,input=>draft.family=input.value,'change')),
   bilingual('اسم التعريف',draft.label,value=>{draft.label=value;changed();},{required:true}),bilingual('وصف التعريف',draft.description,value=>{draft.description=value;changed();},{max:2000,multiline:true}),
   change(title,input=>draft.title_field=input.value,'change'),h('p',{class:'muted small'},'العنوان حقل نص قصير مطلوب دون شرط. إخفاؤه بالصلاحيات لا يجيز إظهاره في القائمة أو البحث.'),
   h('div',{class:'metadata-grid'},change(prefix,input=>draft.numbering={...draft.numbering,prefix:input.value}),change(pad,input=>draft.numbering={...draft.numbering,pad:Number(input.value)})),h('p',{class:'muted small'},'الترقيم متزايد ولا يعاد ضبطه. رمز التعريف وعائلته ثابتان بعد الإنشاء؛ استخدم تعريفًا جديدًا لتغييرهما.'));
 }
 function optionsEditor(item){
  item.options??=[];const rows=h('div');item.options.forEach((option,index)=>{
   const code=field('قيمة الخيار '+(index+1),'text',option.value,{required:true,maxlength:64,pattern:'[A-Za-z0-9][A-Za-z0-9_.\\-]{0,63}',dir:'ltr'});
   rows.append(h('div',{class:'metadata-option-editor'},change(code,input=>option.value=input.value),bilingual('تسمية الخيار '+(index+1),option.label,value=>{option.label=value;changed();},{required:true}),controls(item.options,index,()=>{item.options.splice(index,1);changed();refresh();})));
  });const add=localButton('إضافة خيار',()=>{const number=nextIndex(item.options,'option_','value');item.options.push({value:'option_'+number,label:label('خيار '+number,'Option '+number)});changed();refresh();},'btn secondary small');add.disabled=item.options.length>=64;return h('fieldset',{},h('legend',{},'الخيارات المتاحة'),rows,add);
 }
 function fieldCard(item,index){
  const ident=field('مفتاح الحقل','text',item.key,identifierAttrs),type=selectField('نوع الحقل',Object.entries(FIELD_TYPES),item.type),required=check('قيمة مطلوبة دائمًا',item.required),sectionChoice=selectField('قسم الحقل',[['','دون قسم'],...(draft.sections||[]).map(section=>[section.key,text(section.label,section.key)])],item.section||'');
  change(ident,input=>item.key=input.value);ident.input.addEventListener('change',refresh);
  type.input.addEventListener('change',()=>{item.type=type.input.value;for(const key of ['default','min','max','max_length','options','reference'])delete item[key];if(['enum','multienum'].includes(item.type))item.options=[];if(item.type==='reference')item.reference={kind:'member'};changed();refresh();});
  required.input.addEventListener('change',()=>{item.required=required.input.checked;changed();});
  const content=h('div',{},h('div',{class:'metadata-grid'},ident.node,type.node),bilingual('تسمية الحقل',item.label,value=>{item.label=value;changed();},{required:true}),bilingual('شرح الحقل',item.help,value=>{item.help=value;changed();},{max:1000,multiline:true}),required.node,change(sectionChoice,input=>{if(input.value)item.section=input.value;else delete item.section;},'change'));
  if(['text','long_text','email','phone','url'].includes(item.type)){const max=field('أقصى طول للنص','number',item.max_length??'',{min:1,max:({text:1000,long_text:16000,email:254,phone:32,url:2048})[item.type],step:1});content.append(change(max,()=>optionalNumber(max,item,'max_length')));}
  if(['integer','decimal'].includes(item.type))for(const [key,name]of [['min','أقل قيمة'],['max','أكبر قيمة']]){const control=controlFor({type:item.type,label:label(name,name)},item[key],{base,onChange:()=>{try{const value=control.read();if(value===null)delete item[key];else item[key]=value;changed();}catch(error){feedback(status,error.message,true);}}});content.append(control.node);validators.push(()=>control.valid());}
  if(['enum','multienum'].includes(item.type))content.append(optionsEditor(item));
  if(item.type==='reference'){
   const kind=selectField('نوع المرجع',[['member','عضو حالي'],['site','صفحة داخل المساحة'],['record','سجل من تعريف منشور']],item.reference?.kind||'member');kind.input.addEventListener('change',()=>{item.reference={kind:kind.input.value};changed();refresh();});content.append(kind.node);
   if(item.reference?.kind==='record'){const target=selectField('تعريف السجلات المرجعية',[['','اختر تعريفًا منشورًا'],...definitions.filter(row=>row.published_version&&row.status!=='archived').map(row=>[row.id,text(row.label||row.published_schema?.label,row.code)])],item.reference.definition_id||'');target.input.required=true;content.append(change(target,input=>item.reference.definition_id=input.value,'change'));}
   content.append(h('p',{class:'muted small'},'المرجع من المساحة نفسها وبحسب صلاحيات مستخدم السجل؛ وجود المعرّف لا يمنح حق قراءة المورد.'));
  }
  const hasDefault=check('استخدام قيمة افتراضية',Object.prototype.hasOwnProperty.call(item,'default'));
  hasDefault.input.addEventListener('change',()=>{if(hasDefault.input.checked)item.default=null;else delete item.default;changed();refresh();});content.append(hasDefault.node);
  if(Object.prototype.hasOwnProperty.call(item,'default')){const control=controlFor(item,item.default,{base,label:'القيمة الافتراضية',onChange:()=>{try{item.default=control.read();changed();}catch(error){feedback(status,error.message,true);}}});validators.push(()=>control.valid());content.append(control.node);}
  content.append(rolesEditor('أدوار قراءة هذا الحقل',item.read_roles||['owner'],value=>{item.read_roles=value;changed();}),rolesEditor('أدوار كتابة هذا الحقل',item.write_roles||['owner'],value=>{item.write_roles=value;changed();}),condition('شرط ظهور الحقل',item.visible_when,value=>item.visible_when=value,draft.fields.filter(field=>field!==item)),condition('شرط إلزام الحقل',item.required_when,value=>item.required_when=value,draft.fields.filter(field=>field!==item)));
  if(!readonly)content.append(controls(draft.fields,index,()=>{if(!window.confirm('إزالة الحقل من هذه المسودة؟ راجع العنوان والأعمدة والشروط والانتقالات التي تشير إليه. تبقى الإصدارات المنشورة كما هي.'))return;draft.fields.splice(index,1);changed();refresh();}));
  return section('field-'+index,(index+1)+'. '+text(item.label,item.key)+' · '+(FIELD_TYPES[item.type]||item.type),content);
 }
 function fields(){const add=localButton('إضافة حقل',()=>{const count=nextIndex(draft.fields,'field_');draft.fields.push({key:'field_'+count,label:label('حقل '+count,'Field '+count),help:label('',''),type:'text',required:false,read_roles:['owner'],write_roles:['owner'],visible_when:null,required_when:null});openKeys.add('field-'+(draft.fields.length-1));changed();refresh();});add.disabled=draft.fields.length>=64;return section('fields','الحقول · '+draft.fields.length+' / 64',h('p',{class:'muted small'},'صلاحيات الحقل تقيّد وصول السجل؛ شروط الظهور لا تتجاوزها. لا توجد حقول كلمات مرور أو ملفات أو شيفرة قابلة للتنفيذ.'),...draft.fields.map(fieldCard),!readonly&&add);}
 function sections(){
  const rows=h('div');(draft.sections||[]).forEach((item,index)=>{const key=field('مفتاح القسم','text',item.key,identifierAttrs);rows.append(h('div',{class:'metadata-card'},change(key,input=>item.key=input.value),bilingual('اسم القسم',item.label,value=>{item.label=value;changed();},{required:true}),!readonly&&controls(draft.sections,index,()=>{if(draft.fields.some(field=>field.section===item.key)){feedback(status,'انقل حقول هذا القسم إلى قسم آخر قبل إزالته.',true);return;}draft.sections.splice(index,1);changed();refresh();})));});
  const add=localButton('إضافة قسم',()=>{draft.sections??=[];const index=nextIndex(draft.sections,'section_');draft.sections.push({key:'section_'+index,label:label('قسم '+index,'Section '+index)});changed();refresh();});add.disabled=(draft.sections||[]).length>=16;
  const order=h('ol',{class:'metadata-column-order'});(draft.list_columns||[]).forEach((key,index)=>{const item=draft.fields.find(field=>field.key===key);order.append(h('li',{},text(item?.label,key),!readonly&&controls(draft.list_columns,index,()=>{draft.list_columns.splice(index,1);changed();refresh();})));});
  return section('sections','الأقسام وأعمدة القائمة',rows,!readonly&&add,chooseFields('الأعمدة الظاهرة في قائمة السجلات — حتى 12',draft.list_columns,value=>{draft.list_columns=value;refresh();},{max:12}),order,h('p',{class:'muted small'},'ظهور العمود يخضع لصلاحيات الحقل الحالية. لا يمنح اختيار العمود حق قراءة قيم محجوبة.'));
 }
 function states(){
  const rows=h('div');draft.states.forEach((item,index)=>{const key=field('مفتاح الحالة','text',item.key,identifierAttrs),initial=check('حالة البداية',item.initial),terminal=check('حالة نهائية',item.terminal),editable=check('تسمح بتعديل القيم',item.editable);
   initial.input.addEventListener('change',()=>{if(!initial.input.checked){initial.input.checked=true;return;}draft.states.forEach(state=>state.initial=state===item);changed();refresh();});
   terminal.input.addEventListener('change',()=>{item.terminal=terminal.input.checked;if(item.terminal)item.editable=false;changed();refresh();});editable.input.disabled=item.terminal;editable.input.addEventListener('change',()=>{item.editable=editable.input.checked;changed();});
   rows.append(h('div',{class:'metadata-card'},change(key,input=>item.key=input.value),bilingual('اسم الحالة',item.label,value=>{item.label=value;changed();},{required:true}),h('div',{class:'metadata-options'},initial.node,terminal.node,editable.node),!readonly&&controls(draft.states,index,()=>{if(draft.states.length===1){feedback(status,'يلزم الاحتفاظ بحالة واحدة على الأقل.',true);return;}if(draft.transitions.some(transition=>transition.to===item.key||transition.from.includes(item.key))){feedback(status,'عدل الانتقالات المرتبطة قبل إزالة الحالة.',true);return;}draft.states.splice(index,1);if(item.initial)draft.states[0].initial=true;changed();refresh();})));
  });const add=localButton('إضافة حالة',()=>{const count=nextIndex(draft.states,'state_');draft.states.push({key:'state_'+count,label:label('حالة '+count,'State '+count),initial:false,terminal:false,editable:true});changed();refresh();});add.disabled=draft.states.length>=16;return section('states','الحالات · '+draft.states.length+' / 16',h('p',{class:'muted small'},'حالة بداية واحدة. السجل النهائي لا يعدل إلا عبر انتقال صريح يتيحه التعريف والصلاحية.'),rows,!readonly&&add);
 }
 function setValuesEditor(transition){
  transition.set_values??={};const rows=h('div');for(const [key,value]of Object.entries(transition.set_values)){
   const spec=draft.fields.find(field=>field.key===key);if(!spec){rows.append(h('p',{class:'notice'},'حقل غير موجود في قيم الانتقال: '+key),!readonly&&localButton('إزالة القيمة غير المرتبطة',()=>{delete transition.set_values[key];changed();refresh();},'text-btn'));continue;}
   const control=controlFor(spec,value,{base,label:'القيمة التي يضعها الانتقال: '+text(spec.label,key),onChange:()=>{try{transition.set_values[key]=control.read();changed();}catch(error){feedback(status,error.message,true);}}});validators.push(()=>control.valid());rows.append(h('div',{class:'metadata-inline-row'},control.node,!readonly&&localButton('إزالة قيمة '+text(spec.label,key),()=>{delete transition.set_values[key];changed();refresh();},'text-btn')));
  }
  const choice=selectField('حقل لتعيين قيمة عند الانتقال',[['','اختر حقلًا'],...draft.fields.filter(field=>!Object.prototype.hasOwnProperty.call(transition.set_values,field.key)).map(field=>[field.key,text(field.label,field.key)])]);
  const add=localButton('إضافة قيمة انتقال',()=>{if(!choice.input.value)return;transition.set_values[choice.input.value]=null;changed();refresh();},'btn secondary small');
  return h('fieldset',{},h('legend',{},'قيم يضعها الانتقال'),h('p',{class:'muted small'},'القيم مكتوبة بالنوع الصحيح وتخضع للصلاحيات والشروط عند التنفيذ؛ لا توجد أوامر خارجية.'),rows,!readonly&&h('div',{class:'metadata-inline-row'},choice.node,add));
 }
 function transitions(){
  const cards=draft.transitions.map((item,index)=>{
   const key=field('مفتاح الانتقال','text',item.key,identifierAttrs),to=selectField('الحالة بعد الانتقال',draft.states.map(state=>[state.key,text(state.label,state.key)]),item.to),reason=check('سبب مطلوب لتنفيذ الانتقال',item.require_reason),approval=check('يتطلب اعتمادًا مستقلًا قبل التطبيق',item.requires_approval),from=h('fieldset',{class:'metadata-options'},h('legend',{},'الحالات التي يبدأ منها الانتقال'));
   for(const state of draft.states){const control=check(text(state.label,state.key),(item.from||[]).includes(state.key));control.input.addEventListener('change',()=>{const selected=new Set(item.from||[]);control.input.checked?selected.add(state.key):selected.delete(state.key);item.from=[...selected];changed();});from.append(control.node);}
   reason.input.addEventListener('change',()=>{item.require_reason=reason.input.checked;changed();});approval.input.addEventListener('change',()=>{item.requires_approval=approval.input.checked;if(item.requires_approval){item.approver_roles??=['owner'];item.approval_hours??=24;}changed();refresh();});
   const card=h('div',{},change(key,input=>item.key=input.value),bilingual('اسم الانتقال',item.label,value=>{item.label=value;changed();},{required:true}),from,change(to,input=>item.to=input.value,'change'),rolesEditor('أدوار طلب الانتقال',item.roles||['owner'],value=>{item.roles=value;changed();}),reason.node,chooseFields('حقول يجب اكتمالها عند الانتقال',item.required_fields||[],value=>item.required_fields=value),condition('شروط السماح بالانتقال',item.guards,value=>item.guards=value),approval.node);
   if(item.requires_approval){const hours=field('صلاحية طلب الاعتماد بالساعات','number',item.approval_hours??24,{required:true,min:1,max:168,step:1});card.append(rolesEditor('أدوار المراجع المستقل',item.approver_roles||['owner'],value=>{item.approver_roles=value;changed();}),change(hours,input=>item.approval_hours=Number(input.value)),h('p',{class:'notice'},'يختار طالب الانتقال مراجعًا نشطًا مؤهلًا. المنشئ والمساهمون والطالب لا يعتمدون انتقالهم؛ إذا لم يوجد مستقل تتوقف الرحلة بوضوح.'));}
   card.append(setValuesEditor(item),...(!readonly?[controls(draft.transitions,index,()=>{draft.transitions.splice(index,1);changed();refresh();})]:[]));return section('transition-'+index,text(item.label,item.key),card);
  });
  const add=localButton('إضافة انتقال',()=>{const count=nextIndex(draft.transitions,'transition_');draft.transitions.push({key:'transition_'+count,label:label('انتقال '+count,'Transition '+count),from:[draft.states[0]?.key||''],to:draft.states[0]?.key||'',roles:['owner'],require_reason:false,required_fields:[],guards:null,requires_approval:false,approver_roles:['owner'],approval_hours:24,set_values:{}});openKeys.add('transition-'+(draft.transitions.length-1));changed();refresh();});add.disabled=draft.transitions.length>=32;return section('transitions','الانتقالات والموافقات · '+draft.transitions.length+' / 32',...cards,!readonly&&add);
 }
 function access(){return section('access','صلاحيات التعريف',h('p',{class:'notice'},'السياسة المنشورة الحالية تضبط الوصول حتى للسجلات المثبتة على إصدار أقدم. الأدوار محلية للمساحة والسجل، ولا تمنح دور منصة أو وصولًا عامًا.'),...Object.entries(ACCESS_ACTIONS).map(([key,name])=>rolesEditor(name,draft.access?.[key]||[],value=>{draft.access[key]=value;changed();})),h('p',{class:'muted small'},'ابدأ بنطاق خاص. يمنح اختيار عضو المساحة وصولًا للأعضاء المؤهلين ضمن هذا الإجراء، وليس للأشخاص خارجها. يبقى المالك مسؤول الحوكمة المحلية.'));}
 function draw(){
  validators=[];body.replaceChildren(general(),fields(),sections(),states(),transitions(),access());
  if(readonly)for(const control of body.querySelectorAll('input,select,textarea,button'))control.disabled=true;
 }
 form.append(status,body,...(!readonly?[h('div',{class:'metadata-save-bar'},save,localButton('إغلاق المحرر',onCancel),h('p',{class:'muted small'},'الحفظ لا ينشر. يلزم إرسال النسخة المحفوظة إلى مراجع مستقل واعتمادها.'))]:[]));
 form.addEventListener('submit',async event=>{
  event.preventDefault();if(readonly||busy||disposed)return;
  const invalid=form.querySelector(':invalid');if(invalid){let ancestor=invalid.parentElement;while(ancestor&&ancestor!==form){if(ancestor.tagName==='DETAILS')ancestor.open=true;ancestor=ancestor.parentElement;}invalid.reportValidity();invalid.focus();return;}
  const errors=issues(draft);if(errors.length){feedback(status,errors.join(' '),true);status.focus();return;}
  if(!validators.every(validate=>validate())){feedback(status,'راجع القيم والشروط غير المكتملة في المحرر.',true);return;}
  busy=true;const unlock=lockForm(form);feedback(status,'جارٍ حفظ المسودة…');
  try{await onSave(copy(draft),key.value);if(disposed)return;dirty=false;key.reset();feedback(status,'حُفظت المسودة. النشر يحتاج اعتمادًا مستقلًا.');}
  catch(error){if(!disposed)feedback(status,errorText(error)+(error.status===409?' لم تُستبدل تعديلاتك المحلية؛ ارجع إلى التفاصيل وافتح النسخة الحالية للمقارنة.':''),true);}
  finally{busy=false;unlock();}
 });
 draw();host.replaceChildren(form);
 return{get dirty(){return dirty;},get schema(){return copy(draft);},dispose(){disposed=true;form.remove();}};
}
