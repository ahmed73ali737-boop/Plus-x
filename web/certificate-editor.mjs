import {h,api,field,selectField,button,modal,toast} from './ui.mjs';
async function readImage(file){if(!file||file.size>1000000)throw new Error('اختر صورة PNG أو JPEG أصغر من 1 ميجابايت.');return await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(file);});}
export function certificateEditor({base,templates,onSave}){
 let design=structuredClone(templates.default_design);
 const card=h('form',{class:'card certificate-designer',onsubmit:event=>event.preventDefault()}),name=field('اسم نسخة القالب','text','شهادة مشاركة',{maxlength:160,required:true});
 const source=selectField('ابدأ من قالب',[['','قالب جديد'],...templates.items.map(t=>[t.id,t.name])],'');
 const stage=h('div',{class:'certificate-stage','aria-label':'معاينة طبقات الشهادة'}),controls=h('div',{class:'certificate-layers'});
 const previewStatus=h('p',{class:'muted',role:'status'});
 const validate=()=>{
  for(const input of card.querySelectorAll('input')){
   if(input!==name.input&&!input.reportValidity())return false;
  }
  return true;
 };
 const bg=field('خلفية الشهادة PNG أو JPEG','file','',{accept:'image/png,image/jpeg'});
 const imageFile=field('إضافة توقيع أو ختم PNG شفاف','file','',{accept:'image/png,image/jpeg'});
 const color=field('لون الخلفية','color',design.background);
 const qrX=field('QR: الموضع الأفقي','number',design.qr.x,{min:0,required:true}),qrY=field('QR: الموضع الرأسي','number',design.qr.y,{min:0,required:true});
 const qrSize=field('حجم QR','number',design.qr.size,{min:100,max:396,required:true});
 let revision=0,documentVersion=0,backgroundRead=0,previewRequested=false;
 const undo=h('button',{type:'button',class:'btn secondary',onclick:()=>step(-1)},'تراجع عن تعديل');
 const redo=h('button',{type:'button',class:'btn secondary',onclick:()=>step(1)},'إعادة تعديل');
 // Images are immutable data URLs. Share their strings across snapshots.
 function copyDesign(value){
  return {...value,qr:{...value.qr},layers:value.layers.map(layer=>({...layer}))};
 }
 function snapshot(){return {name:name.input.value,design:copyDesign(design)};}
 let history=[snapshot()],position=0,editing=null;
 function updateButtons(){undo.disabled=position===0;redo.disabled=position===history.length-1;}
 function remember(group=null){
  revision++;
  previewStatus.textContent='تغيّر التصميم. حدّث المعاينة لمراجعة التعديلات.';
  if(group && editing===group)history[position]=snapshot();
  else {
   history.splice(position+1);
   history.push(snapshot());
   if(history.length>50)history.shift();
   position=history.length-1;
  }
  editing=group;
  updateButtons();
 }
 function bindInput(input,apply){
  input.addEventListener('input',()=>{if(apply())remember(input);});
  input.addEventListener('blur',()=>{if(editing===input)editing=null;});
 }
 function bindProperty(input,target,key,number=false){
  bindInput(input,()=>{
   const value=number?Number(input.value):input.value;
   if(value===target[key])return false;
   target[key]=value;
   return true;
  });
 }
 bindInput(name.input,()=>history[position].name!==name.input.value);
 for(const [input,key] of [[qrX.input,'x'],[qrY.input,'y'],[qrSize.input,'size']]){
  bindInput(input,()=>{const value=Number(input.value);if(value===design.qr[key])return false;design.qr[key]=value;return true;});
 }
 bindInput(color.input,()=>{if(color.input.value===design.background)return false;design.background=color.input.value;return true;});
 function syncForm(){
  color.input.value=design.background;
  qrX.input.value=design.qr.x;qrY.input.value=design.qr.y;qrSize.input.value=design.qr.size;
  bg.input.value='';imageFile.input.value='';
  drawControls();updateButtons();
 }
 function step(delta){
  const next=position+delta;
  if(next<0||next>=history.length)return;
  revision++;documentVersion++;editing=null;position=next;
  design=copyDesign(history[position].design);
  name.input.value=history[position].name;
  stage.replaceChildren();syncForm();
  if(previewRequested)preview().catch(e=>toast(e.message,true));
 }
 async function preview(){
  if(!validate())return false;
  previewRequested=true;
  const rev=++revision;
  previewStatus.textContent='جارٍ إعداد المعاينة…';
  let response;
  try{response=await api(base+'/certificates/preview',{design});}
  catch(error){
   if(rev!==revision)return false;
   previewStatus.textContent='تعذر عرض المعاينة. راجع الحقول ثم حاول مجددًا.';
   throw error;
  }
  if(rev!==revision)return false;
  const focused=stage.contains(document.activeElement)?document.activeElement.getAttribute('aria-label'):null;
  previewStatus.textContent='معاينة تجريبية قبل الإصدار';
  const url=URL.createObjectURL(new Blob([response.svg],{type:'image/svg+xml'}));const img=h('img',{src:url,alt:'معاينة القالب غير الصادر'});img.onload=()=>URL.revokeObjectURL(url);stage.replaceChildren(img);
  design.layers.forEach((layer,index)=>{const hit=h('button',{type:'button',class:'certificate-handle','aria-label':'تحريك الطبقة '+(index+1),style:`left:${100*layer.x/design.width}%;top:${100*layer.y/design.height}%;`},'↔');
   const move=(x,y)=>{const w=layer.kind==='image'?layer.width:0,h=layer.kind==='image'?layer.height:0;layer.x=Math.max(0,Math.min(design.width-w,x));layer.y=Math.max(0,Math.min(design.height-h,y));hit.style.left=100*layer.x/design.width+'%';hit.style.top=100*layer.y/design.height+'%';};
   let dragging=false,offsetX=0,offsetY=0,startX,startY;
   hit.addEventListener('pointerdown',e=>{const rect=stage.getBoundingClientRect();offsetX=(e.clientX-rect.left)*design.width/rect.width-layer.x;offsetY=(e.clientY-rect.top)*design.height/rect.height-layer.y;startX=layer.x;startY=layer.y;dragging=true;hit.setPointerCapture(e.pointerId);e.preventDefault();});
   hit.addEventListener('pointermove',e=>{if(!dragging)return;const r=stage.getBoundingClientRect();move((e.clientX-r.left)*design.width/r.width-offsetX,(e.clientY-r.top)*design.height/r.height-offsetY);});
   hit.addEventListener('pointercancel',()=>{if(dragging){move(startX,startY);dragging=false;}});
   hit.addEventListener('pointerup',async()=>{if(!dragging)return;dragging=false;if(layer.x!==startX||layer.y!==startY)remember();drawControls();try{await preview();}catch(e){toast(e.message,true);}});
   hit.addEventListener('keydown',async e=>{const delta={ArrowLeft:[-5,0],ArrowRight:[5,0],ArrowUp:[0,-5],ArrowDown:[0,5]}[e.key];if(!delta)return;e.preventDefault();const {x,y}=layer;move(x+delta[0],y+delta[1]);if(x===layer.x&&y===layer.y)return;remember();drawControls();try{await preview();}catch(error){toast(error.message,true);}});stage.append(hit);
  });
  if(focused)[...stage.querySelectorAll('button')].find(b=>b.getAttribute('aria-label')===focused)?.focus({preventScroll:true});
  return true;
 }
 function drawControls(){controls.replaceChildren();design.layers.forEach((layer,index)=>{const row=h('fieldset',{class:'card mini'},h('legend',{},layer.kind==='image'?'صورة / توقيع':'طبقة نص '+(index+1)));
  for(const [key,label,type]of (layer.kind==='image'?[['x','X','number'],['y','Y','number'],['width','العرض','number'],['height','الارتفاع','number']]:[['text','النص أو المتغير','text'],['x','X','number'],['y','Y','number'],['size','حجم الخط','number'],['color','لون النص','color']])){const f=field(label,type,layer[key]??(key==='color'?'#17313b':''),type==='number'?{required:true,min:0,step:'any'}:{});bindProperty(f.input,layer,key,type==='number');row.append(f.node);}
  if(layer.kind!=='image'){for(const [key,label,choices]of [['direction','اتجاه النص',[['rtl','عربي RTL'],['ltr','إنجليزي LTR']]],['align','محاذاة النص',[['middle','وسط'],['start','بداية'],['end','نهاية']]]]){const f=selectField(label,choices,layer[key]||(key==='align'?'middle':'rtl'));f.input.onchange=()=>{layer[key]=f.input.value;remember();};row.append(f.node);}}
  row.append(button('حذف الطبقة',()=>{if(design.layers.length===1)return;design.layers.splice(index,1);remember();stage.replaceChildren();drawControls();}));controls.append(row);
 });}
 source.input.onchange=()=>{
  design=structuredClone(templates.items.find(t=>t.id===source.input.value)?.design||templates.default_design);
  revision++;documentVersion++;previewRequested=false;editing=null;position=0;history=[snapshot()];
  stage.replaceChildren();syncForm();preview().catch(e=>toast(e.message,true));
 };
 bg.input.onchange=async()=>{
  const version=documentVersion,read=++backgroundRead,file=bg.input.files[0];bg.input.value='';
  if(!file)return;
  try{const data=await readImage(file);
   if(version!==documentVersion||read!==backgroundRead||data===design.background_image)return;
   design.background_image=data;remember();await preview();
  }catch(e){toast(e.message,true);}
 };
 imageFile.input.onchange=async()=>{
  const version=documentVersion,file=imageFile.input.files[0];imageFile.input.value='';
  if(!file)return;
  try{const data=await readImage(file);
   if(version!==documentVersion)return;
   if(design.layers.length>=40)throw new Error('الحد الأقصى 40 طبقة.');
   design.layers.push({kind:'image',image_data:data,x:780,y:580,width:180,height:90});
   remember();drawControls();await preview();
  }catch(e){toast(e.message,true);}
 };
 card.append(h('h3',{},'مصمم الشهادات'),h('div',{class:'certificate-grid'},source.node,name.node),h('p',{class:'muted'},'استخدم المتغيرات {{participant_name}} و{{course_title}} و{{issuer_name}} و{{issue_date}} و{{serial}}. حرّك الطبقات بالسحب أو الأسهم بعد المعاينة، أو أدخل المواضع رقميًا. الخط العربي المرفق ثابت في التصدير.'),h('div',{class:'actions'},undo,redo,button('تحديث المعاينة',preview,'btn secondary')),previewStatus,stage,h('div',{class:'certificate-grid'},bg.node,imageFile.node,color.node),button('إزالة الخلفية',()=>{backgroundRead++;if(!design.background_image)return;delete design.background_image;remember();stage.replaceChildren();},'btn secondary'),h('h4',{},'رمز التحقق'),h('div',{class:'certificate-grid'},qrX.node,qrY.node,qrSize.node),h('h4',{},'طبقات التصميم'),controls,h('div',{class:'actions'},
 button('إضافة نص',()=>{if(design.layers.length>=40)return;design.layers.push({text:'نص جديد',x:560,y:200,size:28});remember();stage.replaceChildren();drawControls();},'btn secondary'),button('حفظ نسخة القالب',async()=>{
  if(!name.input.reportValidity())return;
  const draft=snapshot();
  if(!await preview())return;
  await api(base+'/certificate-templates',draft);await onSave();
 })));
 drawControls();updateButtons();preview().catch(e=>toast(e.message,true));return card;
}
