import {api,button,field,h,newRequestKey,selectField} from './ui.mjs';

const scenarios={statement_short:'نقص مبلغ التسوية',statement_duplicate:'تكرار حركة الكشف',refund_retry:'فشل الاسترداد ثم نجاح الإعادة',paid:'نجاح وتكرار الإشعار',failed:'تعثر الدفع',retry:'تعثر ثم نجاح',reordered:'وصول الإشعارات بترتيب مختلف',refund:'استرداد بعد النجاح',mismatch:'اختلاف المبلغ',
  split_refund:'استرداد كامل على دفعتين',excess_refund:'محاولة تجاوز المحصل بعد الاسترداد',
  early_refund:'وصول الاسترداد قبل التحصيل',double_capture:'تحصيل ثانٍ بمرجع مختلف',currency_mismatch:'اختلاف العملة'};
const instructions={
  split_refund:'اختر مبلغ الدفعة الأولى بأصغر وحدة نقدية. يُسترد الباقي في الدفعة الثانية، ويُعاد كل إشعار مرة.',
  excess_refund:'بعد استرداد كامل المحصل سيحاول المختبر استرداد وحدة نقدية صغرى إضافية.',
  early_refund:'سيصل الاسترداد أولًا، ثم التحصيل ثم نسخة من إشعار الاسترداد السابق. يبقى الاسترداد للمراجعة.',
  double_capture:'سيصل إشعار تحصيل ثانٍ بمعرّف مختلف. يُحسب التحصيل الأول فقط.',
  currency_mismatch:'سيرسل المختبر مبلغ الفاتورة الرقمي بعملة مختلفة دون أي تحويل عملات.'
};
const invoiceStates={open:'مفتوحة',settled:'مسوّاة',void:'ملغاة'};
const results={paid:'نجاح تجريبي',failed:'تعثر تجريبي',pending:'بانتظار المطابقة',refunded:'استرداد تجريبي كامل',partial_refund:'استرداد تجريبي جزئي'};
const decisions={refund_failed:'لم يُخصم الاسترداد المتعثر',applied:'احتُسب في التجربة',duplicate:'مكرر',late:'متأخر',mismatch:'غير مطابق',unmatched_refund:'استرداد غير مطابق',already_captured:'سبق احتسابه'};
const kinds={refund_failed:'فشل استرداد',failed:'تعثر',capture:'تحصيل',refund:'استرداد'};

function statementForm(item,url){
  const input=h('textarea',{'aria-label':'كشف تجريبي بصيغة JSON',maxlength:60000,rows:4});
  const status=h('p',{role:'status'});
  const fee=field('رسوم المزود بأصغر وحدة','number','',{min:0,step:1});
  const payout=field('صافي التسوية الوارد بأصغر وحدة','number','',{step:1});
  const compare=button('مطابقة الكشف التجريبي',async()=>{
    compare.disabled=true;
    try{
      const body={revision:item.revision,rows:JSON.parse(input.value)};
      if(fee.input.value||payout.input.value){
        if(!fee.input.value||!payout.input.value||![fee.input,payout.input].every(f=>f.checkValidity()&&Number.isSafeInteger(Number(f.value)))){
          status.textContent='أدخل الرسوم والصافي معًا بوحدات صحيحة.';return;
        }
        body.settlement={fee_minor:Number(fee.input.value),payout_minor:Number(payout.input.value),currency:item.inputs.currency};
      }
      const result=await api(url+'/compare',body);
      status.textContent=(result.complete?'تطابق كامل':'مراجعة مطلوبة')+' · مطابق '+result.matched_count+' · مفقود '+result.missing_count+' · دون تسوية مالية';
      if(result.settlement)status.textContent+=' · المتوقع '+result.settlement.expected_minor+' · فرق الوارد '+result.settlement.variance_minor+' بأصغر وحدة';
    }catch{status.textContent='تعذرت المقارنة. راجع صيغة الكشف وصلاحية الوصول.';}
    finally{compare.disabled=false;}
  });
  return h('details',{},h('summary',{},'مقارنة كشف مستقل للتجربة'),
    h('p',{},'أدخل مصفوفة JSON تجريبية حتى 100 حركة دون بيانات شخصية. الاسترداد سالب. لا يُعتمد الكشف لإثبات الدفع.'),
    h('code',{},'reference, event_id, invoice_id, checkout_id, currency, amount_minor'),input,
    h('p',{},'مطابقة صافي التسوية اختيارية بعملة التجربة '+item.inputs.currency+' بعد الاسترداد والرسوم.'),fee.node,payout.node,compare,status);
}

