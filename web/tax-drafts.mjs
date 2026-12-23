import {scopeLabel} from './tenant-decisions.mjs';
import {journalView,creditBook} from './trial-journals.mjs';
import {api,button,download,field,h,newRequestKey,selectField} from './ui.mjs';

const reasons={input_error:'تصحيح إدخال',rate_review:'مراجعة النسبة',exemption_review:'مراجعة الإعفاء',rounding_review:'مراجعة التقريب'};
const names={credit_parts:'دفعات الإشعار الدائن',treatments:"ضرائب البنود",line_amounts:"توزيع البنود",jurisdiction:'الولاية',effective_on:'تاريخ السريان',currency:'العملة',amount_minor:'المبلغ',mode:'المعاملة',
  rate_bps:'النسبة',rounding:'التقريب',exemption_ref:'مرجع الإعفاء'};
const modes={exclusive:'غير شامل للضريبة',inclusive:'شامل للضريبة',exempt:'معفى'};
const rounding={half_up:'إلى الأقرب مع رفع النصف',down:'حذف الكسر'};
function choice(label,options){
  const control=selectField(label,[['','اختر'],...Object.entries(options)],'');
  control.input.required=true;
  return control;
}

function numbers(text){
  return text.replace(/[٠-٩]/g,d=>String(d.charCodeAt(0)-1632))
    .replace(/[۰-۹]/g,d=>String(d.charCodeAt(0)-1776));
}

function movementView(period,money){
  const amounts=({net_minor,tax_minor,gross_minor})=>[net_minor,tax_minor,gross_minor].map((amount,i)=>
    h('span',{},['الصافي ',' · الضريبة ',' · الإجمالي '][i],h('bdi',{dir:'ltr'},money(amount))));
  const stages=({opening,issued,reversed,closing})=>[opening,issued,reversed,closing].map((values,i)=>
    h('p',{},h('strong',{},['الافتتاحي','الإشعارات المخصومة','العكس المضاف','الختامي'][i]),' · ',amounts(values)));
  return h('section',{class:'card mini'},h('h4',{},'حركة المسودة بعد '+period.opening_sequence+' حتى '+period.through_sequence),
    h('p',{},'عدد الحركات '+period.movement_count+' · الختامي يساوي الافتتاحي ناقص الإشعارات زائد العكس.'),
    ...stages(period.totals),...period.lines.map(line=>h('details',{},h('summary',{},'حركة البند '+line.line),...stages(line))));
}

