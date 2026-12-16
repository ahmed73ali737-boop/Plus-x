import {api,button,h,newRequestKey,selectField} from './ui.mjs';

const actionNames={submit:'طلب تسوية',reverse:'طلب عكس',approve:'اعتماد',withdraw:'سحب',decline:'رفض'};
const reasons={correction:'تصحيح',refund:'استرداد جديد',credit_change:'تغيّر إشعار دائن',
  unverified:'تعذر التحقق',mismatch:'عدم المطابقة',obsolete:'بيانات قديمة',cancelled:'إلغاء الطلب'};
const notices={pending_evidence:'إثبات معلق',refunds_changed:'تغيّرت الاستردادات',credits_changed:'تغيّرت الإشعارات الدائنة',
  owner_changed:'انتقلت الملكية'};
const accounts={bank:'البنك',clearing:'المقاصة',fees:'الرسوم',receivable:'الذمم',refunds:'الاستردادات'};
const text=s=>h('p',{},s);

function exportEntry(event){
  const lines=['revision,kind,refund_revision,currency,account,debit_minor,credit_minor,digest'];
  const r=event.receipt;
  for(const j of r.journals)for(const l of j.lines)
    lines.push([event.revision,j.kind,j.refund_revision,r.currency,l.account,l.debit_minor,l.credit_minor,r.statement_digest].join(','));
  const url=URL.createObjectURL(new Blob([lines.join('\r\n')+'\r\n'],{type:'text/csv;charset=utf-8'}));
  h('a',{href:url,download:'settlement-'+event.revision+'.csv'}).click();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
}

function receipt(r){
  const box=h('div',{style:'overflow-wrap:anywhere'});
  if(r.operation==='settle'&&r.journals){
    box.append(text('تحصيل '+r.gross_minor+' · رد '+r.refunded_minor+' · رسوم '+r.fee_minor+' · تحويل '+r.payout_minor+' '+r.currency));
    if(r.tax){
      box.append(text('مسودة '+r.tax.draft_revision+' حتى الحركة '+r.tax.through_sequence+' · الضريبة المتبقية '+r.tax.remaining_tax_minor));
      for(const a of r.tax.allocations)box.append(text('الاسترداد '+a.refund_revision+' ← الإشعار '+a.credit_sequence+' · البند '+a.line+' · '+a.amount_minor));
    }else box.append(text('دون مطابقة مسودة ضريبية.'));
  }
  if(r.source_revision)box.append(text('عكس التسوية رقم '+r.source_revision+' · '+r.currency));
  if(r.reason)box.append(text(reasons[r.reason]));
  box.append(text('بصمة الكشف المطابَق '+r.statement_digest));
  for(const j of r.journals||[]){
    const details=h('details',{},h('summary',{},'قيد متوازن · '+j.total_minor+' '+r.currency+
      (j.refund_revision?' · استرداد '+j.refund_revision:'')));
    for(const l of j.lines)details.append(text(accounts[l.account]+' · مدين '+l.debit_minor+' · دائن '+l.credit_minor));
    box.append(details);
  }
  return box;
}