function receipt(item,price,state,url){
  const amount=n=>price({amount_minor:n,currency:item.inputs.currency,minor_unit_exponent:item.minor_unit_exponent});
  return h('article',{style:'overflow-wrap:anywhere'},
    h('h3',{},'تجربة رقم '+item.revision+' · '+results[item.outcome]),
    h('p',{},scenarios[item.inputs.scenario]+' · '+item.plan_code+' · إصدار '+item.plan_version),
    h('p',{},'مرجع الفاتورة '+item.inputs.invoice_id),
    h('p',{},'قيمة الفاتورة عند التجربة '+amount(item.inputs.amount_minor)+' · حالتها الآن '+(invoiceStates[state]||'غير متاحة')),
    h('p',{},'وقت التجربة '+item.created_at),
    h('strong',{},'المحصل '+amount(item.captured_minor)+' · المسترد '+amount(item.refunded_minor)+' · الصافي '+amount(item.net_minor)),
    item.statement?h('p',{},'مطابقة كشف تجريبي · '+(item.statement.complete?'مكتملة':'غير مكتملة')+' · '+item.statement.matched_count+' حركة · '+amount(item.statement.confirmed_minor)):null,
    statementForm(item,url),
    item.policy?h('p',{},'حد الاسترداد للمراجعة '+item.policy.values.refund_limit_bps/100+'% · إصدار '+item.policy.revision+
      (item.refund_limit_exceeded?' · تجاوزت الاستردادات الحد':'')):null,
    item.review_required?h('p',{class:'notice'},'تحتاج التجربة إلى مراجعة. راجع قرارات الأحداث غير المطابقة قبل اتخاذ أي إجراء.'):null,
    h('details',{},h('summary',{},'تفاصيل أحداث التجربة'),
      h('p',{},'مرجع التجربة '+item.checkout_id),
      h('ol',{},item.events.map(event=>{
        const value=event.currency===item.inputs.currency?amount(event.amount_minor):
          event.amount_minor+' بأصغر وحدة من '+event.currency;
        return h('li',{},kinds[event.kind]+' · تسلسل '+event.sequence+' · '+value+' · '+decisions[event.decision],
          h('p',{class:'muted small'},'مرجع الحدث '+event.event_id),
          event.reverses_event_id?h('p',{},'يعكس التحصيل '+event.reverses_event_id):null,
          event.net_after_minor!=null?h('p',{},'الصافي بعد الحدث '+amount(event.net_after_minor)):null);
      }))));
}