function reviewCopy(url,row,money){
  const revision=row.revision;
  const opening=field('الرصيد بعد الحركة في المسودة '+revision,'text','',{inputmode:'numeric',maxlength:3,placeholder:'دون مقارنة'});
  const sequence=field('حتى الحركة في المسودة '+revision,'text','',{inputmode:'numeric',maxlength:3,placeholder:'الأحدث'});
  const standalone=!row.correction&&!row.credit_schedule;
  const source=field('ملف المقارنة للمسودة '+revision,'file','',{accept:'.json',style:'max-width:100%;min-width:0'});
  const result=h('div',{'aria-live':'polite'});
  const controls=h('fieldset',{class:'access-form',style:'min-width:0;max-width:100%'},
    h('legend',{},'نسخة محاكاة دون أثر مالي'),
    standalone?[opening.node,sequence.node,
      h('p',{},'للمقارنة أدخل رقم حركة البداية. يشمل الفرق ما بعدها حتى النهاية. الصفر يعني الرصيد الأصلي. اترك البداية فارغة لنسخة المراجعة العادية.'),h('p',{},'اترك الرقم فارغًا لأحدث حركة، أو أدخل صفرًا للمسودة قبل الإشعارات.')]:null,
    button('تنزيل نسخة المسودة '+revision,()=>prepare(false)),
    h('p',{},'للمقارنة اختر نفس رقم الحركة وملف JSON السابق. يبقى الملف على جهازك.'),
    source.node,button('مقارنة ملف المسودة '+revision,()=>prepare(true)));
  controls.addEventListener('input',()=>result.replaceChildren());
  async function prepare(compare){
    const value=numbers(sequence.input.value.trim());
    const start=numbers(opening.input.value.trim());
    if([value,start].some(v=>v&&(!/^\d{1,3}$/.test(v)||Number(v)>200))){
      result.textContent='أدخل رقمًا من صفر إلى ٢٠٠.';return;
    }
    if(start&&value&&Number(start)>Number(value)){
      result.textContent='حركة البداية تتجاوز حركة النهاية.';return;
    }
    const file=source.input.files[0];
    if(compare&&!file){result.textContent='اختر ملف المراجعة أولًا.';return;}
    controls.disabled=true;
    result.textContent='جارٍ تجهيز نسخة المراجعة…';
    try{
      const body={through_sequence:value?Number(value):null};
      if(start)body.opening_sequence=Number(start);
      const response=await api(url+'/'+revision+'/review',body);
      const {document:content,through_sequence:cut,latest_sequence:latest,sha256}=response;
      const {balance,window:period}=JSON.parse(content);
      if(start&&!period)throw new Error('window unavailable');
      const bytes=new TextEncoder().encode(content);
      let note='طُلب تنزيل النسخة.';
      if(compare){
        let match=false;
        if(file.size===bytes.length){
          const original=new Uint8Array(await file.arrayBuffer());
          match=bytes.every((b,i)=>original[i]===b);
        }
        note=match?'الملف مطابق تمامًا للنسخة المحددة.':'الملف مختلف. راجع المسودة ورقم الحركة.';
      }
      if(!controls.isConnected)return;
      const range=period?'window-'+period.opening_sequence+'-':'';
      if(!compare)download('tax-draft-'+revision+'-'+range+cut+'.json',bytes);
      result.replaceChildren(h('p',{},note),
        ...(period?[movementView(period,money)]:[]),
        ...(balance?[h('p',{},'حتى الحركة '+cut+' من '+latest+' · المتبقي '+money(balance.remaining_gross_minor)+' · الضريبة المتبقية '+money(balance.remaining_tax_minor))]:[]),
        h('p',{},'SHA-256 ',h('bdi',{dir:'ltr'},sha256)));
    }catch(e){
      result.textContent=e.status===409?'تعذّر مطابقة السجل. راجع رقم الحركة وحالة المساحة.':'تعذّر تجهيز النسخة أو قراءة الملف.';
    }finally{controls.disabled=false;}
  }
  return h('details',{},h('summary',{},'مراجعة ملف المسودة '+revision),controls,result);
}

