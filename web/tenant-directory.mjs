import {api,button,field,h,msg,selectField} from './ui.mjs';
const states={active:'نشطة',suspended:'معلقة',closed:'مغلقة'};
export function tenantDirectoryPanel(selectTenant){
 const query=field('بحث المساحات','text','',{maxlength:160}),state=selectField('حالة المساحات',[['','كل الحالات'],...Object.entries(states)],'');
 const status=h('p',{role:'status'}),rows=h('div',{}),panel=h('section',{class:'card form'},h('h2',{},'دليل المستأجرين'),query.node,state.node);
 let busy=false,filter={q:'',state:''};
 async function load(after=null,reset=false){
  if(busy)return;busy=true;
  if(reset)filter={q:query.input.value,state:state.input.value};
  const controls=[...panel.querySelectorAll('button,input,select')];controls.forEach(c=>{c.disabled=true;});
  rows.replaceChildren();status.textContent='جارٍ تحميل المساحات…';
  try{
   const params=new URLSearchParams({limit:'25',q:filter.q});if(filter.state)params.set('state',filter.state);if(after)params.set('after',after);
   const d=await api('/api/admin/tenants?'+params);
   for(const tenant of d.tenants)rows.append(h('article',{class:'card mini'},h('h3',{},tenant.name),h('p',{style:'overflow-wrap:anywhere'},tenant.id),h('p',{},states[tenant.state]),button('فواتير '+tenant.name,()=>selectTenant(tenant.id))));
   if(d.has_more)rows.append(button('المساحات التالية',()=>load(d.next_after)));
   if(after)rows.append(button('بداية النتائج',()=>load()));
   status.textContent=d.tenants.length?'عُرضت '+d.tenants.length+' مساحة.':'لا توجد مساحات مطابقة.';
  }catch(error){status.textContent=msg(error);rows.append(button('إعادة تحميل المساحات',()=>load(after)));}
  finally{busy=false;controls.forEach(c=>{c.disabled=false;});}
 }
 panel.append(button('بحث المساحات',()=>load(null,true)),status,rows);
 load();return panel;
}