function bankPreview(url,denied){
  const format=selectField('صيغة الكشف التجريبي',[['mt940','MT940'],['camt053','camt.053']],'mt940');
  const account=field('مرجع الحساب في الكشف','text','',{maxlength:64});
  const file=h('input',{type:'file','aria-label':'ملف كشف اصطناعي',style:'max-width:100%'});
  const targets=h('textarea',{rows:3,dir:'ltr','aria-label':'أرقام التجارب والمراجع والرسوم',placeholder:'1,REF1,20',maxlength:5000});
  const output=h('div',{role:'status'});
  const reasons={exact_match:'مطابقة تامة',duplicate_reference:'مرجع مكرر',currency_mismatch:'اختلاف العملة',
    amount_mismatch:'اختلاف المبلغ',bank_reference_not_found:'لم يوجد المرجع للحساب',noncredit_or_pending:'حركة معلقة أو مدينة',
    reversal_or_batch:'حركة معكوسة أو مجمعة',noncredit_or_reversal:'حركة مدينة أو معكوسة'};
  const group=h('fieldset',{class:'access-form',style:'min-width:0;max-width:100%'},format.node,account.node,file,
    h('p',{},'اكتب سطرًا لكل فاتورة، بالترتيب رقم التجربة ثم المرجع البنكي ثم الرسوم بأصغر وحدة، وافصل بينها بفواصل.'),targets);
  const run=button('معاينة المطابقة البنكية',async()=>{
    const selected=file.files[0];
    if(!selected||!selected.size||selected.size>262144||!account.input.value.trim()){
      output.textContent='اختر ملفًا تجريبيًا بحجم لا يتجاوز 256 كيلوبايت وأدخل الحساب.';return;
    }
    group.disabled=true;output.textContent='جارٍ التحقق…';
    try{
      const items=targets.value.trim().split(/\r?\n/).map(line=>{
        const parts=line.split(/[,،]/).map(s=>s.trim());
        if(parts.length!==3||!/^\d+$/.test(parts[0])||!parts[1]||!/^\d+$/.test(parts[2]))throw Error();
        return {revision:Number(parts[0]),reference:parts[1],fee_minor:Number(parts[2])};
      });
      const content=new TextDecoder('utf-8',{fatal:true}).decode(await selected.arrayBuffer());
      const result=await api(url+'/bank-preview',{format:format.input.value,account:account.input.value.trim(),items,content});
      output.replaceChildren(h('strong',{},result.complete?'تطابقت كل التجارب المختارة دون أثر مالي':'تلزم مراجعة النتائج'),
        ...result.items.map(item=>h('p',{},'التجربة '+item.revision+' · '+(reasons[item.reason]||'غير مطابقة')+
          (item.review_required?' · مراجعة مطلوبة':''))));
    }catch(e){
      if(!denied(e))output.textContent='تعذرت المقارنة. تحقق من الصيغة وتوازن الكشف واختر تجربة واحدة لكل فاتورة بصافي موجب.';
    }finally{group.disabled=false;}
  });
  group.append(run);
  group.addEventListener('input',()=>output.replaceChildren());
  return h('details',{},h('summary',{},'استيراد كشف تجريبي ومطابقته'),
    h('p',{},'ملف UTF-8 اصطناعي فقط. يفحصه خادم المساحة دون حفظ الملف أو إرسال محتواه إلى مزود خارجي. الحد 50 فاتورة.'),group,output);
}