function snapshot(row,correct,url){
  const v=row.inputs;
  const money=n=>{
    const digits=String(n).replace(/^-/,'').padStart(row.minor_unit_exponent+1,'0'), k=digits.length-row.minor_unit_exponent;
    return (n<0?'-':'')+digits.slice(0,k)+(row.minor_unit_exponent?'.'+digits.slice(k):'')+' '+v.currency;
  };
  const comparison=row.correction;
  function summary(values){
    return ['net_minor','tax_minor','gross_minor'].map((key,index)=>
      h('span',{},['الصافي ',' · الضريبة ',' · الإجمالي '][index],h('bdi',{dir:'ltr'},money(values[key]))));
  }
  return h('article',{style:'overflow-wrap:anywhere'},h('h3',{},(row.revision?'مسودة رقم '+row.revision:'معاينة غير محفوظة')+' · '+v.jurisdiction),
    row.invoice?h('p',{style:'overflow-wrap:anywhere'},'الفاتورة '+row.invoice.id+' · '+row.invoice.plan_code+' · إصدار '+row.invoice.plan_version):null,
    row.policy?h('p',{},row.draft_number+' · إصدار ضوابط المسودة '+row.policy.revision+scopeLabel(row.policy.values)):null,
    h('p',{},'سريان مقترح '+v.effective_on+' · '+modes[v.mode]+' · '+(v.treatments?'ضريبة حسب البند':v.rate_bps/100+'%')+' · '+rounding[v.rounding]),
    h('p',{},'المبلغ المدخل '+money(v.amount_minor)+(v.exemption_ref?' · مرجع الإعفاء '+v.exemption_ref:'')),
    h('strong',{},'الصافي '+money(row.net_minor)+' · الضريبة '+money(row.tax_minor)+' · الإجمالي '+money(row.gross_minor)),
    row.draft_number&&!row.policy?h('p',{},'مرجع المحاكاة '+row.draft_number):null,
    row.lines?h('details',{},h('summary',{},'تفصيل البنود · أثر التقريب '+money(row.rounding_delta_minor)),
      ...row.lines.map((line,i)=>h('p',{},'بند '+(i+1)+' · ',summary(line),v.treatments?' · '+(v.treatments[i].exemption_ref?'إعفاء '+v.treatments[i].exemption_ref:v.treatments[i].rate_bps/100+'%'):''))):null,
    row.treatment_totals?h('details',{},h('summary',{},'المجاميع حسب المعاملة الضريبية'),
      ...row.treatment_totals.map(group=>h('p',{},group.exemption_ref?'إعفاء '+group.exemption_ref:group.rate_bps/100+'%',
        ' · عدد البنود '+group.line_count+' · ',summary(group),' · أثر التقريب '+money(group.rounding_delta_minor)))):null,
    row.credit_schedule?.credited?h('p',{},'إجمالي الدفعات الدائنة · ',summary(row.credit_schedule.credited)):null,
    row.credit_schedule?.remaining_lines?h('details',{},h('summary',{},'الأرصدة المتبقية لكل بند'),
      ...row.credit_schedule.remaining_lines.map(item=>h('p',{},'رصيد البند '+item.line+' · ',summary(item)))):null,
    journalView(row.journal),
    url&&!row.credit_schedule&&!comparison&&row.gross_minor>0?creditBook(url,row,Boolean(correct),money):null,
    row.credit_schedule?h('details',{},h('summary',{},'معاينة الدفعات الدائنة · المتبقي '+money(row.credit_schedule.remaining_gross_minor)),
      ...row.credit_schedule.items.map((part,i)=>h('p',{},'دفعة '+(i+1)+' · بند '+part.line+' · ',summary(part),
        ' · المتبقي للبند '+money(part.line_remaining_minor))),
      h('p',{},'الضريبة المتبقية '+money(row.credit_schedule.remaining_tax_minor))):null,
    row.credit_note_preview?h('p',{},'معاينة إشعار دائن '+row.credit_note_preview.number+' · '+money(row.credit_note_preview.gross_minor)+' دون ترحيل'):null,
    comparison?h('div',{},
      h('p',{},'تصحيح للمسودة رقم '+comparison.source_revision+' · '+reasons[comparison.reason_code]),
      h('p',{},'تغيّر '+comparison.changed_fields.map(k=>names[k]).join('، ')),
      h('p',{},'قبل التصحيح · ',summary(comparison.original)),
      h('p',{},'الفرق التقديري · ',summary(comparison.delta))):null,
    row.created_at?h('p',{},'حُفظت في '+row.created_at):h('p',{},'المراجع المعروضة مقترحة ولا تُحجز قبل الحفظ.'),
    url&&correct?reviewCopy(url,row,money):null,
    correct?button('تصحيح المسودة رقم '+row.revision,()=>correct(row)):null);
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
  const treatments=field('نقاط أساس لكل بند أو مرجع إعفاء مسبوق بعلامة #','text','',{maxlength:5100,placeholder:'500,1500,#EX1'});
  const credits=field('دفعات دائنة اختيارية لكل بند','text','',{maxlength:2200,placeholder:'1:100,1:50,2:200',dir:'ltr'});
  const parts=field('مبالغ البنود الاختيارية بأصغر وحدة مفصولة بفواصل','text','',{maxlength:1800});
  const reason=choice('سبب التصحيح',reasons);
  const sourceNote=h('p',{});
  const correctionPanel=h('div',{hidden:true},sourceNote,reason.node,
    button('إلغاء التصحيح',()=>finishCorrection()));
  reason.input.disabled=true;
  let origin=null;
  function finishCorrection(){
    if(!origin)return;
    origin=null;key=newRequestKey();invalidate();
    correctionPanel.hidden=true;reason.input.disabled=true;reason.input.value='';
    source.input.disabled=currency.input.disabled=amount.input.disabled=false;
    form.reset();toggle();
    save.textContent='حساب وحفظ مسودة';
  }
  function startCorrection(row){
    if(busy||revision===null)return;
    origin=row;key=newRequestKey();invalidate();
    const v=row.inputs;
    if(row.invoice&&!invoices.has(row.invoice.id)){
      invoices.set(row.invoice.id,row.invoice);
      source.input.append(h('option',{value:row.invoice.id},row.invoice.plan_code+' · '+row.invoice.id));
    }
    source.input.value=row.invoice?.id||'';
    source.input.disabled=currency.input.disabled=true;
    amount.input.disabled=Boolean(row.invoice);
    jurisdiction.input.value=v.jurisdiction;effective.input.value=v.effective_on;
    currency.input.value=v.currency;amount.input.value=String(v.amount_minor);
    treatments.input.value=(v.treatments||[]).map(t=>t.exemption_ref?'#'+t.exemption_ref:t.rate_bps).join(',');
    credits.input.value=(v.credit_parts||[]).map(part=>part.line+':'+part.gross_minor).join(',');
    parts.input.value=(v.line_amounts||[]).join(',');
    mode.input.value=v.mode;round.input.value=v.rounding;
    rate.input.value=String(v.rate_bps);ref.input.value=v.exemption_ref||'';toggle();syncRate();
    correctionPanel.hidden=false;reason.input.disabled=false;reason.input.value='';
    sourceNote.textContent='تصحيح المسودة رقم '+row.revision+' في مسودة جديدة. تبقى النسخة الأصلية محفوظة.';
    save.textContent='حساب وحفظ التصحيح';
    reason.input.focus();
  }
  let digest=null;
  const previewPanel=h('div',{'aria-live':'polite'});
  function invalidate(){
    digest=null;
    previewPanel.replaceChildren();
  }
  const preview=h('button',{type:'submit',class:'btn secondary'},'معاينة دون حفظ');
  const save=h('button',{type:'submit',class:'btn'},'حساب وحفظ مسودة');
  const profileNote=h('p',{role:'status',style:'overflow-wrap:anywhere'});
  const applyPolicy=button('جلب ضوابط المسودة الحالية',async()=>{
    if(busy)return;
    lock(true);profileNote.textContent='جارٍ قراءة السياسة…';
    invalidate();key=newRequestKey();
    try{
      const page=await api(base+'/service-settings/policies/tax');
      const policy=page.items[0],v=policy?.values;
      if(!v){profileNote.textContent='لا توجد سياسة مفعّلة. راجع المدخلات يدويًا.';return;}
      if(v.treatments&&currency.input.disabled&&currency.input.value!==v.currency){
        profileNote.textContent='عملة الفاتورة أو التصحيح تختلف عن عملة السياسة '+v.currency+'. لم تتغير المدخلات.';return;
      }
      round.input.value=v.rounding;
      if(v.treatments){
        jurisdiction.input.value=v.jurisdiction;
        currency.input.value=v.currency;
      }
      profileNote.textContent='ضوابط الإصدار '+policy.revision+' · '+v.prefix+' · '+rounding[v.rounding]+scopeLabel(v)+
        (v.treatments?' · اختر تاريخًا ومعاملة من النطاق ثم عاين قبل الحفظ.':'');
    }catch{profileNote.textContent='تعذر تحميل ضوابط المسودة. أعد المحاولة.';}
    finally{lock(false);}
  },'btn secondary');
  const controls=h('fieldset',{class:'access-form',style:'min-width:0;max-width:100%'},correctionPanel,applyPolicy,profileNote,jurisdiction.node,effective.node,fetchInvoices,source.node,currency.node,
    amount.node,parts.node,treatments.node,mode.node,rate.node,ref.node,round.node,credits.node,
    h('p',{},'لكل دفعة اكتب رقم البند ثم نقطتين ثم الإجمالي بأصغر وحدة شاملة الضريبة. افصل الدفعات بفاصلة. تتوزع ضريبة البند تراكميًا داخل المسودة فقط.'),preview,save);
  const form=h('form',{},controls);
  let revision=null,key=newRequestKey(),busy=false;
  const refresh=button('تحديث سجل المحاكاة',()=>load());
  const section=h('section',{},h('h2',{},'محاكاة ضريبة الفاتورة'),
    h('p',{},'تجربة حتى 100 بند بنسب وإعفاءات مستقلة وتقريب لكل بند، لا تعتمد سياسة ولا تصدر فاتورة أو تغير الرصيد. أدخل المبلغ بعد الخصم. كل 100 نقطة أساس تعادل 1%.'),
    h('p',{},'استخدم رمز البلد بحرفين كبيرين ويمكن إضافة رمز المنطقة. أدخل رمزًا مرجعيًا للإعفاء دون بيانات شخصية.'),
    h('p',{},'يمكن إدخال مبالغ البنود والنسب والدفعات بالأرقام العربية أو الإنجليزية. عند تحديد معاملة لكل بند تُستخدم النسب الفردية بدل المعدل العام.'),
    ...(data.writable?[form]:[]),status,previewPanel,refresh,history);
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
      history.querySelector('[data-older]')?.remove();
      history.append(...page.items.map(row=>snapshot(row,data.writable?startCorrection:null,url)));
      if(page.next_before){
        const older=button('عرض مسودات أقدم',()=>load(page.next_before));
        older.dataset.older='';history.append(older);
      }
      status.textContent=page.items.length?'المبالغ المعروضة تقديرية.':'لا توجد مسودات محفوظة.';
    }catch{
      status.textContent='تعذر تحميل السجل. أعد المحاولة.';
      if(!before)revision=null;
    }finally{lock(false);}
  }
  function syncRate(){
    rate.input.disabled=mode.input.value==='exempt'||Boolean(treatments.input.value.trim());
    rate.node.hidden=rate.input.disabled;
  }
  form.addEventListener('input',()=>{key=newRequestKey();invalidate();syncRate();});
  mode.input.addEventListener('change',syncRate);
  form.addEventListener('submit',async event=>{
    event.preventDefault();
    if(busy||revision===null||!data.writable||!form.reportValidity())return;
    const exempt=mode.input.value==='exempt';
    const calculating=event.submitter===preview;
    const inputs={jurisdiction:jurisdiction.input.value,effective_on:effective.input.value,
      currency:currency.input.value,amount_minor:Number(amount.input.value),mode:mode.input.value,
      rate_bps:exempt||treatments.input.value.trim()?0:Number(rate.input.value),rounding:round.input.value,
      exemption_ref:exempt?ref.input.value:null};
    if(parts.input.value.trim()){
      inputs.line_amounts=numbers(parts.input.value).split(/[,،]/).map(n=>/^[0-9]+$/.test(n.trim())?Number(n.trim()):NaN);
      if(inputs.line_amounts.length<2||inputs.line_amounts.length>100||
        inputs.line_amounts.some(v=>!Number.isSafeInteger(v)||v<=0)||
        inputs.line_amounts.reduce((a,b)=>a+b,0)!==inputs.amount_minor){
        status.textContent='أدخل مبالغ صحيحة موجبة يساوي مجموعها المبلغ المحدد.';return;
      }
    }
    if(treatments.input.value.trim()){
      const codes=treatments.input.value.split(/[,،]/).map(v=>v.trim().startsWith('#')?v.trim():numbers(v.trim()));
      if(exempt||inputs.rate_bps!==0||codes.length!==inputs.line_amounts?.length||
          codes.some(v=>!(/^(?:[0-9]{1,5}|#[a-zA-Z0-9_-]{1,48})$/.test(v))||Number(v)>10000)){
        status.textContent='للضريبة المتعددة اختر شاملة أو مضافة، وأدخل معدلًا أو إعفاءً لكل بند.';return;
      }
      inputs.treatments=codes.map(v=>v.startsWith('#')?{rate_bps:0,exemption_ref:v.slice(1)}:{rate_bps:Number(v),exemption_ref:null});
    }
    if(credits.input.value.trim()){
      const pieces=numbers(credits.input.value).split(/[,،]/).map(p=>p.trim());
      if(pieces.length>100||pieces.some(p=>!(/^[1-9][0-9]{0,2}:[1-9][0-9]{0,15}$/.test(p))||
          Number(p.split(':')[0])>(inputs.line_amounts?.length||1)||!Number.isSafeInteger(Number(p.split(':')[1])))){
        status.textContent='تحقق من رقم كل بند وإجمالي الدفعة الدائنة.';return;
      }
      inputs.credit_parts=pieces.map(p=>{const [line,gross_minor]=p.split(':').map(Number);return {line,gross_minor};});
    }
    if(origin&&[...new Set([...Object.keys(inputs),...Object.keys(origin.inputs)])].every(k=>JSON.stringify(inputs[k])===JSON.stringify(origin.inputs[k]))){
      status.textContent='عدّل قيمة واحدة على الأقل قبل حفظ التصحيح.';return;
    }
    const correction=origin?{source_revision:origin.revision,reason_code:reason.input.value}:null;
    lock(true);status.textContent=calculating?'جارٍ حساب المعاينة…':'جارٍ الحفظ…';
    try{
      const command={inputs,revision,correction,request_key:key,invoice_id:source.input.value||null};
      if(calculating){
        invalidate();
        const result=await api(url+'/preview',command);
        digest=result.preview_digest;
        previewPanel.replaceChildren(snapshot(result.item,null));
        status.textContent='راجع الحساب قبل الحفظ. تغيير المدخلات يلغي المعاينة.';
        return;
      }
      const result=await api(url,{...command,preview_digest:digest});
      invalidate();finishCorrection();key=newRequestKey();lock(false);
      await load();
      status.textContent='تم حفظ المسودة رقم '+result.item.revision+'. '+status.textContent;
    }catch(error){
      const conflicts={TAX_PROFILE_SCOPE:'الولاية أو العملة خارج نطاق السياسة.',TAX_PROFILE_DATE:'تاريخ السريان خارج الفترة المسموحة.',
        TAX_PROFILE_TREATMENT:'يوجد معدل أو إعفاء غير مسموح به. راجع جميع البنود.',TAX_PROFILE_PREVIEW_REQUIRED:'تتطلب هذه السياسة معاينة قبل الحفظ.'};
      if(Object.hasOwn(conflicts,error.message)){
        invalidate();status.textContent=conflicts[error.message]+' راجع ضوابط المسودة الحالية ثم عاين الحساب.';
      }else if(error.message==='TAX_PREVIEW_STALE'){
        invalidate();
        status.textContent='تغيّرت ضوابط المعاينة. أعد المعاينة قبل الحفظ.';
      }else if(error.message==='DECISION_ROUNDING'){
        status.textContent='التقريب لا يطابق ضوابط الضريبة المحفوظة. راجع طريقة التقريب ثم أعد المحاولة.';
      }else if(error.status===409){
        revision=null;key=newRequestKey();
        status.textContent='تغير السجل أو تعذرت مطابقة الفاتورة. حدّث السجل وراجع القيم قبل الحفظ.';
      }else status.textContent=error.status>=400&&error.status<500?'تعذر قبول المسودة. تحقق من البيانات والحد المتبقي لكل بند والصلاحيات.':calculating?'تعذرت المعاينة. أعد المحاولة.':'نتيجة الحفظ غير مؤكدة. أعد المحاولة دون تغيير البيانات.';
    }finally{lock(false);}
  });
  await load();
}
