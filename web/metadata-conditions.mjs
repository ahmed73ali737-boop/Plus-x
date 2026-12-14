import {h,selectField} from './ui.mjs';
import {copy,feedback,localButton,present,statusNode,text,typedControl} from './metadata-common.mjs';

const OPERATORS={eq:'يساوي',ne:'لا يساوي',in:'ضمن القيم',not_in:'خارج القيم',present:'له قيمة',absent:'بلا قيمة',gt:'أكبر من',gte:'أكبر من أو يساوي',lt:'أقل من',lte:'أقل من أو يساوي',contains:'يحتوي على'};
const modeOf=value=>!value?'none':value.all?'all':value.any?'any':value.not?'not':'test';
const count=value=>!value?0:1+(value.all||value.any||[]).reduce((sum,item)=>sum+count(item),0)+(value.not?count(value.not):0);

/** Visual bounded, non-executable condition tree. The server remains authoritative. */
export function conditionEditor({label,value=null,fields=[],base='',sourceDefinitionId='',readonly=false,onChange=()=>{}}){
 let tree=copy(value),controls=[];
 const body=h('div'),status=statusNode(),node=h('fieldset',{class:'metadata-condition'},h('legend',{},label),h('p',{class:'muted small'},'اختر قواعد على قيم الحقول فقط. حتى ٤ مستويات و٣٢ عقدة؛ الشرط لا يمنح صلاحية قراءة أو كتابة.'),body,status);
 const first=()=>({field:fields[0]?.key||'',op:'present'});
 const controlFor=(spec,value,options)=>typedControl(spec,value,{sourceDefinitionId,disabled:readonly,...options});
 const changed=()=>{feedback(status,'');onChange(copy(tree));};
 function render(){controls=[];body.replaceChildren(draw(tree,next=>{tree=next;changed();},1,true));}
 function draw(value,set,depth,root=false){
  const box=h('div',{class:'metadata-condition-node'}),mode=modeOf(value);
  const choices=[...(root?[['none','دون شرط']]:[]),['test','مقارنة حقل'],...(depth<4?[['all','جميع الشروط'],['any','أي شرط'],['not','عكس الشرط']]:[])];
  const kind=selectField('طريقة الشرط — مستوى '+depth,choices,mode);box.append(kind.node);
  kind.input.addEventListener('change',()=>{
   const next=kind.input.value==='none'?null:kind.input.value==='test'?first():kind.input.value==='not'?{not:first()}:{[kind.input.value]:[first()]};
   if(count(tree)-count(value)+count(next)>32){feedback(status,'بلغت الحد ٣٢ عقدة. احذف شرطًا قبل إضافة مجموعة.',true);kind.input.value=mode;return;}
   set(next);render();
  });
  if(mode==='none')return box;
  if(mode==='all'||mode==='any'){
   const children=value[mode];children.forEach((child,index)=>{
    const row=h('div',{class:'metadata-condition-child'},draw(child,next=>{children[index]=next;changed();},depth+1));
    const remove=localButton('إزالة الشرط '+(index+1),()=>{children.splice(index,1);changed();render();},'text-btn');remove.disabled=children.length===1;row.append(remove);box.append(row);
   });
   const add=localButton('إضافة شرط إلى المجموعة',()=>{if(count(tree)>=32)return;children.push(first());changed();render();},'btn secondary small');add.disabled=count(tree)>=32||depth>=4;box.append(add);return box;
  }
  if(mode==='not'){box.append(draw(value.not,next=>{value.not=next;changed();},depth+1));return box;}
  const selected=fields.find(field=>field.key===value.field),fieldChoice=selectField('الحقل في الشرط',[['','اختر حقلًا'],...fields.map(field=>[field.key,text(field.label,field.key)+' · '+field.key])],value.field),operator=selectField('مقارنة قيمة الحقل',Object.entries(OPERATORS),value.op||'present');
  fieldChoice.input.required=true;fieldChoice.input.addEventListener('change',()=>{set({field:fieldChoice.input.value,op:'present'});render();});
  operator.input.addEventListener('change',()=>{set({field:value.field,op:operator.input.value,...(!['present','absent'].includes(operator.input.value)?{value:['in','not_in'].includes(operator.input.value)?[]:null}:{})});render();});
  box.append(h('div',{class:'metadata-grid'},fieldChoice.node,operator.node));
  if(!selected){box.append(h('p',{class:'notice'},'اختر حقلًا موجودًا أو أزل هذا الشرط قبل حفظ التعريف.'));return box;}
  if(['present','absent'].includes(value.op))return box;
  if(['in','not_in'].includes(value.op)){
   if(!Array.isArray(value.value))value.value=[];
   if(selected.type==='enum'){
    const control=controlFor({...selected,type:'multienum'},value.value,{base,required:true,label:'القيم المقبولة في الشرط',onChange:()=>{value.value=control.read();changed();}});controls.push(control);box.append(control.node);
   }else{
    const rows=h('div');value.value.forEach((item,index)=>{
     const control=controlFor(selected,item,{base,required:true,label:'قيمة الشرط '+(index+1),onChange:()=>{try{value.value[index]=control.read();changed();}catch(error){feedback(status,error.message,true);}}});controls.push(control);
     rows.append(h('div',{class:'metadata-inline-row'},control.node,localButton('حذف القيمة '+(index+1),()=>{value.value.splice(index,1);changed();render();},'text-btn')));
    });
    const add=localButton('إضافة قيمة للمقارنة',()=>{if(value.value.length>=64)return;value.value.push(null);changed();render();},'btn secondary small');add.disabled=value.value.length>=64;box.append(rows,add);
   }
  }else{
   const scalar=value.op==='contains'&&selected.type==='multienum'?{...selected,type:'enum'}:selected;
   const control=controlFor(scalar,value.value,{base,required:true,label:'القيمة في الشرط',onChange:()=>{try{value.value=control.read();changed();}catch(error){feedback(status,error.message,true);}}});controls.push(control);box.append(control.node);
  }
  return box;
 }
 render();
 return{node,get value(){return copy(tree);},validate(){
  function complete(value){if(!value)return true;if(value.all||value.any)return(value.all||value.any).length>0&&(value.all||value.any).every(complete);if(value.not)return complete(value.not);return fields.some(field=>field.key===value.field)&&(['present','absent'].includes(value.op)||present(value.value));}
  const valid=complete(tree)&&controls.every(control=>{try{return control.valid();}catch{return false;}});if(!valid)feedback(status,'أكمل الحقول والقيم في الشرط قبل الحفظ.',true);return valid;
 }};
}
