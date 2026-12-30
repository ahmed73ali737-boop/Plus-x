import {api,field,h,modal,selectField} from './ui.mjs';
import {DEFINITION_STATES,FAMILIES,copy,downloadResponse,empty,errorText,feedback,localButton,lockForm,refPath,requestKeyFor,statusNode,text,when,apiBase} from './metadata-common.mjs';
import {blankDefinition,renderDefinitionEditor} from './metadata-editor.mjs';
import {renderMetadataRecords} from './metadata-records.mjs';
import {metadataDefinitionDiff} from './metadata-diff.mjs';
import {renderComputedAggregatesTab,renderParallelWorkflowsTab,renderSchemaMigrationsTab} from './metadata-extensions.mjs';
import {renderDepartmentsRolesPanel} from './tenant-departments-roles.mjs';

function ensureStyles(){if(document.getElementById('metadata-workbench-style'))return;document.head.append(h('link',{id:'metadata-workbench-style',rel:'stylesheet',href:'/assets/metadata-workbench.css'}));}
const has=(definition,operation)=>Boolean(definition?.operations?.includes(operation));

export async function renderMetadataWorkbench(root,tenantId){
 ensureStyles();
 const base=apiBase(tenantId),panel=h('section',{class:'metadata-workbench',dir:'rtl'}),status=statusNode(),roleBanner=h('div',{class:'metadata-chip-row',hidden:true,'aria-label':'أدوارك وأقسامك داخل المساحة'}),tabs=h('nav',{class:'metadata-tabs',role:'tablist','aria-label':'أقسام مساحة التعريفات'}),content=h('div',{id:'metadata-workbench-panel',class:'metadata-workbench-content',role:'tabpanel'});
 let disposed=false,generation=0,tab='definitions',catalog=null,templates=[],child=null,currentDefinition=null;
 const overlays=new Set();
 const active=()=>!disposed&&panel.isConnected;
 const confirmLeave=()=>!child?.dirty||window.confirm('لديك تعديلات غير محفوظة. هل تريد الانتقال دون حفظها؟');
 const disposeChild=()=>{for(const close of [...overlays])close();child?.dispose?.();child=null;};
 function trackOverlay(dialog,editor){let closed=false;const close=()=>{if(closed)return;closed=true;overlays.delete(close);editor.dispose();if(dialog.open)dialog.close();dialog.remove();};overlays.add(close);dialog.addEventListener('close',close,{once:true});}
 panel.append(h('a',{href:'/account/tenants/'+encodeURIComponent(tenantId)},'العودة إلى المساحة'),h('h1',{},'التعريفات والسجلات والإجراءات'),h('p',{class:'notice'},'صمّم نماذج أعمال محلية وسير مراجعتها داخل المساحة. هذه السجلات لا تنشئ حسابات دخول أو أدوار منصة أو فواتير أو تحصيلًا أو تفعيل أجهزة، ولا ترسل إلى أنظمة أخرى.'),roleBanner,tabs,status,content);root.replaceChildren(panel);
 async function loadMyBusinessRoles(){
  try{
   const mine=await api('/api/account/tenants/'+encodeURIComponent(tenantId)+'/business-roles/me');
   if(!active())return;
   const roles=mine.roles||[];
   const chips=[];
   if(mine.owner)chips.push(h('span',{class:'pill'},'مالك المساحة'));
   for(const r of roles)chips.push(h('span',{class:'pill'},r.name_ar+(r.department_name_ar?' · '+r.department_name_ar:'')));
   if(!chips.length)chips.push(h('span',{class:'muted small'},'عضو مساحة عمل (دون دور مخصص مسند حاليًا)'));
   roleBanner.replaceChildren(h('span',{class:'muted small'},'سياقك التنظيمي: '),...chips);
   roleBanner.hidden=false;
  }catch{roleBanner.hidden=true;}
 }
 void loadMyBusinessRoles();
 const WORKBENCH_TABS=[['definitions','التعريفات والمراجعات'],['records','السجلات والإجراءات'],['computed','الحقول المحسوبة والتجميعات'],['workflows','الموافقات المتوازية والتصعيد'],['migrations','ترحيل الإصدارات'],['departments','الأقسام والأدوار المخصصة']];
 function drawTabs(){tabs.replaceChildren(...WORKBENCH_TABS.map(([key,label])=>{const control=localButton(label,async()=>{if(key===tab||!confirmLeave())return;disposeChild();currentDefinition=null;tab=key;generation++;drawTabs();tabs.querySelector('[aria-selected=true]').focus();await loadCatalog();},'metadata-tab');control.id='metadata-tab-'+key;control.setAttribute('role','tab');control.setAttribute('aria-controls',content.id);control.setAttribute('aria-selected',String(tab===key));control.tabIndex=tab===key?0:-1;control.classList.toggle('is-active',tab===key);control.addEventListener('keydown',event=>{const choices=[...tabs.querySelectorAll('[role="tab"]')],index=choices.indexOf(control),target=event.key==='ArrowLeft'?(index+1)%choices.length:event.key==='ArrowRight'?(index+choices.length-1)%choices.length:event.key==='Home'?0:event.key==='End'?choices.length-1:null;if(target!==null){event.preventDefault();choices[target].focus();}});return control;}));content.setAttribute('aria-labelledby','metadata-tab-'+tab);}
 function denial(error){if(error.status===401||error.status===403){generation++;disposeChild();catalog=null;templates=[];currentDefinition=null;content.replaceChildren(empty('توقف عرض بيانات مساحة العمل بسبب تغير الحساب أو الصلاحية.'),localButton('تحميل الصلاحيات الحالية',()=>loadCatalog()));feedback(status,errorText(error),true);return true;}return false;}
 function governanceFailure(error,notice){if(denial(error))return;if(error.status===404){generation++;disposeChild();catalog=null;templates=[];currentDefinition=null;content.replaceChildren(empty('لم يعد أرشيف هذا التعريف متاحًا ضمن صلاحيتك الحالية. أُغلق عرض النسخ المحملة.'),localButton('العودة إلى التعريفات الحالية',()=>loadCatalog()));feedback(status,errorText(error),true);return;}feedback(notice,errorText(error),true);}
 async function loadCatalog({redraw=true}={}){
  const token=++generation;feedback(status,'جارٍ تحميل التعريفات والصلاحيات…');
  try{const data=await api(base+'/definitions');if(!active()||token!==generation)return false;catalog=data;templates=[];
   if(data.can_manage){try{const result=await api(base+'/templates');if(!active()||token!==generation)return false;templates=result.templates||[];}catch(error){if(!active()||token!==generation)return false;if(denial(error))return false;feedback(status,'التعريفات متاحة، لكن تعذر تحميل القوالب: '+errorText(error),true);}}
   if(!active()||token!==generation)return false;
   if(redraw){disposeChild();currentDefinition=null;if(tab==='records')showRecords();else if(tab==='migrations')showMigrations();else if(tab==='computed')showComputed();else if(tab==='workflows')showWorkflows();else if(tab==='departments')await showDepartments();else showDefinitions();}feedback(status,'');return true;
  }catch(error){if(active()&&token===generation&&!denial(error)){content.replaceChildren(empty(errorText(error)),localButton('إعادة تحميل مساحة العمل',()=>loadCatalog()));feedback(status,'تعذر تحميل التعريفات.',true);}return false;}
 }
 function showRecords(){if(!catalog)return;disposeChild();currentDefinition=null;child=renderMetadataRecords({host:content,base,definitions:catalog.definitions,isActive:active});}
 function showMigrations(){if(!catalog)return;disposeChild();currentDefinition=null;child=renderSchemaMigrationsTab({host:content,base,definitions:catalog.definitions,canManage:Boolean(catalog.can_manage),isActive:active});}
 function showComputed(){if(!catalog)return;disposeChild();currentDefinition=null;child=renderComputedAggregatesTab({host:content,base,definitions:catalog.definitions,isActive:active});}
 function showWorkflows(){if(!catalog)return;disposeChild();currentDefinition=null;child=renderParallelWorkflowsTab({host:content,base,definitions:catalog.definitions,canManage:Boolean(catalog.can_manage),isActive:active});}
 async function showDepartments(){if(!catalog)return;disposeChild();currentDefinition=null;child=await renderDepartmentsRolesPanel(content,tenantId,{embedded:true});}
 function templatePreview(template){
  const body=h('div',{class:'metadata-workbench',dir:'rtl'},h('p',{class:'notice'},'قالب بداية قابل للتعديل؛ اختياره لا ينشر تعريفًا ولا ينشئ سجلات.')),preview=h('div');
  const dialog=modal('معاينة القالب · '+text(template.label,template.key),body,true);
  body.append(localButton('استخدام القالب كمسودة جديدة',()=>{dialog.close();newDefinition(template.schema);},'btn'),preview);
  const editor=renderDefinitionEditor({host:preview,schema:template.schema,base,definitions:catalog.definitions,readonly:true});trackOverlay(dialog,editor);
 }
 function showDefinitions(){
  disposeChild();currentDefinition=null;content.replaceChildren();
  const actions=h('div',{class:'actions'},localButton('تحديث التعريفات',async()=>{if(confirmLeave())await loadCatalog();}));
  if(catalog.can_manage)actions.prepend(localButton('تعريف جديد من البداية',()=>newDefinition(blankDefinition()),'btn'));
  content.append(h('h2',{},'التعريفات المتاحة'),h('p',{class:'muted'},catalog.can_manage?'المالك يعدّ المسودة ويرسلها لعضو مستقل. الاعتماد ينشر إصدارًا ثابتًا؛ لا تعدّل الإصدارات السابقة.':'تعرض هنا التعريفات المنشورة المتاحة أو مراجعة تعريف عُيّنت لها. مراجعة التعريف لا تمنح حق قراءة سجلاته.'),actions);
  if(catalog.can_manage&&templates.length){
    const section=h('section',{class:'metadata-card template-catalog'},h('h3',{},'قوالب بداية غير منشورة'));
    const cards=h('div',{class:'metadata-template-grid'}),count=h('p',{class:'muted',role:'status'});
    const search=field('البحث في القوالب','search','',{placeholder:'اسم القالب أو وصفه',maxlength:120});
    const clear=localButton('مسح بحث القوالب',()=>{search.input.value='';draw();search.input.focus();});
    function draw(){
      const query=search.input.value.trim().toLocaleLowerCase();
      const matches=templates.filter(t=>[text(t.label,t.key),text(t.description)].join(' ').toLocaleLowerCase().includes(query));
      clear.hidden=!query;
      count.textContent=matches.length?'القوالب المعروضة '+matches.length+' من '+templates.length:'لا توجد قوالب مطابقة. جرّب كلمة أخرى.';
      cards.replaceChildren(...matches.map(t=>h('article',{class:'metadata-template'},
        h('h4',{},text(t.label,t.key)),h('p',{},text(t.description)),
        localButton('معاينة قالب '+text(t.label,t.key),()=>templatePreview(t)))));
    }
    search.input.addEventListener('input',draw);draw();
    section.append(h('div',{class:'template-tools'},search.node,clear),count,cards);content.append(section);
  }
  if(!catalog.definitions.length){content.append(empty(catalog.can_manage?'لا توجد تعريفات بعد. ابدأ بقالب أو أنشئ تعريفًا خاصًا ثم أرسله للمراجعة.':'لا توجد تعريفات أو مراجعات متاحة لك حاليًا. راجع مالك المساحة.'));return;}
  const query=field('البحث في أسماء التعريفات','search','',{maxlength:120}),list=h('div',{class:'metadata-definition-grid'});
  function rows(){const search=query.input.value.trim().toLocaleLowerCase();list.replaceChildren();for(const definition of catalog.definitions){if(search&&![definition.code,text(definition.label),text(definition.description)].join(' ').toLocaleLowerCase().includes(search))continue;const review=definition.review_assigned||has(definition,'review')||has(definition,'approve')||has(definition,'reject');list.append(h('article',{class:'metadata-card'},h('h3',{},text(definition.label,definition.code)),h('p',{},text(definition.description)),h('p',{class:'muted small'},definition.code+' · '+(FAMILIES[definition.family]||definition.family)),h('p',{},(DEFINITION_STATES[definition.status]||definition.status)+(definition.published_version?' · الإصدار المنشور '+definition.published_version:' · لم يُنشر')),review&&h('p',{class:'notice'},'مراجعة مستقلة متاحة لك'),localButton('فتح التعريف',()=>openDefinition(definition.id))));}if(!list.childElementCount)list.append(empty('لا توجد أسماء تعريفات تطابق البحث.'));}
  query.input.addEventListener('input',rows);content.append(query.node,list);rows();
 }
 function newDefinition(schema){
  if(!catalog.can_manage||!confirmLeave())return;disposeChild();currentDefinition=null;const draft=copy(schema);draft.code='';
  const body=h('div');content.replaceChildren(localButton('العودة إلى التعريفات',()=>{if(confirmLeave())showDefinitions();}),h('h2',{},'إعداد تعريف جديد'),body);
  child=renderDefinitionEditor({host:body,schema:draft,base,definitions:catalog.definitions,onCancel:()=>{if(confirmLeave())showDefinitions();},onSave:async(value,request_key)=>{const result=await api(base+'/definitions',{schema:value,request_key});if(!active())return;if(await loadCatalog({redraw:false}))await openDefinition(result.definition.id,{force:true});}});
 }
 async function openDefinition(id,{force=false}={}){
  if(!force&&!confirmLeave())return;disposeChild();currentDefinition=null;const token=++generation;content.replaceChildren(empty('جارٍ تحميل التعريف وإصداراته…'));feedback(status,'');
  try{const data=await api(base+'/definitions/'+encodeURIComponent(id));if(!active()||token!==generation)return;currentDefinition=data;drawDefinition(data);}catch(error){if(active()&&token===generation&&!denial(error))content.replaceChildren(empty(errorText(error)),localButton('العودة إلى التعريفات',showDefinitions),localButton('إعادة فتح التعريف',()=>openDefinition(id,{force:true})));}
 }
 async function decision(path,body,form,notice,keys){
  const definition=currentDefinition?.definition;if(!definition||!active())return;if(child?.dirty){feedback(notice,'احفظ تعديلات المحرر أو أعد فتح النسخة الحالية قبل إرسال قرار على المسودة المحفوظة.',true);return;}const token=generation,unlock=lockForm(form);feedback(notice,'جارٍ تسجيل القرار…');
  try{const result=await api(base+'/definitions/'+encodeURIComponent(definition.id)+path,{...body,revision:definition.revision,request_key:keys.value});if(!active()||token!==generation)return;keys.reset();if(result.visibility==='review_receipt_only'){
    disposeChild();currentDefinition=null;content.replaceChildren(h('section',{class:'metadata-card'},h('h2',{},'سُجل قرار المراجعة'),h('p',{class:'notice'},'انتهى وصولك المخصص لمراجعة التعريف. يبقى هذا إقرارًا بالقرار؛ لا يمنح قراءة سجلات التعريف.'),h('p',{},'التعريف: '+(result.definition.code||result.definition.id)),h('p',{},'الحالة: '+(DEFINITION_STATES[result.definition.status]||result.definition.status)),result.definition.published_version&&h('p',{},'الإصدار المنشور: '+result.definition.published_version),result.review?.reason&&h('p',{class:'metadata-value-text'},result.review.reason),localButton('العودة إلى القائمة الحالية',()=>loadCatalog())));feedback(status,result.replayed?'عُرض إيصال القرار المحفوظ دون تكراره.':'اكتمل تسجيل القرار.');
   }else if(await loadCatalog({redraw:false}))await openDefinition(result.definition.id,{force:true});}catch(error){if(active()&&token===generation&&!denial(error))feedback(notice,errorText(error)+(error.status===409?' افتح النسخة الحالية ولا تعتمد محتوى تغير منذ عرضه.':''),true);}finally{unlock();}
 }
 function governance(data){
  const definition=data.definition,box=h('section',{class:'metadata-card'},h('h3',{},'الحفظ والمراجعة والنشر'));
  if(data.review){const reviewer=(catalog.members||[]).find(member=>member.id===data.review.reviewer_id);box.append(h('p',{},'المراجع المحدد: '+(reviewer?.name||data.review.reviewer_id||'غير متاح')),h('p',{},'وقت الإرسال: '+when(data.review.submitted_at)),data.review.reason&&h('p',{class:'metadata-value-text'},'سبب القرار: '+data.review.reason),data.review.blocked_reason&&h('p',{class:'notice'},'توقفت أهلية المراجعة. يلزم سحب النسخة وإعادة إرسالها بعد مراجعة الصلاحيات. رمز المتابعة: '+data.review.blocked_reason));}
  if(has(definition,'submit')){
   const excluded=new Set(definition.review_excluded_ids||[]),members=(catalog.members||[]).filter(member=>!excluded.has(member.id)),reviewer=selectField('عضو مستقل لمراجعة التعريف',[['','اختر المراجع'],...members.map(member=>[member.id,member.name])]),form=h('form',{},h('p',{class:'notice'},'أرسل النسخة المحفوظة فقط. المراجع لا يجوز أن يكون مؤلفًا أو مساهمًا أو مرسلًا لهذه النسخة، ولا يحصل على صلاحية السجلات بمجرد المراجعة.'),reviewer.node),notice=statusNode(),keys=requestKeyFor(form),send=h('button',{type:'submit',class:'btn'},'إرسال المسودة للمراجعة');reviewer.input.required=true;send.disabled=!members.length;
   if(!members.length)form.append(h('p',{role:'alert'},'لا يوجد عضو مستقل مؤهل في القائمة. أضف عضوًا نشطًا مناسبًا أو راجع مساهمي النسخة، ثم حدّث التعريف؛ لم تُرسل المراجعة ولم يُنشر الإصدار.'));
   const query=field('البحث عن عضو مستقل لمراجعة التعريف','search','',{maxlength:120}),searchStatus=statusNode();
   form.append(h('div',{class:'metadata-reference-search'},query.node,localButton('بحث أعضاء المساحة للمراجعة',async()=>{const token=generation;try{const result=await api(refPath(base,'member',definition.id,query.input.value.trim()));if(!active()||token!==generation||!form.isConnected)return;const choices=(result.items||[]).filter(member=>!excluded.has(member.id));reviewer.input.replaceChildren(h('option',{value:''},'اختر المراجع'),...choices.map(member=>h('option',{value:member.id},text(member.label,member.id))));send.disabled=!choices.length;keys.reset();feedback(searchStatus,choices.length?'اختر عضوًا مستقلًا من النتائج الحالية.'+(result.truncated?' النتائج محدودة؛ ضيّق البحث لعضو آخر.':''):'لا توجد خيارات مستقلة في هذه النتائج. راجع العضوية والمساهمين ثم عدّل البحث.');}catch(error){if(active()&&token===generation)feedback(searchStatus,errorText(error),true);}})),searchStatus);
   if(catalog.members_omitted)form.append(h('p',{class:'notice'},'القائمة الأولية محدودة بأول 200 عضو. استخدم البحث لاختيار عضو آخر؛ العضوية النشطة والاستقلال يعاد التحقق منهما عند الإرسال.'));
   form.append(notice,send);let busy=false;form.addEventListener('submit',async event=>{event.preventDefault();if(busy||send.disabled||!form.reportValidity())return;busy=true;try{await decision('/submit',{reviewer_id:reviewer.input.value},form,notice,keys);}finally{busy=false;}});box.append(form);
  }
  if(data.review?.can_decide&&(has(definition,'approve')||has(definition,'reject'))){
   const choice=selectField('قرار مراجعة التعريف',[['','اختر القرار'],...(has(definition,'approve')?[['approve','اعتماد ونشر هذا الإصدار']]:[]),...(has(definition,'reject')?[['reject','إعادة المسودة مع سبب']]:[])]),reason=field('سبب قرار التعريف','textarea','',{required:true,maxlength:1000}),form=h('form',{},h('p',{class:'notice'},'اعتماد التعريف ينشر الإصدار المعروض ويجعل سياسته الحالية نافذة على الوصول. راجع الحقول والانتقالات والصلاحيات قبل القرار.'),choice.node,reason.node),notice=statusNode(),keys=requestKeyFor(form);choice.input.required=true;form.append(notice,h('button',{type:'submit',class:'btn'},'تسجيل القرار المستقل'));let busy=false;form.addEventListener('submit',async event=>{event.preventDefault();if(busy||!form.reportValidity())return;if(choice.input.value==='approve'&&!window.confirm('اعتماد ونشر نسخة التعريف المعروضة بصلاحياتها وانتقالاتها؟'))return;busy=true;try{await decision('/decision',{decision:choice.input.value,reason:reason.input.value.trim()},form,notice,keys);}finally{busy=false;}});box.append(form);
  }
  for(const [operation,title,explanation]of [['withdraw','سحب المسودة من المراجعة','السحب يحفظ الوقائع ويتيح مراجعة نسخة جديدة.'],['archive','أرشفة التعريف','الأرشفة تمنع إنشاء سجلات جديدة وتحفظ الإصدارات والسجلات. ليست حذفًا.']])if(has(definition,operation)){
   const reason=field('سبب '+title,'textarea','',{required:true,maxlength:1000}),form=h('form',{class:'metadata-governance-action'},h('p',{class:'muted'},explanation),reason.node),notice=statusNode(),keys=requestKeyFor(form);form.append(notice,h('button',{type:'submit',class:'btn secondary'},title));let busy=false;form.addEventListener('submit',async event=>{event.preventDefault();if(busy||!form.reportValidity()||operation==='archive'&&!window.confirm('تأكيد أرشفة التعريف مع إبقاء سجلاته وإصداراته؟'))return;busy=true;try{await decision('/'+operation,{reason:reason.input.value.trim()},form,notice,keys);}finally{busy=false;}});box.append(form);
  }
  if(box.children.length===1)box.append(h('p',{class:'muted'},'لا توجد قرارات حوكمة متاحة لك على هذه الحالة. تظل القراءة ضمن الصلاحيات الممنوحة.'));
  return box;
 }
 function historicalDraft(data,version,{confirmed=false}={}){
  if(data.can_read_governance!==true||!data.can_manage||!has(data.definition,'edit')||!version.schema||!confirmed&&!confirmLeave())return;
  disposeChild();const definition=data.definition,draft=copy(version.schema),editorHost=h('div');draft.code=definition.code;draft.family=definition.family;
  content.replaceChildren(localButton('العودة إلى تفاصيل التعريف',()=>openDefinition(definition.id)),h('h2',{},'مسودة جديدة من الإصدار '+version.version),h('p',{class:'notice'},'لم يتغير التعريف المنشور. هذه نسخة عمل من تاريخ سابق تُحفظ على مراجعة التعريف الحالية، ثم تحتاج اعتمادًا مستقلًا جديدًا. لا يرجع عداد الإصدارات ولا يعاد تفسير السجلات المثبتة.'),...(definition.published_schema?[metadataDefinitionDiff(definition.published_schema,draft)]:[]),editorHost);
  child=renderDefinitionEditor({host:editorHost,schema:draft,base,definitions:catalog.definitions,definitionId:definition.id,immutable:true,onCancel:()=>openDefinition(definition.id),onSave:async(schema,request_key)=>{const result=await api(base+'/definitions/'+encodeURIComponent(definition.id),{schema,revision:definition.revision,request_key},'PUT');if(active()&&await loadCatalog({redraw:false}))await openDefinition(result.definition.id,{force:true});}});
 }
 function governanceHistory(data){
  const definition=data.definition,id=definition.id,token=generation,endpoint=base+'/definitions/'+encodeURIComponent(id),root=h('div',{class:'metadata-governance-history'});
  const versions=h('section',{class:'metadata-card'},h('h3',{},'الإصدارات المنشورة المحفوظة')),versionCount=h('p',{class:'muted small'}),versionRows=h('div'),versionStatus=statusNode(),versionEmpty=empty('لا توجد نسخة منشورة بعد. حفظ المسودة أو إرسالها لا يعد نشرًا.');
  const reviews=h('section',{class:'metadata-card'},h('h3',{},'سجل إرسال التعريف ومراجعته')),reviewCount=h('p',{class:'muted small'}),reviewRows=h('div'),reviewStatus=statusNode(),reviewEmpty=empty('لا توجد طلبات مراجعة محفوظة لهذا التعريف.');
  const versionSeen=new Set(),reviewSeen=new Set();let versionsBefore=data.versions_next_before,reviewsBefore=data.review_history_next_before,versionsTotal=data.versions_total??data.versions?.length??0,reviewsTotal=data.review_history_total??data.review_history?.length??0;
  const current=()=>active()&&generation===token&&root.isConnected&&currentDefinition?.definition.id===id&&currentDefinition.can_read_governance===true;
  const hasCursor=cursor=>cursor!==null&&cursor!==undefined;
  function counts(){versionCount.textContent='تم تحميل '+versionSeen.size+' من '+versionsTotal+' إصدار محفوظ. الأقدم يحمّل على صفحات؛ مخطط كل إصدار يحمّل عند طلبه.';reviewCount.textContent='تم تحميل '+reviewSeen.size+' من '+reviewsTotal+' طلب مراجعة محفوظ.';versionEmpty.hidden=versionSeen.size>0;reviewEmpty.hidden=reviewSeen.size>0;moreVersions.hidden=!hasCursor(versionsBefore);moreReviews.hidden=!hasCursor(reviewsBefore);}
  async function versionAction(number,restore,notice){
   if(!current()||restore&&(!data.can_manage||!has(definition,'edit')||!confirmLeave()))return;
   feedback(notice,restore?'جارٍ تحميل الإصدار والتحقق من صلاحية فتح مسودة…':'جارٍ تحميل مخطط الإصدار…');
   try{
    const response=await api(endpoint+'/versions/'+encodeURIComponent(number));if(!current())return;const version=response.version;
    if(!version?.schema||version.definition_id!==id||version.tenant_id!==tenantId||version.version!==number){const error=new Error('METADATA_VERSION_UNAVAILABLE');error.status=404;throw error;}
    if(restore){
     const latest=await api(endpoint);if(!current())return;
     if(latest.can_read_governance!==true){const error=new Error('METADATA_GOVERNANCE_UNAVAILABLE');error.status=403;throw error;}
     generation++;disposeChild();currentDefinition=latest;
     if(!latest.can_manage||!has(latest.definition,'edit')){drawDefinition(latest);feedback(status,'أرشيف التعريف متاح للقراءة، لكن فتح نسخة كمسودة غير متاح في الحالة الحالية. راجع حالة المساحة أو اسحب النسخة المرسلة للمراجعة إن كان ذلك متاحًا.',true);return;}
     historicalDraft(latest,version,{confirmed:true});return;
    }
    const view=h('div',{class:'metadata-workbench',dir:'rtl'}),editorHost=h('div');
    view.append(h('p',{class:'notice'},'إصدار محفوظ للقراءة فقط. لا يتغير المخطط المنشور أو إصدار أي سجل بفتحه.'),h('p',{},'أعدّه '+(version.created_by||'غير مسجل')+' · اعتمده '+(version.approved_by||'غير مسجل')),h('p',{},'نُشر في '+when(version.created_at)),...(version.author_receipt?.submitted_revision?[h('p',{},'مراجعة المسودة عند الإرسال: '+version.author_receipt.submitted_revision)]:[]),...(version.approver_receipt?.reason?[h('p',{class:'metadata-value-text'},'سبب الاعتماد: '+version.approver_receipt.reason)]:[]),editorHost);
    const dialog=modal('إصدار محفوظ '+number,view,true),editor=renderDefinitionEditor({host:editorHost,schema:version.schema,base,definitions:catalog?.definitions||[],definitionId:id,readonly:true,immutable:true});trackOverlay(dialog,editor);feedback(notice,'حُمّل الإصدار المطلوب للعرض فقط.');
   }catch(error){if(current())governanceFailure(error,notice);}
  }
  function appendVersions(rows){for(const row of rows){const number=row.version;if(versionSeen.has(number))continue;versionSeen.add(number);const notice=statusNode(),card=h('article',{class:'metadata-version'},h('h4',{},'الإصدار '+number),h('p',{},when(row.created_at)),h('p',{class:'muted small'},'أعدّه: '+(row.created_by||'غير متاح')+' · اعتمده: '+(row.approved_by||'غير متاح')));
   if(row.hash)card.append(h('p',{class:'metadata-hash',dir:'ltr'},row.hash));
   card.append(localButton('عرض الإصدار '+number,()=>versionAction(number,false,notice)));
   if(data.can_manage&&has(definition,'edit'))card.append(localButton('فتح إصدار سابق كمسودة جديدة',()=>versionAction(number,true,notice)));
   card.append(notice);versionRows.append(card);
  }}
  function appendReviews(rows){for(const row of rows){const key=row.id||String(row.submitted_revision);if(reviewSeen.has(key))continue;reviewSeen.add(key);reviewRows.append(h('article',{class:'metadata-version'},h('h4',{},'مراجعة المسودة '+row.submitted_revision),h('p',{},'الحالة: '+({submitted:'بانتظار القرار',pending:'بانتظار القرار',approved:'معتمدة',rejected:'مرفوضة',withdrawn:'مسحوبة',invalidated:'تغيرت الأهلية'}[row.status]||row.status)),h('p',{class:'muted small'},'أرسلها '+row.submitted_by+' إلى '+row.reviewer_id+' · '+when(row.created_at)),row.decided_at&&h('p',{},'القرار: '+when(row.decided_at)+' · '+(row.decided_by||'غير مسجل')),row.published_version&&h('p',{},'الإصدار الناتج: '+row.published_version),row.reason&&h('p',{class:'metadata-value-text'},row.reason)));}}
  const moreVersions=localButton('تحميل إصدارات أقدم',async()=>{
   if(!current()||!hasCursor(versionsBefore))return;feedback(versionStatus,'جارٍ تحميل صفحة الإصدارات الأقدم…');
   try{const result=await api(endpoint+'/versions?'+new URLSearchParams({before:versionsBefore,limit:20}));if(!current())return;appendVersions(result.versions||[]);versionsBefore=result.next_before;versionsTotal=result.total;counts();feedback(versionStatus,'حُمّلت صفحة الإصدارات الأقدم. لتحديث أحدث الإصدارات أعد فتح التعريف.');}catch(error){if(current())governanceFailure(error,versionStatus);}
  });
  const moreReviews=localButton('تحميل مراجعات أقدم',async()=>{
   if(!current()||!hasCursor(reviewsBefore))return;feedback(reviewStatus,'جارٍ تحميل صفحة المراجعات الأقدم…');
   try{const result=await api(endpoint+'/reviews?'+new URLSearchParams({before:reviewsBefore,limit:50}));if(!current())return;appendReviews(result.reviews||[]);reviewsBefore=result.next_before;reviewsTotal=result.total;counts();feedback(reviewStatus,'حُمّلت صفحة المراجعات الأقدم.');}catch(error){if(current())governanceFailure(error,reviewStatus);}
  });
  appendVersions(data.versions||[]);appendReviews(data.review_history||[]);versions.append(versionCount,versionEmpty,versionRows,versionStatus,moreVersions);reviews.append(reviewCount,reviewEmpty,reviewRows,reviewStatus,moreReviews);
  if(!data.can_manage||!has(definition,'edit'))root.append(h('p',{class:'notice'},'أرشيف الحوكمة متاح للمالك للقراءة، حتى عندما تكون المساحة غير قابلة للكتابة. إنشاء مسودة من إصدار سابق يحتاج صلاحية تحرير حالية؛ لا يُغيّر فتح الإصدار حالة المساحة.'));
  root.append(versions,reviews);counts();return root;
 }
 function drawDefinition(data){
  const definition=data.definition,source=definition.draft_schema||definition.published_schema,body=h('div'),preview=h('div');
  content.replaceChildren(localButton('العودة إلى التعريفات',()=>{if(confirmLeave())showDefinitions();}),h('h2',{},text(definition.label,definition.code)),h('p',{class:'muted'},definition.code+' · '+(DEFINITION_STATES[definition.status]||definition.status)+' · مراجعة '+definition.revision),h('div',{class:'actions'},localButton('تحديث التعريف',()=>openDefinition(definition.id)),localButton('تنزيل وصف المخطط',async()=>{const token=generation;try{await downloadResponse(base+'/definitions/'+encodeURIComponent(definition.id)+'/schema',definition.code+'-schema.json','application/json',()=>active()&&generation===token);}catch(error){if(active()&&generation===token)governanceFailure(error,status);}})),h('p',{class:'muted small'},'ملف المخطط وصف قابل للنقل، وقد يحجب الحقول وفق صلاحيتك. ليس ملفًا ينشئ تعريفًا أو سجلات بمجرد تنزيله.'),body);
  if(definition.draft_schema&&definition.published_schema)body.append(metadataDefinitionDiff(definition.published_schema,definition.draft_schema));
  if(source){body.append(preview);child=renderDefinitionEditor({host:preview,schema:source,base,definitions:catalog.definitions,definitionId:definition.id,readonly:!has(definition,'edit'),immutable:true,onCancel:()=>{if(confirmLeave())showDefinitions();},onSave:async(schema,request_key)=>{const result=await api(base+'/definitions/'+encodeURIComponent(definition.id),{schema,revision:definition.revision,request_key},'PUT');if(!active())return;if(await loadCatalog({redraw:false}))await openDefinition(result.definition.id,{force:true});}});}else body.append(empty('محتوى التعريف غير متاح ضمن صلاحيتك الحالية.'));
  body.append(governance(data));
  if(data.can_read_governance===true)body.append(governanceHistory(data));
  feedback(status,'');
 }
 const onPageHide=event=>{if(event.persisted)window.addEventListener('pageshow',()=>{if(root.isConnected)void renderMetadataWorkbench(root,tenantId);},{once:true});dispose();};
 window.addEventListener('pagehide',onPageHide,{once:true});
 drawTabs();await loadCatalog();
 if(!active()){dispose();return{dispose,get dirty(){return false;}};}
 function dispose(){if(disposed)return;disposed=true;generation++;disposeChild();catalog=null;templates=[];currentDefinition=null;window.removeEventListener('pagehide',onPageHide);panel.remove();}
 return{dispose,get dirty(){return Boolean(child?.dirty);},refresh:()=>loadCatalog()};
}
