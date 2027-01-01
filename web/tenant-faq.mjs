import {api,button,field,h,msg,newRequestKey,selectField,root,brand} from './ui.mjs';
function cards(items){return items.map(item=>h('details',{class:'card'},h('summary',{},item.question),item.category?h('small',{},item.category):null,h('p',{style:'white-space:pre-wrap;overflow-wrap:anywhere'},item.answer)));}
async function reader(host,endpoint){
  const query=field('البحث في الأسئلة','search','',{maxlength:120,placeholder:'اكتب سؤالك أو كلمة مفتاحية…'});
  const status=h('p',{role:'status'}),list=h('section',{'aria-label':'الأسئلة المنشورة'});
  const reset=button('مسح البحث',()=>{query.input.value='';query.input.focus();return load();},'text-btn');
  let revision=0;
  async function load(){
    const request=++revision,value=query.input.value.trim();
    reset.hidden=!value;
    list.replaceChildren();
    status.textContent='جارٍ تحميل الأسئلة…';
    try{
      const data=await api(endpoint+(endpoint.includes('?')?'&':'?')+'q='+encodeURIComponent(value));
      if(request!==revision)return;
      list.replaceChildren(...cards(data.items));
      status.textContent=data.items.length?'عدد النتائج: '+data.items.length:
        value?'لا توجد أسئلة منشورة مطابقة.':'لا توجد أسئلة منشورة حاليًا.';
    }catch(e){if(request===revision)status.textContent=msg(e);}
  }
  const form=h('form',{class:'access-form faq-search',role:'search'},query.node,h('button',{type:'submit',class:'btn'},'بحث'),reset,status);
  form.addEventListener('submit',e=>{e.preventDefault();load();});
  host.append(form,list);await load();return load;
}
async function editor(host,base,platform,refresh){
  let data=await api(base+(platform?'':'/manage')),items=structuredClone(data.draft),revision=data.revision,key=newRequestKey(),publishKey=newRequestKey(),dirty=false,busy=false;
  const status=h('p',{role:'status'}),rows=h('section'),form=h('form',{class:'access-form'},h('h2',{},'إدارة المسودة'),h('p',{},'لا تتغير الإجابات المنشورة حتى تنشر المسودة المحفوظة. الإجابات العامة متاحة دون تسجيل دخول؛ إجابات الأعضاء تبقى داخل المساحة.'),status,rows);
  let fields=[];
  const pull=()=>{items=fields.map(f=>({id:f.id,question:f.q.input.value,answer:f.a.input.value,category:f.c.input.value,audience:f.v.input.value}));};
  const touch=()=>{dirty=true;key=newRequestKey();publishKey=newRequestKey();publish.disabled=true;};
  function draw(){fields=[];rows.replaceChildren();items.forEach((item,index)=>{
    const q=field('السؤال '+(index+1),'text',item.question,{required:true,maxlength:300}),a=field('الإجابة '+(index+1),'textarea',item.answer,{required:true,maxlength:5000}),c=field('التصنيف '+(index+1),'text',item.category,{maxlength:80}),v=selectField('جمهور السؤال '+(index+1),platform?[['public','عام للجميع']]:[['members','أعضاء المساحة فقط'],['public','عام للجميع']],item.audience);
    fields.push({id:item.id,q,a,c,v});const node=h('fieldset',{},h('legend',{},'السؤال '+(index+1)),q.node,a.node,c.node,v.node);
    node.addEventListener('input',touch);node.addEventListener('change',touch);
    node.append(button('حذف من المسودة',()=>{if(busy)return;pull();items.splice(index,1);touch();draw();},'text-btn'));
    if(index)node.append(button('نقل لأعلى',()=>{if(busy)return;pull();[items[index-1],items[index]]=[items[index],items[index-1]];touch();draw();},'text-btn'));
    rows.append(node);
  });}
  const save=h('button',{type:'submit',class:'btn'},'حفظ مسودة الأسئلة');
  const publish=button('نشر الأسئلة المحفوظة',async()=>{
    if(busy||dirty||!confirm('هل تريد نشر النسخة المحفوظة؟ الأسئلة ذات الجمهور العام ستظهر دون تسجيل دخول.'))return;
    await commit('publish',{revision,request_key:publishKey});
  });
  async function commit(operation,body){
    if(busy)return;busy=true;for(const el of form.querySelectorAll('input,textarea,select,button'))el.disabled=true;
    try{
      const result=await api(base+'/'+(operation==='save'?'draft':'publish'),body,operation==='save'?'PUT':'POST');
      data=result;revision=result.revision;items=structuredClone(result.draft);dirty=false;key=newRequestKey();publishKey=newRequestKey();draw();
      status.textContent=result.replayed&&result.applied_revision!==result.revision?'عُرضت النسخة الحالية بعد إعادة محاولة طلب سابق. راجعها قبل التعديل.':operation==='save'?'حُفظت المسودة؛ لم تُنشر بعد.':'نُشرت الأسئلة المحفوظة.';
      await refresh();
    }catch(e){status.textContent=msg(e);}finally{busy=false;for(const el of form.querySelectorAll('input,textarea,select,button'))el.disabled=false;publish.disabled=dirty;}
  }
  form.addEventListener('submit',async e=>{e.preventDefault();if(!form.reportValidity()||busy)return;pull();await commit('save',{revision,request_key:key,items});});
  form.append(button('إضافة سؤال',()=>{if(busy||items.length>=100)return;pull();items.push({id:'faq-'+newRequestKey().replace(/[^a-z0-9]/g,'').slice(0,40),question:'',answer:'',category:'',audience:platform?'public':'members'});touch();draw();}),save,publish,button('إعادة تحميل المسودة',async()=>{if(busy||dirty&&!confirm('إهمال التعديلات غير المحفوظة وإعادة التحميل؟'))return;const fresh=await api(base+(platform?'':'/manage'));data=fresh;revision=fresh.revision;items=structuredClone(fresh.draft);dirty=false;key=newRequestKey();publishKey=newRequestKey();publish.disabled=false;draw();status.textContent='حُمّلت المسودة الحالية.';},'btn secondary'));
  host.append(form);draw();
}
export async function tenantFaqPage(main,id){
  const base='/api/account/tenants/'+encodeURIComponent(id),data=await api(base);
  main.replaceChildren(h('a',{href:'/account/tenants/'+encodeURIComponent(id)},'العودة إلى المساحة'),h('h1',{},'الأسئلة الشائعة للمساحة'));
  const reload=await reader(main,base+'/faqs');
  if(data.tenant.role==='owner'){
    main.append(h('a',{href:'/help?tenant_id='+encodeURIComponent(id),target:'_blank',rel:'noopener'},'معاينة الأسئلة العامة فقط'));
    await editor(main,base+'/faqs',false,reload);
  }
}
export async function platformFaqPage(main){
  main.replaceChildren(h('div',{class:'admin-heading'},h('h1',{},'الأسئلة الشائعة')));
  const reload=await reader(main,'/api/public/faqs');await editor(main,'/api/admin/faqs',true,reload);
}
export async function publicFaqPage(){
  const id=new URLSearchParams(location.search).get('tenant_id');
  document.title='الأسئلة الشائعة | إيفنتنا';
  const main=h('main',{class:'public-main faq-main',id:'main-content'},h('h1',{},'الأسئلة الشائعة'));
  root.replaceChildren(h('header',{class:'access-header'},brand(),h('a',{href:'/'},'الرئيسية'),h('a',{'data-session-link':'account',href:'/account/login'},'تسجيل الدخول'),h('a',{href:'/account/tenants'},'مساحات العمل')),main);
  await reader(main,'/api/public/faqs'+(id?'?tenant_id='+encodeURIComponent(id):''));
}
