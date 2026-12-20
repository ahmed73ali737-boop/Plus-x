import {journalView} from './trial-journals.mjs';
import {api,button,field,h,newRequestKey,selectField} from './ui.mjs';

const scenarios={statement_short:'نقص مبلغ التسوية',statement_duplicate:'تكرار حركة الكشف',refund_retry:'فشل الاسترداد ثم نجاح الإعادة',paid:'نجاح وتكرار الإشعار',failed:'تعثر الدفع',retry:'تعثر ثم نجاح',reordered:'وصول الإشعارات بترتيب مختلف',refund:'استرداد بعد النجاح',mismatch:'اختلاف المبلغ',
  split_refund:'استرداد كامل على دفعتين',excess_refund:'محاولة تجاوز المحصل بعد الاسترداد',
  early_refund:'وصول الاسترداد قبل التحصيل',double_capture:'تحصيل ثانٍ بمرجع مختلف',currency_mismatch:'اختلاف العملة',
  dispute:'نزاع دفع مفتوح بعد التحصيل',dispute_won:'حسم نزاع دفع لصالح المنصة'};
const instructions={
  split_refund:'اختر مبلغ الدفعة الأولى بأصغر وحدة نقدية. يُسترد الباقي في الدفعة الثانية، ويُعاد كل إشعار مرة.',
  excess_refund:'بعد استرداد كامل المحصل سيحاول المختبر استرداد وحدة نقدية صغرى إضافية.',
  early_refund:'سيصل الاسترداد أولًا، ثم التحصيل ثم نسخة من إشعار الاسترداد السابق. يبقى الاسترداد للمراجعة.',
  double_capture:'سيصل إشعار تحصيل ثانٍ بمعرّف مختلف. يُحسب التحصيل الأول فقط.',
  currency_mismatch:'سيرسل المختبر مبلغ الفاتورة الرقمي بعملة مختلفة دون أي تحويل عملات.',
  dispute:'سيصل إشعار نزاع بعد التحصيل مع إعادة الإشعار. يبقى السجل للمراجعة دون خصم أو رد تلقائي.',
  dispute_won:'سيصل تحصيل ثم نزاع ثم حسم لصالح المنصة مع إعادة الإشعار. لا يتغير الرصيد أو الاشتراك.'
};
const invoiceStates={open:'مفتوحة',settled:'مسوّاة',void:'ملغاة'};
const results={paid:'نجاح تجريبي',failed:'تعثر تجريبي',pending:'بانتظار المطابقة',refunded:'استرداد تجريبي كامل',partial_refund:'استرداد تجريبي جزئي',disputed:'نزاع تجريبي مفتوح'};
const decisions={refund_failed:'لم يُخصم الاسترداد المتعثر',applied:'احتُسب في التجربة',duplicate:'مكرر',late:'متأخر',mismatch:'غير مطابق',unmatched_refund:'استرداد غير مطابق',unmatched_dispute:'نزاع غير مطابق',already_captured:'سبق احتسابه'};
const kinds={refund_failed:'فشل استرداد',failed:'تعثر',capture:'تحصيل',refund:'استرداد',dispute:'نزاع',dispute_won:'حسم نزاع'};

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
  const format=selectField('صيغة الكشف التجريبي',[['mt940','MT940'],['camt053','camt.053'],['csv','CSV']],'mt940');
  const account=field('مرجع الحساب في الكشف','text','',{maxlength:64});
  const file=h('input',{type:'file','aria-label':'ملف كشف اصطناعي',style:'max-width:100%'});
  const targets=h('textarea',{rows:3,dir:'ltr','aria-label':'أرقام التجارب والمراجع والرسوم',placeholder:'1,REF1,20',maxlength:5000});
  const output=h('div',{role:'status'});
  const reasons={exact_match:'مطابقة تامة',duplicate_reference:'مرجع مكرر',currency_mismatch:'اختلاف العملة',
    amount_mismatch:'اختلاف المبلغ',bank_reference_not_found:'لم يوجد المرجع للحساب',noncredit_or_pending:'حركة معلقة أو مدينة',
    reversal_or_batch:'حركة معكوسة أو مجمعة',noncredit_or_reversal:'حركة مدينة أو معكوسة'};
  const group=h('fieldset',{class:'access-form',style:'min-width:0;max-width:100%'},format.node,account.node,file,
    h('p',{},'اكتب سطرًا لكل فاتورة، بالترتيب رقم التجربة ثم المرجع البنكي ثم الرسوم بأصغر وحدة، وافصل بينها بفواصل.'),targets);
  const delimiter=selectField('فاصل أعمدة الكشف',[[',','فاصلة'],[';','فاصلة منقوطة'],['،','فاصلة عربية'],['\t','جدولة']],',');
  const decimal=selectField('الفاصل العشري للكشف',[['.','نقطة'],[',','فاصلة'],['٫','فاصل عربي'] ],'.');
  const headers=selectField('عناوين أعمدة الكشف',[['en','إنجليزية'],['ar','عربية']],'en');
  const dates=selectField('ترتيب تاريخ الكشف',[['iso','2026-12-31'],['dmy','31/12/2026'],['mdy','12/31/2026']],'iso');
  const settings=h('details',{},h('summary',{},'إعداد قراءة CSV'),headers.node,delimiter.node,decimal.node,dates.node,
    h('p',{},'التاريخ، الحساب، العملة، المرجع، المبلغ، الرصيد، الحالة. اختر فاصلًا عشريًا مختلفًا عن فاصل الأعمدة. لا تستخدم فواصل الآلاف.'));
  group.append(settings);
  settings.hidden=true;
  format.input.addEventListener('change',()=>{settings.hidden=format.input.value!=='csv';});
  function profile(){
    if(format.input.value!=='csv')return undefined;
    const options={headers:headers.input.value,delimiter:delimiter.input.value,decimal:decimal.input.value,date_format:dates.input.value};
    if(options.delimiter===options.decimal)throw Error();
    if(options.headers==='en'&&options.delimiter===','&&options.decimal==='.'&&options.date_format==='iso')return undefined;
    return options;
  }
  const register=url+'/bank-register',log=h('div'),notice=h('p',{role:'status'});
  const reasonLabels={wrong_statement:'كشف غير صحيح',fee_correction:'تصحيح الرسوم',duplicate_review:'مراجعة التكرار'};
  const reload=button('عرض سجل المطابقة وتحديثه',()=>readLog());
  const controls=h('fieldset',{style:'min-width:0'},reload,log);
  let busy=false,version=null;
  async function readLog(before=null){
    if(busy)return;
    controls.disabled=busy=true;
    try{
      const page=await api(register+(before?'?before='+before:''));
      if(!before){
        version=page.items[0]?.revision||0;
        log.replaceChildren();
        if(!page.items.length)log.append(h('p',{},'لا توجد مطابقة محفوظة.'));
      }
      log.querySelector('[data-older]')?.remove();
      for(const item of page.items){
        const title=item.reversed_revision?'عكس المطابقة '+item.reversed_revision+' · '+reasonLabels[item.reason]:
          (item.active?'مطابقة نشطة':'مطابقة معكوسة');
        const card=h('section',{},h('h4',{},'القيد '+item.revision+' · '+title),
          h('p',{},item.created_at),...item.items.map(row=>h('p',{},'تجربة '+row.trial_revision+
            ' · صافي '+row.payout_minor+' · رسوم '+row.fee_minor+' · '+row.currency+' بأصغر وحدة')));
        for(const journal of item.journals||[])card.append(journalView(journal));
        if(item.active){
          const reason=selectField('سبب عكس المطابقة '+item.revision,Object.entries(reasonLabels),'wrong_statement');
          let key=newRequestKey();
          reason.input.addEventListener('change',()=>{key=newRequestKey();});
          card.append(reason.node,button('عكس المطابقة رقم '+item.revision,async()=>{
            if(!confirm('تسجيل عكس تجريبي وتحرير المراجع والفواتير المحجوزة في هذه المطابقة؟'))return;
            await postEntry('/reverse',{request_key:key,revision:version,reversed_revision:item.revision,reason:reason.input.value});
          },'btn secondary'));
        }
        log.append(card);
      }
      if(page.next_before){
        const older=button('قيود أقدم',()=>readLog(page.next_before));
        older.dataset.older='';log.append(older);
      }
    }catch(e){version=null;if(!denied(e))notice.textContent='تعذر تحديث سجل المطابقة.';}
    finally{controls.disabled=busy=false;}
  }
  async function postEntry(action,body){
    if(busy||body.revision===null)return;
    group.disabled=controls.disabled=busy=true;
    try{
      const result=await api(register+action,body);
      output.replaceChildren();
      notice.textContent=(result.replayed?'سبق تسجيل القيد ':'تم تسجيل القيد ')+result.item.revision+' دون أثر مالي.';
    }catch(e){
      if(denied(e))return;
      if(e.status!==409){notice.textContent='تعذر تأكيد الحفظ. أعد المحاولة بالمدخلات نفسها.';return;}
      output.replaceChildren();
      notice.textContent='تغير السجل أو سبق حجز الفاتورة أو المرجع. راجع القيود قبل إعادة المعاينة.';
    }finally{group.disabled=controls.disabled=busy=false;}
    await readLog();
  }
  const expected=h('textarea',{rows:3,dir:'ltr','aria-label':'التجارب وتواريخ القيد والرسوم',placeholder:'1,2026-12-02,20',maxlength:500});
  const days=field('أقصى فرق بالأيام','number',0,{min:0,max:31,step:1,required:true});
  const size=selectField('تجميع الحركات',[['1','حركة واحدة لكل تجربة'],['2','السماح بالتجزئة أو التجميع حتى حركتين']],'1');
  const propose=button('اقتراح مراجع من الكشف',async()=>{
    if(busy)return;
    const selected=file.files[0];
    if(format.input.value!=='csv'||!account.input.value.trim()||!selected?.size||selected.size>262144){
      output.textContent='اختر صيغة CSV وملفًا اصطناعيًا حتى 256 كيلوبايت وأدخل الحساب.';return;
    }
    if(!days.input.reportValidity())return;
    group.disabled=true;
    output.textContent='جارٍ حساب البدائل…';
    try{
      const items=expected.value.trim().split(/\r?\n/).map(line=>{
        const parts=line.split(/[,،]/).map(x=>x.trim());
        if(parts.length!==3||!/^\d+$/.test(parts[0])||!/^\d+$/.test(parts[2]))throw Error();
        return {revision:Number(parts[0]),booked_on:parts[1],fee_minor:Number(parts[2])};
      });
      const body={items,profile:profile(),days:Number(days.input.value),max_group:Number(size.input.value),account:account.input.value.trim(),
        content:new TextDecoder('utf-8',{fatal:true}).decode(await selected.arrayBuffer())};
      const answer=await api(url+'/bank-candidates',body);
      output.replaceChildren(h('strong',{},'بدائل للمراجعة فقط · '+answer.total+' · حركات مستبعدة '+answer.excluded_rows));
      if(answer.truncated)output.append(h('p',{},'عُرض أول 50 بديلًا. ضيّق نطاق الأيام أو قلّل التجارب.'));
      if(answer.unmatched.length)output.append(h('p',{},'بلا بديل للتجارب '+answer.unmatched.join('، ')));
      for(const option of answer.items){
        const card=h('article',{style:'overflow-wrap:anywhere'},
          h('p',{},'تجارب '+option.revisions.join('، ')+' · '+option.total+' '+option.currency),
          h('p',{},'مراجع مقترحة '+option.entries.map(e=>e.reference).join('، ')));
        if(option.ambiguous)card.append(h('p',{},'بدائل متداخلة. لا تختَر تلقائيًا.'));
        if(option.flagged)card.append(h('p',{},'تجربة تتطلب مراجعة سابقة.'));
        if(!option.flagged&&!option.ambiguous&&option.entries.length===1&&option.revisions.length===1){
          const rev=option.revisions[0],fee=items.find(i=>i.revision===rev).fee_minor;
          card.append(button('نقل المرجع إلى المعاينة',()=>{
            if(targets.value.trim()&&!confirm('استبدال أسطر المعاينة بهذا المرجع فقط؟'))return;
            targets.value=[rev,option.entries[0].reference,fee].join(',');
            output.textContent='راجع السطر ثم اضغط معاينة المطابقة البنكية. لم تُحفظ أي مطابقة.';
            targets.focus();
          }));
        }
        output.append(card);
      }
    }catch(e){
      if(!denied(e))output.textContent='تعذّر اقتراح المراجع. راجع توازن الكشف والحساب وتواريخ القيد وحدود التجارب.';
    }finally{group.disabled=false;}
  });
  group.append(h('details',{},h('summary',{},'اقتراح المراجع من CSV'),
    h('p',{},'حتى 8 تجارب و200 حركة منها 20 دائنة مؤهلة. اكتب رقم التجربة وتاريخ القيد المتوقع والرسوم بأصغر وحدة لكل سطر.'),
    h('p',{},'تُستبعد المراجع المكررة والحركات غير المقيدة. التجميع للمراجعة فقط ولا يحجز مرجعًا.'),
    expected,days.node,size.node,propose));
  const run=button('معاينة المطابقة البنكية',async()=>{
    if(busy)return;
    notice.textContent='';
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
      const statement={profile:profile(),format:format.input.value,account:account.input.value.trim(),items,content};
      const result=await api(url+'/bank-preview',statement);
      output.replaceChildren(h('strong',{},result.complete?'تطابقت كل التجارب المختارة دون أثر مالي':'تلزم مراجعة النتائج'),
        ...result.items.map(item=>h('p',{},'التجربة '+item.revision+' · '+(reasons[item.reason]||'غير مطابقة')+
          (item.review_required?' · مراجعة مطلوبة':''))));
      if(result.complete){
        await readLog();
        const request={revision:version,request_key:newRequestKey(),statement};
        if(version!==null)output.append(button('حفظ المطابقة التجريبية',async()=>{
          if(confirm('حجز المراجع والفواتير في مختبر الدفع فقط؟'))await postEntry('',request);
        }));
      }
    }catch(e){
      if(!denied(e))output.textContent='تعذرت المقارنة. تحقق من الصيغة وتوازن الكشف واختر تجربة واحدة لكل فاتورة بصافي موجب.';
    }finally{group.disabled=false;}
  });
  group.append(run);
  group.addEventListener('input',()=>output.replaceChildren());
  return h('details',{},h('summary',{},'استيراد كشف تجريبي ومطابقته'),
    h('p',{},'ملف UTF-8 اصطناعي فقط. يفحصه خادم المساحة دون حفظ الملف أو إرسال محتواه إلى مزود خارجي. الحد 50 فاتورة.'),
    h('p',{},'أعمدة CSV بالترتيب أو بأسماء مطابقة مع فاصلة بين الحقول'),
    h('code',{dir:'ltr',style:'overflow-wrap:anywhere'},'date,account,currency,reference,amount,balance,status'),
    h('p',{},'التاريخ مثل 2026-12-01 والمبلغ عشري والرصيد بعد الحركة. الحالات BOOK للمقيدة وPDNG للمعلقة وRVSL للمعكوسة.'),
    group,output,notice,controls);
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
