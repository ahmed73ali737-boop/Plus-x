import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';

const states={pending:'بانتظار المراجعة',approved:'مقبول',declined:'مرفوض',withdrawn:'مسحوب',void:'ملغى'};
const reasons={not_found:'المرجع غير موجود',wrong_amount:'اختلاف المبلغ أو العملة',wrong_invoice:'الفاتورة غير مطابقة',duplicate:'مرجع مكرر',unverified:'تعذر التأكد من الحركة'};
const outcomes={...reasons,owner:'سحبه المالك',invoice_void:'أُلغيت الفاتورة',matched:'طابقته الإدارة مع الكشف'};
const errors={
  EVIDENCE_PENDING:'يوجد إثبات معلّق لهذه الفاتورة. راجعه أو اسحبه قبل تقديم بديل.',
  EVIDENCE_MISMATCH:'لا يطابق الإدخال المستقل الإثبات. راجع الكشف والمرجع والمبلغ.',
  EVIDENCE_OWNER_CHANGED:'انتقلت الملكية. يلزم سحب الإثبات أو رفضه وتقديم إثبات جديد.',
  EVIDENCE_CLOSED:'سبق إغلاق هذا الإثبات. حدّث السجل.',
  EVIDENCE_INDEPENDENT_REVIEW:'تتطلب العملية مراجعًا مستقلًا عن المالك ومقدّم الإثبات.',
  PAYMENT_REFERENCE_ALREADY_USED:'سبق تسجيل المرجع. راجع الكشف قبل المتابعة.',
  REFUND_EXCEEDS_RECEIPT:'يتجاوز المبلغ المتبقي من التحصيل. حدّث السجل.',
  INVOICE_NOT_OPEN:'الفاتورة لم تعد مفتوحة. حدّث الفواتير.'
};
export const evidenceError=e=>errors[e.message]||msg(e);
const referenceField=label=>field(label,'text','',{dir:'ltr',required:true,maxlength:140,
  pattern:'[A-Za-z0-9][A-Za-z0-9_.\\/\\-]{0,139}',title:'ابدأ بحرف لاتيني أو رقم، ويمكن استخدام النقطة والشرطة والشرطة السفلية والمائلة'});
const amountField=(label,value,max)=>field(label,'number',String(value),{required:true,min:1,max,step:1,inputmode:'numeric'});
const line=text=>h('p',{},text);

