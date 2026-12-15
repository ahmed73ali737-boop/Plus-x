import {api,button,field,h,newRequestKey,selectField} from './ui.mjs';

const modes={exclusive:'غير شامل للضريبة',inclusive:'شامل للضريبة',exempt:'معفى'};
const rounding={half_up:'إلى الأقرب مع رفع النصف',down:'حذف الكسر'};
function choice(label,options){
  const control=selectField(label,[['','اختر'],...Object.entries(options)],'');
  control.input.required=true;
  return control;
}

function snapshot(row){
  const v=row.inputs;
  const money=n=>{
    const digits=String(n).padStart(row.minor_unit_exponent+1,'0'), k=digits.length-row.minor_unit_exponent;
    return digits.slice(0,k)+(row.minor_unit_exponent?'.'+digits.slice(k):'')+' '+v.currency;
  };
  return h('article',{},h('h3',{},'مسودة رقم '+row.revision+' · '+v.jurisdiction),
    row.invoice?h('p',{style:'overflow-wrap:anywhere'},'الفاتورة '+row.invoice.id+' · '+row.invoice.plan_code+' · إصدار '+row.invoice.plan_version):null,
    h('p',{},'سريان مقترح '+v.effective_on+' · '+modes[v.mode]+' · '+v.rate_bps/100+'% · '+rounding[v.rounding]),
    h('p',{},'المبلغ المدخل '+money(v.amount_minor)+(v.exemption_ref?' · مرجع الإعفاء '+v.exemption_ref:'')),
    h('strong',{},'الصافي '+money(row.net_minor)+' · الضريبة '+money(row.tax_minor)+' · الإجمالي '+money(row.gross_minor)),
    h('p',{},'حُفظت في '+row.created_at));
}

export async function taxDraftPanel(main,base,data){
  const url=base+'/service-settings/tax-drafts';
  const status=h('p',{'aria-live':'polite'}),history=h('div',{});
  const jurisdiction=field('رمز الولاية الضريبية','text','',{required:true,placeholder:'SA أو US-CA',maxlength:11,pattern:'[A-Z]{2}(-[A-Z0-9]{1,8})?'});
  const effective=field('تاريخ السريان المقترح','date','',{required:true});
  const currency=choice('عملة المحاكاة',Object.fromEntries(data.currencies.map(c=>[c,c])));
  const amount=field('المبلغ بأصغر وحدة نقدية','number','',{required:true,min:0,step:1,max:Number.MAX_SAFE_INTEGER});
  const mode=choice('معاملة الضريبة',modes),round=choice('تقريب الضريبة',rounding);
  const rate=field('النسبة بنقاط الأساس','number','',{min:0,max:10000,step:1,required:true});
  const ref=field('مرجع الإعفاء','text','',{pattern:'[A-Za-z0-9_\\-]{1,48}',maxlength:48});
  function toggle(){
    const exempt=mode.input.value==='exempt';
    ref.node.hidden=!exempt;ref.input.disabled=!exempt;ref.input.required=exempt;
    rate.input.disabled=exempt;rate.node.hidden=exempt;
  }
  toggle();mode.input.addEventListener('change',toggle);
  const source=selectField('مصدر مبلغ المحاكاة',[['','مبلغ يدوي']],'');
  const invoices=new Map();
  const fetchInvoices=button('جلب فواتير الاشتراك',async()=>{
    const result=await api(base+'/billing');
    for(const item of result.invoices){
      if(invoices.has(item.id))continue;
      invoices.set(item.id,item);
      source.input.append(h('option',{value:item.id},item.plan_code+' · '+item.period_start.slice(0,10)+' · '+item.id));
    }
    status.textContent=invoices.size?'اختر فاتورة لنسخ مبلغها وعملتها.':'لا توجد فواتير لهذه المساحة.';
  });
  source.input.addEventListener('change',()=>{
    const item=invoices.get(source.input.value);
    amount.input.disabled=currency.input.disabled=Boolean(item);
    if(item){
      amount.input.value=String(item.amount_minor);
      currency.input.value=item.currency;
    }
  });
  const save=h('button',{type:'submit',class:'btn'},'حساب وحفظ مسودة');
  const controls=h('fieldset',{class:'access-form',style:'min-width:0;max-width:100%'},jurisdiction.node,effective.node,fetchInvoices,source.node,currency.node,
    amount.node,mode.node,rate.node,ref.node,round.node,save);
  const form=h('form',{},controls);
  let revision=null,key=newRequestKey(),busy=false;
  const refresh=button('تحديث سجل المحاكاة',()=>load());
  const section=h('section',{},h('h2',{},'محاكاة ضريبة الفاتورة'),
    h('p',{},'تجربة لبند واحد، لا تعتمد سياسة ولا تصدر فاتورة أو تغير الرصيد. أدخل المبلغ بعد الخصم. كل 100 نقطة أساس تعادل 1%.'),
    h('p',{},'استخدم رمز البلد بحرفين كبيرين ويمكن إضافة رمز المنطقة. أدخل رمزًا مرجعيًا للإعفاء دون بيانات شخصية.'),
    ...(data.writable?[form]:[]),status,refresh,history);
  main.append(section);
  function lock(value){
    busy=value;
    controls.disabled=value||revision===null||!data.writable;
    refresh.disabled=value;
  }
  async function load(before=null){
    if(busy)return;
    lock(true);status.textContent='جارٍ تحميل المسودات…';
    try{
      const page=await api(url+(before?'?before='+before:''));
      if(!before){
        revision=page.items[0]?.revision??0;
        history.replaceChildren();
      }
      history.querySelector('button')?.remove();
      history.append(...page.items.map(snapshot));
      if(page.next_before)history.append(button('عرض مسودات أقدم',()=>load(page.next_before)));
      status.textContent=page.items.length?'المبالغ المعروضة تقديرية.':'لا توجد مسودات محفوظة.';
    }catch{
      status.textContent='تعذر تحميل السجل. أعد المحاولة.';
      if(!before)revision=null;
    }finally{lock(false);}
  }
  form.addEventListener('input',()=>{key=newRequestKey();});
  form.addEventListener('submit',async event=>{
    event.preventDefault();
    if(busy||revision===null||!data.writable||!form.reportValidity())return;
    const exempt=mode.input.value==='exempt';
    const inputs={jurisdiction:jurisdiction.input.value,effective_on:effective.input.value,
      currency:currency.input.value,amount_minor:Number(amount.input.value),mode:mode.input.value,
      rate_bps:exempt?0:Number(rate.input.value),rounding:round.input.value,
      exemption_ref:exempt?ref.input.value:null};
    lock(true);status.textContent='جارٍ الحفظ…';
    try{
      const result=await api(url,{inputs,revision,request_key:key,invoice_id:source.input.value||null});
      key=newRequestKey();lock(false);
      await load();
      status.textContent='تم حفظ المسودة رقم '+result.item.revision+'. '+status.textContent;
    }catch(error){
      if(error.status===409){
        revision=null;key=newRequestKey();
        status.textContent='تغير السجل أو تعذرت مطابقة الفاتورة. حدّث السجل وراجع القيم قبل الحفظ.';
      }else status.textContent=error.status>=400&&error.status<500?'تعذر قبول المسودة. تحقق من البيانات والصلاحيات.':'نتيجة الحفظ غير مؤكدة. أعد المحاولة دون تغيير البيانات.';
    }finally{lock(false);}
  });
  await load();
}
