import {h,api,selectField,button,toast} from './ui.mjs';

export async function tenantContextPanel(host){
  const panel=h('section',{class:'card preference-card','data-tenant-context':'true'});
  host.append(panel);let epoch=0;
  async function load(){
    const revision=++epoch;
    const [context,scope]=await Promise.all([api('/api/account/tenant-context'),api('/api/account/tenants')]);
    if(revision!==epoch||!panel.isConnected)return;
    const choices=(scope.tenants||[]).filter(item=>item.state==='active');
    const selected=selectField('مساحتي الحالية',[['','دون تفضيل محفوظ'],...choices.map(item=>[item.id,item.name])],context.tenant?.id||'');
    const state=h('p',{role:'status','aria-live':'polite'});
    panel.replaceChildren(h('h2',{},'مساحة العمل الحالية'),h('p',{class:'muted'},'اختيار محفوظ في حسابك لتسهيل الرجوع إلى المساحة. لكل صفحة صلاحياتها وعضويتها المستقلة.'),selected.node);
    if(context.unavailable)panel.append(h('p',{class:'notice'},'المساحة المحفوظة لم تعد متاحة بهذه العضوية. اختر مساحة حالية؛ لا تُستعاد الصلاحيات من الاختيار القديم.'));
    panel.append(button('حفظ المساحة الحالية',async()=>{
      try{await api('/api/account/tenant-context',{tenant_id:selected.input.value||null,revision:context.revision},'PUT');toast('حُفظ اختيار المساحة.');await load();}
      catch(error){if(error.message==='TENANT_CONTEXT_CHANGED'){await load();throw new Error('تغيّر الاختيار من نافذة أخرى. راجع القيمة الحالية وأعد اختيارك.');}throw error;}
    }),state);
    if(context.tenant)panel.append(h('a',{href:'/account/tenants/'+encodeURIComponent(context.tenant.id),class:'btn secondary'},'فتح '+context.tenant.name));
  }
  try{await load();}catch(error){if(panel.isConnected)panel.replaceChildren(h('p',{role:'alert'},'تعذر تحميل اختيار مساحة العمل.'),button('إعادة المحاولة',load));}
}