export function evidencePanel(base,invoices,refresh,platform=false){
  const endpoint=base+'/evidence',list=h('div'),form=h('div'),status=h('p',{role:'status'});
  const filter=selectField('حالة الإثبات',[['all','كل الحالات'],['pending','بانتظار المراجعة']],platform?'pending':'all');
  const invoice=selectField('الفاتورة المطلوب عرض إثباتاتها',[['','كل الفواتير'],...invoices.map(i=>[i.id,i.id])],'');
  const summary=h('div');
  const panel=h('section',{class:'access-form','aria-label':'إثباتات الدفع والاسترداد'},
    h('h2',{},'إثباتات الدفع والاسترداد'),
    line('سجّل فقط حركة تمت خارج المنصة. المبالغ بأصغر وحدة نقدية. لا تكتب بيانات البطاقة أو الحساب.'),
    line('اعتماد الدفع يسوّي الفاتورة وفق شروط الاشتراك. اعتماد رد المبلغ يوثّق استلامه دون تحويل أموال أو تغيير الاشتراك أو إصدار إشعار ضريبي.'),
    summary,form,invoice.node,filter.node,status,list);
  let busy=false,before=null;
  const more=button('إثباتات أقدم',()=>load(true),'btn secondary');
  more.hidden=true;
  panel.insertBefore(button('تحديث الإثباتات',()=>refresh(),'btn secondary'),status);
  panel.append(more);
  function lock(value){
    busy=value;
    for(const control of panel.querySelectorAll('button,select,input'))control.disabled=value;
  }
  async function submit(path,body){
    if(busy)return;
    lock(true);
    try{
      await api(path,body);
      status.textContent='حُفظت العملية. جارٍ تحديث الفواتير…';
      try{await refresh();}catch{status.textContent='حُفظت العملية. تعذّر التحديث، أعد تحميل الفواتير.';}
    }catch(e){status.textContent=evidenceError(e);}
    finally{lock(false);}
  }
  function renderStatement(rows){
    summary.replaceChildren();
    if(!rows.length)return;
    summary.append(h('h3',{},'حصيلة التسويات اليدوية للمساحة بجميع الفواتير'));
    for(const row of rows)summary.append(line(row.currency+' · فواتير '+row.invoices+' · محصّل '+row.gross_minor+
      ' · مسترد '+row.refunded_minor+' · صافي '+row.net_minor));
    summary.append(button('تنزيل ملخص التسويات CSV',()=>{
      const lines=['currency,invoices,gross_minor,refunded_minor,net_minor'];
      for(const row of rows)lines.push([row.currency,row.invoices,row.gross_minor,row.refunded_minor,row.net_minor].join(','));
      const url=URL.createObjectURL(new Blob([lines.join('\r\n')+'\r\n'],{type:'text/csv;charset=utf-8'}));
      h('a',{href:url,download:'manual-settlements.csv'}).click();
      setTimeout(()=>URL.revokeObjectURL(url),30000);
    },'btn secondary'));
  }
  function submission(totals){
    const choices=invoices.filter(i=>i.amount_minor>0&&(i.status==='open'||i.settlement==='manual_platform_attestation'));
    if(!choices.length)return;
    const target=selectField('فاتورة الإثبات',choices.map(i=>[i.id,(i.status==='open'?'دفع ':'استرداد ')+i.id]),choices[0].id);
    const details=h('div');
    function show(){
      const item=choices.find(i=>i.id===target.input.value),refunded=totals[item.id]||0;
      const refund=item.status==='settled',max=item.amount_minor-refunded;
      details.replaceChildren(line('إجمالي الفاتورة '+item.amount_minor+' '+item.currency));
      if(refund)details.append(line('موثّق كمسترد '+refunded+' · المتبقي '+max+' '+item.currency));
      if(!max)return;
      const reference=referenceField('مرجع الحركة الخارجية'),amount=amountField('المبلغ المسترد بالوحدات الصغرى','',max);
      let key=newRequestKey();
      for(const el of [reference.input,amount.input])el.addEventListener('input',()=>{key=newRequestKey();});
      if(refund)details.append(amount.node);
      details.append(reference.node,button(refund?'تقديم إثبات استلام الاسترداد':'تقديم إثبات السداد',async()=>{
        if(!reference.input.reportValidity()||(refund&&!amount.input.reportValidity()))return;
        const n=refund?Number(amount.input.value):max;
        if(!confirm((refund?'هل استلمت فعليًا مبلغ ':'هل سددت فعليًا مبلغ ')+n+' '+item.currency+' بأصغر وحدة لهذه الفاتورة؟'))return;
        await submit(endpoint,{kind:refund?'refund':'payment',invoice_id:item.id,reference:reference.input.value,
          currency:item.currency,amount_minor:n,request_key:key,confirmed:true});
      }));
    }
    target.input.onchange=show;
    form.replaceChildren(target.node,details);
    show();
  }
  function card(row){
    const path=endpoint+'/'+row.revision,decision=row.decision;
    const box=h('article',{class:'card mini'},h('strong',{},(row.kind==='payment'?'سداد':'استرداد')+' #'+row.revision+' · '+states[row.state]),
      line('الفاتورة '+row.invoice_id),line(row.amount_minor+' '+row.currency+' · '+row.submitted_at),
      h('bdi',{dir:'ltr'},row.reference));
    if(decision.reason)box.append(line(outcomes[decision.reason]+' · '+decision.decided_at));
    if(row.state!=='pending')return box;
    if(!platform){
      box.append(button('سحب الإثبات',async()=>{
        if(confirm('سحب هذا الإثبات دون تغيير الفاتورة؟'))await submit(path+'/withdraw',{});
      },'btn secondary'));
      return box;
    }
    const ref=referenceField('المرجع من الكشف'),amount=amountField('المبلغ من الكشف','',Number.MAX_SAFE_INTEGER);
    const reason=selectField('سبب رفض الإثبات',[['','اختر السبب'],...Object.entries(reasons)],'');
    reason.input.required=true;
    box.append(ref.node,amount.node,button('اعتماد المطابقة',async()=>{
      if(!ref.input.reportValidity()||!amount.input.reportValidity())return;
      if(!confirm('هل راجعت حركة '+(row.kind==='payment'?'التحصيل':'الاسترداد')+' وعملتها '+row.currency+' والفاتورة في كشف مستقل؟'))return;
      await submit(path+'/review',{state:'approved',reason:'matched',confirmed:true,kind:row.kind,invoice_id:row.invoice_id,
        reference:ref.input.value,amount_minor:Number(amount.input.value),currency:row.currency});
    }),reason.node,button('رفض الإثبات',async()=>{
      if(reason.input.reportValidity()&&confirm('تأكيد الرفض وإبلاغ المالك بالسبب؟'))
        await submit(path+'/review',{state:'declined',reason:reason.input.value});
    },'btn secondary'));
    return box;
  }
  async function load(append){
    if(busy)return;
    lock(true);
    if(!append){list.replaceChildren();more.hidden=true;before=null;}
    status.textContent='جارٍ تحميل الإثباتات…';
    const params=new URLSearchParams({pending:String(filter.input.value==='pending')});
    if(invoice.input.value)params.set('invoice',invoice.input.value);
    if(before)params.set('before',before);
    try{
      const result=await api(endpoint+'?'+params);
      renderStatement(result.statement);
      if(!platform&&!form.childElementCount)submission(result.refunded_minor);
      list.append(...result.items.map(card));
      before=result.next_before;more.hidden=!before;
      status.textContent=list.childElementCount?'':'لا توجد إثباتات مطابقة.';
    }catch(e){status.textContent=evidenceError(e);}
    finally{lock(false);}
  }
  filter.input.onchange=invoice.input.onchange=()=>load(false);
  load(false);
  return panel;
}
