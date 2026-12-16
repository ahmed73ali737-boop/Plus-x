import {evidencePanel,evidenceError} from './payment-evidence.mjs';
import {api,button,field,h,newRequestKey} from './ui.mjs';
export function reconciliationPanel(initialTenant=''){
  const tenant=field('معرّف المستأجر للمصالحة','text',initialTenant,{required:true,maxlength:64}),status=h('p',{role:'status'}),rows=h('div');
  const panel=h('section',{class:'card form-card'},h('h2',{},'مصالحة فواتير المستأجر'),h('p',{},'تسجيل إثبات دفع تمت مراجعته خارج النظام. هذه العملية لا تسحب مبلغًا من العميل ولا تُنشئ استردادًا.'),tenant.node,status,rows);
  let loading=false;
  tenant.input.addEventListener('input',()=>{rows.replaceChildren();status.textContent='تغيّر المستأجر؛ اعرض فواتيره قبل المصالحة.';});
  async function load(){
    if(loading||!tenant.input.reportValidity())return;
    loading=true;tenant.input.disabled=true;loadButton.disabled=true;rows.replaceChildren();status.textContent='جارٍ تحميل الفواتير…';
    const id=tenant.input.value.trim(),base='/api/admin/tenants/'+encodeURIComponent(id)+'/billing';
    try{
      const data=await api(base);rows.replaceChildren();status.textContent='';
      if(!data.invoices.length)rows.append(h('p',{},'لا توجد فواتير لهذا المعرّف.'));
      else rows.append(evidencePanel(base,data.invoices,()=>{if(tenant.input.value.trim()===id)return load();},true));
      for(const invoice of data.invoices){
        const row=h('article',{class:'card mini'},h('strong',{},invoice.id),h('p',{},invoice.amount_minor+' '+invoice.currency+' بالوحدات الصغرى'),h('p',{},invoice.period_start+' — '+invoice.period_end),h('p',{},invoice.status));
        if(invoice.status==='open'){
          const reference=field('مرجع الدفع الخارجي','text','',{required:true,maxlength:140,dir:'ltr'});let key=newRequestKey();reference.input.addEventListener('input',()=>{key=newRequestKey();});
          row.append(reference.node,button('تسجيل المصالحة اليدوية',async()=>{
            if(!reference.input.reportValidity()||!confirm('هل تحققت من استلام المبلغ والعملة والفترة ومرجع الدفع لهذه الفاتورة؟'))return;
            try{await api(base+'/invoices/'+invoice.id+'/reconcile',{request_key:key,reference:reference.input.value.trim(),amount_minor:invoice.amount_minor,currency:invoice.currency});await load();status.textContent='تم تسجيل المصالحة اليدوية.';}catch(e){status.textContent=evidenceError(e);}
          }));
        }rows.append(row);
      }
    }catch(e){status.textContent=evidenceError(e);}
    finally{loading=false;tenant.input.disabled=false;loadButton.disabled=false;}
  }
  const loadButton=button('عرض فواتير المستأجر',load);
  panel.insertBefore(loadButton,status);if(initialTenant)load();return panel;
}
