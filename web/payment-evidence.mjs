import {settlementBook} from './settlement-book.mjs';
import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';

const states={pending:'بانتظار المراجعة',approved:'مقبول',declined:'مرفوض',withdrawn:'مسحوب',void:'ملغى'};
const reasons={not_found:'المرجع غير موجود',wrong_amount:'اختلاف المبلغ أو العملة',wrong_invoice:'الفاتورة غير مطابقة',duplicate:'مرجع مكرر',unverified:'تعذر التأكد من الحركة'};
const outcomes={...reasons,owner:'سحبه المالك',invoice_void:'أُلغيت الفاتورة',matched:'طابقته الإدارة مع الكشف'};
const errors={
  SETTLEMENT_INCOMPLETE:'أكمل مطابقة الحركات وأدخل الرسوم والتحويل.',
  SETTLEMENT_STALE:'تغيّرت الحركات أو الطلب. حدّث السجل وأعد المطابقة.',
  SETTLEMENT_BUSY:'يوجد طلب أو قيد نشط. راجع السجل أولًا.',
  SETTLEMENT_TAX_SCOPE:'اختر مسودة أصلية مرتبطة بهذه الفاتورة بنفس العملة والإجمالي.',
  SETTLEMENT_CREDIT_GAP:'إجمالي الإشعارات الدائنة النشطة لا يساوي الاسترداد المعتمد.',
  TAX_DRAFT_CONFLICT:'راجع رقم المسودة في إعدادات الضريبة.',
  MANUAL_SETTLEMENT_REQUIRED:'اختر فاتورة مسوّاة يدويًا بعد تحديث الفواتير.',
  STATEMENT_CAPACITY_EXCEEDED:'تجاوزت حركات الفاتورة حد 200 حركة. تلزم مراجعة مستقلة.',
  EVIDENCE_PREVIEW_CHANGED:'تغيرت بيانات المطابقة. أعد مقارنة الكشف.',
  EVIDENCE_STATEMENT_INVALID:'راجع عناوين الكشف والحساب والتواريخ والأرصدة ودقة العملة.',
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
  function invoiceReport(){
    const settled=invoices.filter(i=>i.status==='settled'&&i.settlement==='manual_platform_attestation');
    if(!settled.length)return;
    const target=selectField('فاتورة مراجعة الحركات',settled.map(i=>[i.id,i.id+' · '+i.amount_minor+' '+i.currency]),settled[0].id);
    const {section,file,account,source}=statementControls(true);
    const fee=field('رسوم الفاتورة','text','',{dir:'ltr',inputmode:'numeric',maxlength:16});
    const paid=field('التحويل الصافي الفعلي','text','',{dir:'ltr',maxlength:17});
    const result=h('div',{role:'status'});
    section.append(target.node,line('اختياريًا أدخل الرسوم والتحويل معًا بأصغر وحدة من عملة الفاتورة. استخدم صفرًا عند غياب الرسوم.'),fee.node,paid.node);
    function minor(input){
      const text=input.value.trim().replace(/[٠-٩۰-۹]/g,c=>String(c.charCodeAt(0)%16));
      return /^-?\d+$/.test(text)&&Number.isSafeInteger(Number(text))?Number(text):NaN;
    }
    const book=settlementBook(endpoint,target.input,platform,evidenceError);
    const draft=field('رقم مسودة الضريبة المرتبطة (اختياري)','text','',{dir:'ltr',inputmode:'numeric',maxlength:10});
    if(!platform)section.append(draft.node,line('يتطلب الربط مطابقة جميع الاستردادات مع الإشعارات النشطة حسب ترتيب التسجيل.'));
    function reset(){result.replaceChildren();book.clear();}
    section.addEventListener('input',reset);
    section.addEventListener('change',reset);
    section.append(button('مطابقة حركات الفاتورة',async()=>{
      if(busy)return;
      reset();
      const selected=file.files[0];
      if(!selected||!selected.size||selected.size>262144||!account.input.reportValidity()){
        result.textContent='اختر ملفًا مناسبًا وأدخل رمز الحساب البديل.';return;
      }
      const item=settled.find(i=>i.id===target.input.value);
      const body={invoice_id:item.id};
      if(fee.input.value||paid.input.value){
        const fee_minor=minor(fee.input),payout_minor=minor(paid.input);
        if(!(fee_minor>=0)||!Number.isSafeInteger(payout_minor)){
          result.textContent='أدخل عددين صحيحين ضمن النطاق المسموح. لا يمكن أن تكون الرسوم سالبة.';return;
        }
        body.settlement={currency:item.currency,fee_minor,payout_minor};
      }
      lock(true);
      try{
        result.textContent='جارٍ فحص الحركات…';
        const revision=draft.input.value.trim()?minor(draft.input):null;
        if(revision!==null&&!(revision>=1&&revision<2147483647)){result.textContent='أدخل رقم مسودة صالحًا.';return;}
        const statement={...body,...await source(selected)};
        const report=await api(endpoint+'/reconcile',statement);
        if(!section.isConnected)return;
        renderReview(result,report);
        await book.show(statement,report,revision);
      }catch(e){result.textContent=e instanceof TypeError?'تحقق من ترميز UTF-8 والاتصال.':evidenceError(e);}
      finally{lock(false);}
    },'btn secondary'),button('مسح بيانات المراجعة',()=>{
      for(const input of [file,account.input,fee.input,paid.input,draft.input])input.value='';
      reset();
    },'btn secondary'),result);
    panel.insertBefore(section,form);
    panel.insertBefore(book.panel,form);
  }
  function renderReview(box,r){
    const labels={...reasons,wrong_currency:'اختلاف العملة',wrong_amount:'اختلاف المبلغ أو الاتجاه',matched:'مطابق',pending:'معلّق',reversed:'معكوس'};
    box.replaceChildren(h('h3',{},r.complete?'تطابقت الحركات المطلوبة':'المطابقة غير مكتملة'),
      line('التحصيل '+r.gross_minor+' · الاستردادات '+r.refunded_minor+' · الصافي '+r.net_minor+' '+r.currency));
    if(r.extra_rows)box.append(line('حركات خارج الفاتورة '+r.extra_rows+' · راجع نطاق الكشف.'));
    if(r.pending_evidence)box.append(line('يوجد إثبات معلّق لم يدخل في الصافي. أعد المراجعة بعد البت فيه.'));
    for(const row of r.lines){
      box.append(line((row.revision?'استرداد رقم '+row.revision:'تحصيل')+' · '+labels[row.outcome]+' · المتوقع '+row.expected_minor+
        (row.booking?' · بالكشف '+row.observed_minor+' '+row.currency+' · '+row.booking:' · مرات الظهور '+row.occurrences)));
    }
    const s=r.settlement;
    box.append(line(s?'التحويل المتوقع '+s.expected_minor+' · الفرق (الفعلي ناقص المتوقع) '+s.variance_minor:'لم تتم مقارنة الرسوم والتحويل.'),
      line('بصمة المراجعة '+r.digest),button('تنزيل مراجعة الحركات CSV',()=>{
        const rows=['kind,revision,expected_minor,currency,occurrences,observed_minor,observed_currency,booking,outcome,extra_rows,pending_evidence,net_minor,fee_minor,payout_minor,due_minor,variance_minor,complete,digest'];
        for(const m of r.lines)rows.push([m.kind,m.revision,m.expected_minor,r.currency,m.occurrences,m.observed_minor,m.currency,m.booking,m.outcome,r.extra_rows,r.pending_evidence,r.net_minor,s?.fee_minor,s?.payout_minor,s?.expected_minor,s?.variance_minor,r.complete,r.digest].join(','));
        const url=URL.createObjectURL(new Blob([rows.join('\r\n')+'\r\n'],{type:'text/csv;charset=utf-8'}));
        h('a',{href:url,download:'invoice-review.csv'}).click();
        setTimeout(()=>URL.revokeObjectURL(url),30000);
      },'btn secondary'));
  }
  invoiceReport();
  function statementControls(review){
    const file=h('input',{type:'file',accept:'.csv,text/csv','aria-label':review?'كشف الفاتورة CSV':'كشف الإثبات CSV',style:'max-width:100%'});
    const account=field(review?'رمز حساب الفاتورة':'رمز الحساب البديل','text','',{dir:'ltr',maxlength:64,required:true});
    const delimiter=selectField('فاصل أعمدة الكشف',[[',','فاصلة'],[';','فاصلة منقوطة'],['،','فاصلة عربية'],['\t','جدولة']],',');
    const decimal=selectField('الفاصل العشري للكشف',[['.','نقطة'],[',','فاصلة'],['٫','فاصل عربي'] ],'.');
    const headers=selectField('عناوين أعمدة الكشف',[['en','إنجليزية'],['ar','عربية']],'en');
    const dates=selectField('ترتيب تاريخ الكشف',[['iso','2026-12-31'],['dmy','31/12/2026'],['mdy','12/31/2026']],'iso');
    const section=h('details',{style:'min-width:0;overflow-wrap:anywhere'},
      h('summary',{},review?'مراجعة حركات فاتورة مسوّاة':'مقارنة اختيارية بكشف CSV'),
      line(review?'اختر كشفًا منقحًا متصل الأرصدة يخص فاتورة واحدة برمز حساب بديل، حتى 200 حركة و256 كيلوبايت. تُرسل البيانات للمقارنة دون حفظ الملف أو تعديل الفاتورة. لا تثبت المراجعة التحويل لدى المزوّد.':'استخدم كشفًا منقحًا لحساب واحد برمز بديل، بحد أقصى 200 حركة و256 كيلوبايت. يُرسل إلى خادم المنصة للمقارنة، ويُعاد إرساله عند الاعتماد. يُحفظ تاريخ الحركة وبصمة المطابقة دون الملف.'),
      line('التاريخ، الحساب، العملة، المرجع، المبلغ، الرصيد، الحالة. اكتب الاسترداد بالسالب والسداد بالموجب بوحدات العملة الرئيسية.'),
      h('bdi',{dir:'ltr'},'date,account,currency,reference,amount,balance,status'),
      line('BOOK مقيدة، PDNG معلقة، RVSL معكوسة. يجب ترتيب الحركات زمنيًا ومطابقة الأرصدة.'),
      headers.node,delimiter.node,decimal.node,dates.node,account.node,file);
    async function source(selected){
        const profile={headers:headers.input.value,delimiter:delimiter.input.value,decimal:decimal.input.value,date_format:dates.input.value};
        const content=new TextDecoder('utf-8',{fatal:true}).decode(await selected.arrayBuffer());
        return {account:account.input.value.trim(),profile,content};
    }
    return {file,account,section,source};
  }
  function compareFile(box,path){
    const {file,account,section,source:read}=statementControls(false);
    const output=h('p',{role:'status'});
    let pin=null;
    function reset(){
      pin=null;
      output.textContent=file.files.length?'تحتاج إلى مقارنة الكشف قبل الاعتماد.':'';
    }
    section.addEventListener('input',reset);
    section.addEventListener('change',reset);
    section.append(button('مقارنة الكشف دون اعتماد',async()=>{
      if(busy)return;
      reset();
      const selected=file.files[0];
      if(!selected||!selected.size||selected.size>262144||!account.input.reportValidity()){
        output.textContent='اختر ملفًا مناسبًا وأدخل رمز الحساب البديل.';return;
      }
      lock(true);
      try{
        output.textContent='جارٍ التحقق من الحركات…';
        const source=await read(selected);
        const result=await api(path+'/compare',source);
        if(result.outcome==='matched'){
          pin={source,digest:result.digest};
          output.textContent='حركة مطابقة بتاريخ '+result.booking+' ضمن '+result.rows+' حركة. راجعها وأدخل القيم بشكل مستقل للاعتماد.';
        }else{
          output.textContent=({pending:'الحركة معلّقة',reversed:'الحركة معكوسة',...reasons})[result.outcome]+' · مرات ظهور المرجع '+result.occurrences;
        }
      }catch(e){output.textContent=e instanceof TypeError?'تحقق من ترميز UTF-8 والاتصال.':evidenceError(e);}
      finally{lock(false);}
    },'btn secondary'),button('إزالة الكشف والعودة للمراجعة اليدوية',()=>{
      file.value='';account.input.value='';reset();
    },'btn secondary'),output);
    box.append(section);
    return ()=>{
      if(file.files.length&&!pin){
        section.open=true;
        output.textContent='يلزم تطابق الكشف المحدد قبل اعتماد الإثبات.';
        return false;
      }
      return pin;
    };
  }
  function card(row){
    const path=endpoint+'/'+row.revision,decision=row.decision;
    const box=h('article',{class:'card mini'},h('strong',{},(row.kind==='payment'?'سداد':'استرداد')+' #'+row.revision+' · '+states[row.state]),
      line('الفاتورة '+row.invoice_id),line(row.amount_minor+' '+row.currency+' · '+row.submitted_at),
      h('bdi',{dir:'ltr'},row.reference));
    if(decision.reason)box.append(line(outcomes[decision.reason]+' · '+decision.decided_at));
    if(decision.booking)box.append(line('تاريخ القيد المطابق '+decision.booking),
      h('bdi',{dir:'ltr',style:'overflow-wrap:anywhere'},decision.statement_digest));
    if(row.state!=='pending')return box;
    if(!platform){
      box.append(button('سحب الإثبات',async()=>{
        if(confirm('سحب هذا الإثبات دون تغيير الفاتورة؟'))await submit(path+'/withdraw',{});
      },'btn secondary'));
      return box;
    }
    const ref=referenceField('المرجع من الكشف'),amount=amountField('المبلغ من الكشف','',Number.MAX_SAFE_INTEGER);
    const reason=selectField('سبب رفض الإثبات',[['','اختر السبب'],...Object.entries(reasons)],'');
    const comparison=compareFile(box,path);
    reason.input.required=true;
    box.append(ref.node,amount.node,button('اعتماد المطابقة',async()=>{
      const statement=comparison();
      if(statement===false)return;
      if(!ref.input.reportValidity()||!amount.input.reportValidity())return;
      if(!confirm('هل راجعت حركة '+(row.kind==='payment'?'التحصيل':'الاسترداد')+' وعملتها '+row.currency+' والفاتورة في كشف مستقل؟'))return;
      await submit(path+'/review',{state:'approved',reason:'matched',statement,confirmed:true,kind:row.kind,invoice_id:row.invoice_id,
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
