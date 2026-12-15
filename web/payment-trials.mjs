import {api,button,field,h,newRequestKey,selectField} from './ui.mjs';

const scenarios={paid:'نجاح وتكرار الإشعار',failed:'تعثر الدفع',retry:'تعثر ثم نجاح',reordered:'وصول الإشعارات بترتيب مختلف',refund:'استرداد بعد النجاح',mismatch:'اختلاف المبلغ'};
const results={paid:'نجاح تجريبي',failed:'تعثر تجريبي',pending:'بانتظار المطابقة',refunded:'استرداد تجريبي كامل',partial_refund:'استرداد تجريبي جزئي'};
const decisions={applied:'احتُسب في التجربة',duplicate:'مكرر',late:'متأخر',mismatch:'غير مطابق',unmatched_refund:'استرداد غير مطابق',already_captured:'سبق احتسابه'};
const kinds={failed:'تعثر',capture:'تحصيل',refund:'استرداد'};

function receipt(item,price){
  const amount=n=>price({amount_minor:n,currency:item.inputs.currency,minor_unit_exponent:item.minor_unit_exponent});
  return h('article',{style:'overflow-wrap:anywhere'},
    h('h3',{},'تجربة رقم '+item.revision+' · '+results[item.outcome]),
    h('p',{},scenarios[item.inputs.scenario]+' · '+item.plan_code+' · إصدار '+item.plan_version),
    h('p',{},'مرجع الفاتورة '+item.inputs.invoice_id),
    h('p',{},'وقت التجربة '+item.created_at),
    h('strong',{},'المحصل '+amount(item.captured_minor)+' · المسترد '+amount(item.refunded_minor)+' · الصافي '+amount(item.net_minor)),
    item.review_required?h('p',{},'تتطلب التجربة مراجعة المبلغ قبل المطابقة.'):null,
    h('details',{},h('summary',{},'تفاصيل أحداث التجربة'),
      h('p',{},'مرجع التجربة '+item.checkout_id),
      h('ol',{},item.events.map(event=>h('li',{},kinds[event.kind]+' · تسلسل '+event.sequence+' · '+amount(event.amount_minor)+' · '+decisions[event.decision])))));
}

export function paymentTrials(main,base,invoices,price){
  const url=base+'/payment-trials',eligible=invoices.filter(i=>i.status==='open'&&i.amount_minor>0);
  const panel=h('details',{class:'access-form','aria-label':'مختبر الدفع'},h('summary',{},'تجربة الدفع والاسترداد'),
    h('p',{},'محاكاة محلية لا ترسل بيانات أو أموالًا ولا تغيّر الفاتورة أو الاشتراك. لا تدخل بيانات بطاقة.'));
  const status=h('p',{'aria-live':'polite'}),history=h('div',{});
  const invoice=selectField('فاتورة التجربة',eligible.map(i=>[i.id,price(i)+' · '+i.id]),eligible[0]?.id);
  const scenario=selectField('سيناريو التجربة',Object.entries(scenarios),'paid');
  const refund=field('مبلغ الاسترداد بأصغر وحدة نقدية','number','',{step:1,min:1,required:true});
  const run=h('button',{class:'btn',type:'submit'},'تشغيل تجربة معزولة');
  const box=h('fieldset',{class:'access-form',style:'min-width:0;max-width:100%'},invoice.node,scenario.node,refund.node,run);
  const form=h('form',{},box);
  const chosen=()=>eligible.find(i=>i.id===invoice.input.value);
  let key=newRequestKey(),busy=false,loaded=false;
  function adjust(){
    refund.node.hidden=refund.input.disabled=scenario.input.value!=='refund';
    refund.input.max=String(chosen()?.amount_minor||0);
  }
  adjust();
  form.addEventListener('input',()=>{key=newRequestKey();adjust();});
  form.addEventListener('change',adjust);
  const refresh=button('تحديث سجل التجارب',()=>load());
  function lock(value){
    busy=value;
    box.disabled=value||!loaded;
    refresh.disabled=value;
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
      const page=await api(url+(before?'?before='+before:''));
      if(!before)history.replaceChildren();
      history.querySelector('button')?.remove();
      history.append(...page.items.map(item=>receipt(item,price)));
      if(page.next_before)history.append(button('تجارب أقدم',()=>load(page.next_before)));
      loaded=true;
      status.textContent=notice||(page.items.length?'أحدث التجارب أولًا.':'لا توجد تجارب مسجلة.');
    }catch(e){
      if(!denied(e))status.textContent=notice+' تعذر تحديث السجل. أعد تحميله.';
    }finally{lock(false);}
  }
  form.addEventListener('submit',async event=>{
    event.preventDefault();
    const i=chosen();
    if(!i||busy||!loaded||!form.reportValidity())return;
    const body={invoice_id:i.id,currency:i.currency,amount_minor:i.amount_minor,request_key:key,
      scenario:scenario.input.value,refund_minor:refund.input.disabled?0:Number(refund.input.value)};
    lock(true);status.textContent='جارٍ تشغيل المحاكاة…';
    try{
      const result=await api(url,body);
      key=newRequestKey();lock(false);
      await load(null,result.replayed?'استُعيدت التجربة السابقة دون تكرار.':'حُفظت التجربة دون أثر مالي.');
    }catch(e){
      if(!denied(e))status.textContent=e.status===409?'تعذرت مطابقة الفاتورة أو الطلب. حدّث صفحة الاشتراك.':
        e.status>=400&&e.status<500?'راجع المبلغ والبيانات.':'النتيجة غير مؤكدة. أعد المحاولة دون تغيير البيانات.';
    }finally{lock(false);}
  });
  box.disabled=true;
  panel.append(eligible.length?form:h('p',{},'تتطلب تجربة جديدة فاتورة مفتوحة بمبلغ موجب.'),status,refresh,history);
  panel.addEventListener('toggle',()=>{if(panel.open&&!loaded)load();});
  main.append(panel);
}