export function paymentTrials(main,base,invoices,price){
  const url=base+'/payment-trials',eligible=invoices.filter(i=>i.status==='open'&&i.amount_minor>0);
  const panel=h('details',{class:'access-form','aria-label':'مختبر الدفع'},h('summary',{},'تجربة الدفع والاسترداد'),
    h('p',{},'محاكاة محلية لا ترسل بيانات أو أموالًا ولا تغيّر الفاتورة أو الاشتراك. لا تدخل بيانات بطاقة.'));
  const status=h('p',{'aria-live':'polite'}),history=h('div',{});
  const invoice=selectField('فاتورة التجربة',eligible.map(i=>[i.id,price(i)+' · '+i.id]),eligible[0]?.id);
  const source=selectField('تصفية التجارب حسب الفاتورة',[['','كل الفواتير'],...invoices.map(i=>[i.id,price(i)+' · '+i.id])],'');
  const review=selectField('تصفية قرارات التجربة',[['all','كل النتائج'],['review','تحتاج مراجعة فقط']],'all');
  const filters=h('fieldset',{class:'access-form',style:'min-width:0;max-width:100%'},
    h('legend',{},'البحث في سجل التجارب'),source.node,review.node);
  function resetPage(){
    history.replaceChildren();
    void load();
  }
  source.input.addEventListener('change',resetPage);
  review.input.addEventListener('change',resetPage);
  const scenario=selectField('سيناريو التجربة',Object.entries(scenarios),'paid');
  const refund=field('مبلغ الاسترداد بأصغر وحدة نقدية','number','',{step:1,min:1,required:true});
  const run=h('button',{class:'btn',type:'submit'},'تشغيل تجربة معزولة');
  const help=h('p',{class:'muted small','aria-live':'polite'});
  const box=h('fieldset',{class:'access-form',style:'min-width:0;max-width:100%'},invoice.node,scenario.node,help,refund.node,run);
  const form=h('form',{},box);
  const chosen=()=>eligible.find(i=>i.id===invoice.input.value);
  let key=newRequestKey(),busy=false,loaded=false;
  function adjust(){
    const split=scenario.input.value==='split_refund';
    const total=chosen()?.amount_minor||0;
    refund.node.hidden=refund.input.disabled=!split&&scenario.input.value!=='refund';
    refund.input.max=String(split?total-1:total);
    run.disabled=split&&total<2;
    help.textContent=run.disabled?'لا يمكن تقسيم مبلغ يقل عن وحدتين نقديتين صغريين.':instructions[scenario.input.value]||'';
    help.hidden=!help.textContent;
  }
  adjust();
  form.addEventListener('input',()=>{key=newRequestKey();adjust();});
  form.addEventListener('change',adjust);
  const refresh=button('تحديث سجل التجارب',()=>load());
  function lock(value){
    busy=value;
    box.disabled=value||!loaded;
    refresh.disabled=filters.disabled=value;
  }
  function denied(e){
    if([401,403,404].includes(e.status)){
      loaded=false;
      panel.replaceChildren(h('summary',{},'تجربة الدفع والاسترداد'),h('p',{},'تعذر الوصول إلى التجارب. حدّث الصفحة للتحقق من الصلاحيات.'));
      return true;
    }
    return false;
  }
  async function load(before=null,notice=''){
    if(busy)return;
    lock(true);status.textContent='جارٍ تحميل التجارب…';
    try{
      const query=new URLSearchParams();
      if(before)query.set('before',before);
      if(source.input.value)query.set('invoice_id',source.input.value);
      if(review.input.value==='review')query.set('review_only','true');
      const page=await api(url+(query.size?'?'+query:''));
      if(!before)history.replaceChildren();
      history.querySelector('[data-older]')?.remove();
      history.append(...page.items.map(item=>receipt(item,price,page.invoice_states?.[item.inputs.invoice_id],url)));
      if(page.next_before){const more=button('تجارب أقدم',()=>load(page.next_before));more.dataset.older='';history.append(more);}
      loaded=true;
      status.textContent=notice||(page.items.length?'أحدث التجارب أولًا.':query.size?'لا توجد نتائج مطابقة.':'لا توجد تجارب مسجلة.');
    }catch(e){
      if(!denied(e))status.textContent=notice+' تعذر تحديث السجل. أعد تحميله.';
    }finally{lock(false);}
  }
  form.addEventListener('submit',async event=>{
    event.preventDefault();
    const i=chosen();
    if(!i||busy||!loaded||run.disabled||!form.reportValidity())return;
    const body={invoice_id:i.id,currency:i.currency,amount_minor:i.amount_minor,request_key:key,
      scenario:scenario.input.value,refund_minor:refund.input.disabled?0:Number(refund.input.value)};
    lock(true);status.textContent='جارٍ تشغيل المحاكاة…';
    try{
      const result=await api(url,body);
      source.input.value='';
      review.input.value='all';
      history.replaceChildren();
      key=newRequestKey();lock(false);
      await load(null,result.replayed?'استُعيدت التجربة السابقة دون تكرار.':'حُفظت التجربة دون أثر مالي.');
    }catch(e){
      if(!denied(e))status.textContent=e.status===409?'تعذرت مطابقة الفاتورة أو الطلب. حدّث صفحة الاشتراك.':
        e.status>=400&&e.status<500?'راجع المبلغ والبيانات.':'النتيجة غير مؤكدة. أعد المحاولة دون تغيير البيانات.';
    }finally{lock(false);}
  });
  box.disabled=true;
  panel.append(eligible.length?form:h('p',{},'تتطلب تجربة جديدة فاتورة مفتوحة بمبلغ موجب.'),bankPreview(url,denied),filters,status,refresh,history);
  panel.addEventListener('toggle',()=>{if(panel.open&&!loaded)load();});
  main.append(panel);
}
