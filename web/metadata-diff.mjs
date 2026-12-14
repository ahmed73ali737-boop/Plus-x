import {h} from './ui.mjs';

const roleNames={owner:'المالك',member:'العضو',creator:'منشئ السجل',assignee:'المسند إليه'};
const actionNames={read:'القراءة',create:'الإنشاء',update:'التعديل',transition:'تنفيذ الإجراء',archive:'الأرشفة',assign:'الإسناد',comment:'التعليق',export:'التصدير'};
const propertyNames={
 label:'التسمية',help:'الإرشاد',type:'نوع القيمة',required:'الإلزام',default:'القيمة الافتراضية',
 min:'الحد الأدنى',max:'الحد الأعلى',max_length:'طول النص',options:'الخيارات',reference:'نوع المرجع',
 section:'القسم',read_roles:'صلاحيات العرض',write_roles:'صلاحيات الإدخال',visible_when:'شرط الظهور',
 required_when:'شرط الإلزام',initial:'الحالة الابتدائية',terminal:'الحالة النهائية',editable:'قابلية التعديل',
 from:'الحالات السابقة',to:'الحالة التالية',roles:'منفذو الإجراء',require_reason:'إلزام السبب',
 required_fields:'الحقول المطلوبة للإجراء',guards:'ضوابط الإجراء',requires_approval:'الاعتماد المستقل',
 approver_roles:'المراجعون',approval_hours:'مهلة الاعتماد',set_values:'القيم التي يضبطها الإجراء'
};

function canonical(value){
 if(value===undefined)return '__absent__';
 if(value===null||typeof value!=='object')return JSON.stringify(value);
 if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';
 return '{'+Object.keys(value).sort().map(key=>JSON.stringify(key)+':'+canonical(value[key])).join(',')+'}';
}
const same=(a,b)=>canonical(a)===canonical(b);
const caption=item=>item?.label?.ar||item?.label?.en||item?.key||item?.code||'غير مسمى';
const roles=items=>(Array.isArray(items)?items:[]).map(value=>roleNames[value]||value).join('، ')||'لا أحد ضمن السياسة';

function keyedChanges(previous,next,category){
 const before=new Map((Array.isArray(previous)?previous:[]).map(item=>[item.key,item]));
 const after=new Map((Array.isArray(next)?next:[]).map(item=>[item.key,item]));
 const changes=[];
 for(const [key,item] of after){
  if(!before.has(key)){changes.push({category,name:caption(item),key,change:'إضافة',detail:'عنصر جديد في النسخة المقترحة.'});continue;}
  const old=before.get(key);
  const properties=[...new Set([...Object.keys(old),...Object.keys(item)])]
   .filter(property=>property!=='key'&&!same(old[property],item[property]));
  if(properties.length)changes.push({category,name:caption(item),key,change:'تعديل',
   detail:properties.map(property=>propertyNames[property]||property).join('، ')});
 }
 for(const [key,item] of before){
  if(!after.has(key))changes.push({category,name:caption(item),key,change:'إزالة من التعريف الجديد',
   detail:'السجلات السابقة تحتفظ بنسخة تعريفها؛ راجع أثر سياسة الوصول الحالية.'});
 }
 const beforeOrder=[...before.keys()].filter(key=>after.has(key));
 const afterOrder=[...after.keys()].filter(key=>before.has(key));
 if(!same(beforeOrder,afterOrder))changes.push({category,name:'ترتيب العناصر',key:'',change:'إعادة ترتيب',detail:'تغيّر ترتيب العناصر المشتركة بين النسختين.'});
 return changes;
}

/** Read-only presentation of already-authorized schemas; never an approval gate. */
export function metadataDefinitionDiff(publishedSchema,draftSchema){
 const previous=publishedSchema&&typeof publishedSchema==='object'?publishedSchema:{};
 const next=draftSchema&&typeof draftSchema==='object'?draftSchema:{};
 const first=!publishedSchema;
 const rows=[
  ...keyedChanges(previous.fields,next.fields,'الحقول'),
  ...keyedChanges(previous.sections,next.sections,'أقسام النموذج'),
  ...keyedChanges(previous.states,next.states,'الحالات'),
  ...keyedChanges(previous.transitions,next.transitions,'الإجراءات')
 ];
 for(const [key,name] of Object.entries({label:'اسم التعريف',description:'وصف التعريف',family:'عائلة التعريف',title_field:'حقل العنوان',numbering:'قواعد الترقيم',list_columns:'أعمدة القائمة'})){
  if(!same(previous[key],next[key]))rows.push({category:'إعدادات التعريف',name,key,change:first?'إعداد أولي':'تعديل',detail:name+' في النسخة المقترحة.'});
 }
 for(const key of new Set([...Object.keys(previous.access||{}),...Object.keys(next.access||{})])){
  if(!same(previous.access?.[key],next.access?.[key]))rows.push({category:'صلاحيات السجلات',name:actionNames[key]||key,key,
   change:first?'إعداد أولي':'تعديل',detail:(first?'':'السابق: '+roles(previous.access?.[key])+'؛ ')+'المقترح: '+roles(next.access?.[key])});
 }
 const section=h('section',{class:'metadata-diff card','aria-label':'الفروق عن الإصدار المنشور'},
  h('h3',{},first?'مراجعة أول إصدار':'الفروق عن الإصدار المنشور'),
  h('p',{},first?'هذا التعريف لم يُنشر بعد. راجع الحقول والحالات والصلاحيات قبل الاعتماد.':
   'السجلات السابقة تبقى على نسخة تعريفها. صلاحيات الوصول الحالية يمكن أن تؤثر على السجلات السابقة فور اعتمادها.'));
 if(!rows.length){section.append(h('p',{},'لا تظهر فروق في محتوى التعريف المقارن.'));return section;}
 section.append(h('p',{},'بنود المقارنة: '+rows.length.toLocaleString('ar-YE')),
  h('div',{class:'metadata-table-wrap'},h('table',{},
   h('thead',{},h('tr',{},...['الفئة','العنصر','التغيير','التفاصيل'].map(label=>h('th',{scope:'col'},label)))),
   h('tbody',{},...rows.map(row=>h('tr',{},h('td',{},row.category),h('td',{},row.name,row.key?h('small',{dir:'ltr'},' '+row.key):null),h('td',{},row.change),h('td',{},row.detail)))))),
  h('p',{class:'muted'},'لا تعرض المقارنة محتوى القيم الافتراضية أو قيم ضبط الإجراءات. راجعها في محرر التعريف ضمن صلاحيتك. الاعتماد يحفظ النسخة التي يراجعها الخادم.'));
 return section;
}