export function settlementBook(endpoint,target,platform,describe){
  const url=endpoint+'/settlements',notice=h('p',{role:'status'}),actions=h('div'),history=h('div');
  const panel=h('section',{class:'card mini'},h('h3',{},'دفتر التسويات اليدوية'),
    text('المبالغ بأصغر وحدة. الاعتماد يسجل قيدًا محليًا فقط. لا يحرّك أموالًا ولا يصدر فاتورة ضريبية.'),
    button('تحديث سجل التسوية',()=>load(),'btn secondary'),notice,actions,history);
  let generation=0,review=null;
  const valid=v=>v===generation&&panel.isConnected;
  function clear(){
    generation++;review=null;actions.replaceChildren();history.replaceChildren();notice.textContent='';
  }
  function command(label,body,confirmation){
    const request_key=newRequestKey(),invoice_id=target.value;
    let busy=false;
    const b=button(label,async()=>{
      if(busy||!b.isConnected||target.value!==invoice_id||!confirm(confirmation))return;
      busy=true;b.disabled=true;
      const v=++generation;
      try{
        const event=await api(url,{...body(),invoice_id,request_key,confirmed:true});
        if(valid(v)){
          review=null;search++;inbox.replaceChildren();
          await load(null,actionNames[event.action]+' · حُفظت الحركة '+event.revision);
        }
      }catch(e){if(valid(v))notice.textContent=describe(e);}
      finally{busy=false;b.disabled=false;}
    });
    return b;
  }
  function controls(data){
    const {revision,active,pending,alerts}=data;
    actions.replaceChildren(text(active?'التسوية النشطة رقم '+active.revision:'لا توجد تسوية نشطة.'));
    if(alerts.length)actions.append(text(alerts.map(x=>notices[x]).join(' · ')+' · راجع الحالة قبل المتابعة.'));
    if(pending){
      const r=pending.receipt;
      actions.append(text(actionNames[pending.action]+' بانتظار القرار · '+revision),receipt(r));
      if(!platform){
        actions.append(command('سحب طلب التسوية',()=>({action:'withdraw',reason:'cancelled',revision}),'سحب الطلب الحالي؟'));
        return;
      }
      const reason=selectField('سبب رفض التسوية',['unverified','mismatch','obsolete'].map(k=>[k,reasons[k]]),'unverified');
      actions.append(reason.node,command('رفض طلب التسوية',()=>({action:'decline',revision,reason:reason.input.value}),'رفض الطلب مع تسجيل السبب؟'));
      const reverse=pending.action==='reverse';
      if(alerts.includes('owner_changed'))return;
      if(!reverse&&(!review||review.report.digest!==r.statement_digest||!review.report.complete||alerts.length)){
        actions.append(text('أعد مطابقة الكشف المستقل بنفس الإعدادات والرسوم والتحويل قبل الاعتماد.'));return;
      }
      actions.append(command(reverse?'اعتماد عكس التسوية':'اعتماد قيد التسوية',()=>({
        action:'approve',revision,statement_digest:r.statement_digest,statement:reverse?null:review.statement}),
        'اعتماد القيد المحلي بعد مراجعة التفاصيل؟'));
    }else if(!platform&&active){
      const reason=selectField('سبب عكس التسوية',['correction','refund','credit_change'].map(k=>[k,reasons[k]]),'correction');
      actions.append(reason.node,command('طلب عكس التسوية',()=>({action:'reverse',revision,
        source_revision:active.revision,reason:reason.input.value}),'طلب قيد عكسي مستقل دون تعديل التحصيل أو رد أموال؟'));
    }else if(!platform&&review?.report.complete&&review.report.settlement){
      const draft_revision=review.draft,statement=review.statement;
      actions.append(button('معاينة قيد التسوية',async()=>{
        const v=++generation;
        try{
          const x=await api(url+'/preview',{statement,draft_revision});
          if(!valid(v))return;
          actions.replaceChildren(receipt(x.receipt),command('إرسال التسوية للمراجعة',()=>({
            action:'submit',statement,draft_revision,digest:x.digest,revision:x.revision}),'إرسال القيد للمراجعة المستقلة؟'));
        }catch(e){if(valid(v))notice.textContent=describe(e);}
      }));
    }else if(!platform)actions.append(text('أكمل مطابقة الحركات والرسوم والتحويل لإنشاء طلب.'));
  }
  async function load(before=null,message=''){
    const v=++generation;
    if(!before){actions.replaceChildren();history.replaceChildren();}
    notice.textContent='جارٍ تحميل السجل…';
    try{
      const data=await api(url+'?invoice_id='+encodeURIComponent(target.value)+(before?'&before='+before:''));
      if(!valid(v))return;
      if(!before)controls(data);
      history.querySelector('[data-more]')?.remove();
      for(const item of data.items){
        const d=h('details',{},h('summary',{},item.revision+' · '+actionNames[item.action]+' · '+
          (item.receipt.operation==='reverse'?'عكس':'تسوية')+' · '+new Date(item.created_at).toLocaleString('ar-YE')),receipt(item.receipt));
        if(item.action==='approve')d.append(button('تنزيل القيد المعتمد CSV',()=>exportEntry(item),'btn secondary'));
        history.append(d);
      }
      if(data.next_before){
        const b=button('عرض حركات تسوية أقدم',()=>load(data.next_before),'btn secondary');
        b.dataset.more='1';history.append(b);
      }
      notice.textContent=message;
    }catch(e){if(valid(v))notice.textContent=describe(e);}
  }
  const inbox=h('div'),filter=selectField('تصفية سجل التسويات',[['true','بانتظار المراجعة'],['false','كل الفواتير ذات الحركات']],'true');
  let search=0;
  async function list(after=''){
    const turn=++search;
    if(!after)inbox.replaceChildren();
    try{
      const data=await api(url+'/inbox?pending='+filter.input.value+'&after='+encodeURIComponent(after));
      if(turn!==search||!panel.isConnected)return;
      inbox.querySelector('[data-next]')?.remove();
      for(const row of data.items)inbox.append(button(actionNames[row.action]+' · فاتورة '+row.invoice_id+' · '+row.revision,()=>{
        target.value=row.invoice_id;
        target.dispatchEvent(new Event('change',{bubbles:true}));
        if(target.value===row.invoice_id)load();
        else notice.textContent='حدّث قائمة الفواتير.';
      },'btn secondary'));
      if(!inbox.childElementCount)inbox.append(text('لا توجد تسويات مطابقة.'));
      if(data.next_after){
        const next=button('عرض المزيد من الفواتير',()=>list(data.next_after),'btn secondary');
        next.dataset.next='1';inbox.append(next);
      }
    }catch(e){if(turn===search)inbox.replaceChildren(text(describe(e)));}
  }
  filter.input.onchange=()=>list();
  panel.insertBefore(h('details',{},h('summary',{},'طلبات التسوية حسب الفاتورة'),filter.node,
    button('عرض طلبات التسوية',()=>list(),'btn secondary'),inbox),notice);
  return {panel,clear,show(statement,report,draft){review={statement,report,draft};return load();}};
}
