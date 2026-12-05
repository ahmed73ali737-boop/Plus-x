import {api,button,h,msg,selectField} from './ui.mjs';

const channels=[['email','البريد الإلكتروني'],['sms','الرسائل النصية'],['whatsapp','واتساب']];
const sections={rates:'الأسعار',sources:'المحاولات',usage:'الاستخدام',invoices:'الفواتير'};
const issues={provider_mismatch:'اختلاف المزود',channel_mismatch:'اختلاف القناة',reference_mismatch:'اختلاف المرجع المالي',usage_missing:'لا يوجد استخدام مسجل',duplicate_claim:'مطالبة مكررة',currency_mismatch:'اختلاف العملة',units_mismatch:'اختلاف الوحدات',amount_mismatch:'اختلاف المبلغ'};
function field(label,value='',type='text',max=160){const input=h('input',{type,value,maxlength:max,...(type==='number'?{min:0,step:1}:{})});return {input,node:h('label',{},label,input)};}
function number(input){const text=input.value.trim();if(!/^\d+$/.test(text)||!Number.isSafeInteger(Number(text)))throw new Error('أدخل عددًا صحيحًا ضمن الحدود المعروضة.');return Number(text);}
function amount(value,currency,exponent){const digits=String(value).padStart(exponent+1,'0');return (exponent?digits.slice(0,-exponent)+'.'+digits.slice(-exponent):digits)+' '+currency;}

export async function tenantChannelCostsPanel(panel,path){
  const status=h('p',{role:'status'}),rateBox=h('section',{}),sourceBox=h('section',{}),usageBox=h('section',{}),invoiceBox=h('section',{}),comparison=h('section',{});
  let busy=false,rates=[],usageRows=[],currencies={},preview=null,previewBody=null;
  const offsets={rates:0,sources:0,usage:0,invoices:0};
  async function run(fn){if(busy)return;busy=true;status.textContent='';const controls=[...panel.querySelectorAll('input,select,button,textarea')].map(el=>[el,el.disabled]);for(const [el] of controls)el.disabled=true;try{await fn();}catch(e){status.textContent=msg(e);}finally{for(const [el,wasDisabled] of controls)if(el.isConnected)el.disabled=wasDisabled;busy=false;}}
  const choices=(provider,channel,current)=>[['','اختر إصدار السعر'],...rates.filter(r=>r.provider_ref===provider&&r.channel===channel).map(r=>[r.id,'إصدار '+r.version+' · '+amount(r.price_minor,r.currency,r.minor_unit_exponent)+' لكل '+r.per_units])].concat(current&&!rates.some(r=>r.id===current)?[[current,'إصدار الاستخدام الحالي']]:[]);
  function usageChoices(current){return [['','غير مربوط — يحتاج مراجعة'],...usageRows.map(r=>[r.id,r.provider_ref+' · '+r.channel+' · '+r.external_ref+' · '+r.kind+' · '+r.attempt_id])].concat(current&&!usageRows.some(r=>r.id===current)?[[current,'الاستخدام المختار '+current]]:[]);}
  function pages(box,section,data,load){if(offsets[section])box.append(button('السابق · '+sections[section],()=>run(async()=>{offsets[section]-=30;await load();})));if(data.has_more)box.append(button('التالي · '+sections[section],()=>run(async()=>{offsets[section]+=30;await load();})));}
  async function listing(section){return api(path+'?section='+section+'&offset='+offsets[section]+'&limit=30');}
  async function loadRates(){
    const data=await listing('rates');rates=data.items;currencies=data.currencies;rateBox.replaceChildren(h('h3',{},'إصدارات الأسعار المحفوظة'));
    for(const r of rates)rateBox.append(h('p',{},r.provider_ref+' · '+r.channel+' · إصدار '+r.version+' · '+amount(r.price_minor,r.currency,r.minor_unit_exponent)+' لكل '+r.per_units+' وحدة'));
    if(!rates.length)rateBox.append(h('p',{},'لا توجد أسعار في هذه الصفحة.'));
    pages(rateBox,'rates',data,async()=>{await loadRates();await loadSources();await loadUsage();});
  }
  async function loadSources(){
    const data=await listing('sources');sourceBox.replaceChildren(h('h3',{},'محاولات مقبولة لم يسجل استخدامها'));
    for(const row of data.items){
      const price=selectField('سعر الاستخدام',choices(row.provider_ref,row.channel),''),units=field('وحدات الاستخدام','','number'),ref=field('مرجع الاستخدام لدى المزود','');

      const entry=h('article',{'aria-label':'استخدام محاولة مقبولة',class:'card'},h('p',{},row.kind+' · '+row.provider_ref+' · '+row.channel),h('small',{},row.attempt_id),h('p',{},'إيصال النقل: '+(row.receipt_ref||'غير متاح')+' — ليس معرّفًا ماليًا فريدًا'),price.node,units.node,ref.node);
      entry.append(button('تسجيل الاستخدام',()=>run(async()=>{comparison.replaceChildren();await api(path+'/usage',{kind:row.kind,attempt_id:row.attempt_id,rate_id:price.input.value,units:number(units.input),external_ref:ref.input.value.trim()});await loadSources();await loadUsage();status.textContent='سُجل الاستخدام دون تحصيل.';})));sourceBox.append(entry);
    }
    if(!data.items.length)sourceBox.append(h('p',{},'لا توجد محاولات مقبولة غير مسجلة في هذه الصفحة.'));
    pages(sourceBox,'sources',data,loadSources);
  }
  async function loadUsage(){
    const data=await listing('usage');usageRows=data.items;for(const line of lineInputs){const selected=line.link.input.value;line.link.input.replaceChildren(...usageChoices(selected).map(([value,label])=>h('option',{value},label)));line.link.input.value=selected;}usageBox.replaceChildren(h('h3',{},'الاستخدام والتصحيحات'));
    for(const row of data.items){
      const correctedRef=field('مرجع المزود المصحح',row.external_ref);
      const units=field('الوحدات المصححة',row.units,'number'),reason=field('سبب التصحيح','','text',240),price=selectField('إصدار سعر التصحيح',choices(row.provider_ref,row.channel,row.rate_id),row.rate_id),history=h('section',{});
      const entry=h('article',{'aria-label':'استخدام مسجل',class:'card'},h('p',{},row.provider_ref+' · '+row.external_ref),h('p',{},'التكلفة المتوقعة: '+amount(row.expected_minor,row.currency,row.minor_unit_exponent)+' · '+row.units+' وحدة · مراجعة '+row.revision),h('p',{},row.invoice_claims?'عدد بنود الفواتير المطالبة: '+row.invoice_claims:'لم يرد في فاتورة'),units.node,price.node,correctedRef.node,reason.node);
      entry.append(button('حفظ تصحيح الاستخدام',()=>run(async()=>{comparison.replaceChildren();await api(path+'/usage/'+row.id+'/corrections',{revision:row.revision,units:number(units.input),rate_id:price.input.value,external_ref:correctedRef.input.value.trim(),reason:reason.input.value});await loadUsage();comparison.replaceChildren();status.textContent='حُفظ التصحيح مع إبقاء السجل السابق.';})));
      async function showHistory(offset=0){const result=await api(path+'/usage/'+row.id+'/history?offset='+offset+'&limit=30');history.replaceChildren(...result.history.map(item=>h('div',{},h('p',{},'مراجعة '+item.revision+' · '+amount(item.expected_minor,item.currency,item.minor_unit_exponent)),h('p',{},'المرجع المالي: '+item.external_ref),h('p',{},'الوحدات: '+item.units+' · سعر الإصدار '+item.rate_version+': '+amount(item.price_minor,item.currency,item.minor_unit_exponent)+' لكل '+item.per_units),h('p',{},'سجله: '+item.recorded_by+' · '+item.recorded_at),h('p',{},item.reason))));if(offset)history.append(button('سجل أقدم',()=>run(()=>showHistory(offset-30))));if(result.has_more)history.append(button('سجل تالٍ',()=>run(()=>showHistory(offset+30))));}
      entry.append(button('سجل تصحيحات الاستخدام',()=>run(()=>showHistory())),history);usageBox.append(entry);
    }
    pages(usageBox,'usage',data,loadUsage);
  }
  function renderComparison(box,result,prefix,invoice){
    box.replaceChildren(h('h3',{},invoice.provider_ref+' · '+invoice.invoice_ref+' · '+invoice.currency),h('p',{},prefix+': '+result.matched_lines+' مطابق، '+result.issue_lines+' يحتاج مراجعة.'));
    for(const line of result.lines){
      const row=h('article',{class:'card'},h('strong',{},line.line_ref),h('p',{},'المرجع المالي المفوتر: '+line.external_ref),h('p',{},'قناة الفاتورة: '+line.channel),h('p',{},'المفوتر: '+line.units+' وحدة · '+amount(line.amount_minor,invoice.currency,currencies[invoice.currency])));
      if(line.usage_id)row.append(h('p',{},'المرجع المالي المسجل: '+line.expected_external_ref),h('p',{},'المتوقع: '+line.expected_units+' وحدة · '+amount(line.expected_minor,line.expected_currency,currencies[line.expected_currency])),h('p',{},'قناة الاستخدام: '+line.expected_channel),h('p',{},'المصدر: '+line.source_kind+' · '+line.source_attempt_id),h('p',{},'إيصال النقل: '+(line.transport_receipt_ref||'غير متاح')),h('small',{},'مراجعة الاستخدام: '+line.usage_revision));
      for(const issue of line.issues)row.append(h('p',{},issues[issue]));
      if(line.difference_minor!==null)row.append(h('p',{},'فرق المبلغ بأصغر وحدة '+invoice.currency+': '+line.difference_minor));
      if(invoice.id){
        const link=selectField('ربط البند '+line.line_ref,usageChoices(line.usage_id),line.usage_id||''),reason=field('سبب تصحيح ربط '+line.line_ref,'','text',240),audit=h('section',{});
        row.append(link.node,reason.node,button('حفظ ربط '+line.line_ref,()=>run(async()=>{const payload={line_ref:line.line_ref,revision:line.mapping_revision,usage_id:link.input.value||null,reason:reason.input.value};comparison.replaceChildren();await api(path+'/invoices/'+invoice.id+'/mapping',payload);await loadUsage();await showReport(invoice.id);status.textContent='حُفظ ربط البند مع تاريخ المراجعات دون تغيير الفاتورة.';})));
        async function mappingHistory(offset=0){const data=await api(path+'/invoices/'+invoice.id+'/mapping?line_ref='+encodeURIComponent(line.line_ref)+'&offset='+offset+'&limit=30');audit.replaceChildren(...data.history.map(r=>h('p',{},'ربط '+r.revision+' · '+(r.usage_id||'غير مربوط')+' · '+r.reason+' · '+r.recorded_by+' · '+r.recorded_at)));if(offset)audit.append(button('ربط أقدم',()=>run(()=>mappingHistory(offset-30))));if(data.has_more)audit.append(button('ربط تالٍ',()=>run(()=>mappingHistory(offset+30))));}
        row.append(button('تاريخ ربط '+line.line_ref,()=>run(()=>mappingHistory())),audit);
      }
      box.append(row);
    }
  }
  async function showReport(id){const result=await api(path+'/invoices/'+id);renderComparison(comparison,result.comparison,'المقارنة الحالية',result.invoice);}
  async function loadInvoices(){
    const data=await listing('invoices');invoiceBox.replaceChildren(h('h3',{},'الفواتير المدخلة — محفوظة دون تعديل'));
    for(const row of data.items)invoiceBox.append(h('article',{class:'card'},h('p',{},row.provider_ref+' · '+row.invoice_ref+' · '+amount(row.total_minor,row.currency,row.minor_unit_exponent)),button('المقارنة الحالية',()=>run(async()=>{await showReport(row.id);}))));
    pages(invoiceBox,'invoices',data,loadInvoices);
  }
  panel.replaceChildren(h('h2',{},'مصالحة تكلفة القنوات'),h('p',{},'سجل محلي لأدلة المشغل؛ لا يرسل ولا يحصّل. قبول الرسالة لا يثبت تكلفتها. أدخل الوحدات وبيانات فاتورة المزود من مستنداته. المقارنة حالية وتتغير عند تصحيح الاستخدام؛ ليست إقفالًا محاسبيًا معتمدًا.'),status);
  await loadRates();
  const currencyOptions=Object.entries(currencies).map(([code,exponent])=>[code,code+' · '+exponent+' منازل عشرية']);
  const provider=field('مرجع مزود السعر'),channel=selectField('قناة السعر',channels,'email'),currency=selectField('عملة السعر',currencyOptions,'SAR'),price=field('سعر الحزمة بأصغر وحدة نقدية','0','number'),bundle=field('عدد وحدات الحزمة','1','number'),version=field('الإصدار الحالي للسعر؛ صفر للأول','0','number');
  const rateForm=h('section',{class:'access-form'},h('h3',{},'نشر سعر جديد'),h('p',{},'السعر عدد صحيح بأصغر وحدة نقدية: 100 هللة = 1 SAR، و1000 فلس = 1 KWD. تقرّب تكلفة الاستخدام إلى الأقرب، والنصف إلى الأعلى. نشر إصدار لا يعيد تسعير الاستخدام السابق.'),provider.node,channel.node,currency.node,price.node,bundle.node,version.node);
  rateForm.append(button('نشر إصدار السعر',()=>run(async()=>{const result=await api(path+'/rates',{provider_ref:provider.input.value.trim(),channel:channel.input.value,currency:currency.input.value,price_minor:number(price.input),per_units:number(bundle.input),expected_version:number(version.input)});version.input.value=result.rate.version;offsets.rates=0;await loadRates();await loadSources();await loadUsage();status.textContent='نُشر إصدار السعر؛ الأسعار السابقة محفوظة.';})));
  const invoiceProvider=field('مرجع مزود الفاتورة'),invoiceRef=field('مرجع الفاتورة'),invoiceCurrency=selectField('عملة الفاتورة',currencyOptions,'SAR'),total=field('إجمالي الفاتورة بأصغر وحدة نقدية','0','number');
  const draft=h('section',{class:'access-form'},h('h3',{},'إدخال فاتورة المزود'),invoiceProvider.node,invoiceRef.node,invoiceCurrency.node,total.node),lineBox=h('div',{}),previewBox=h('section',{}),confirm=h('input',{type:'checkbox'});let lineInputs=[];
  function invalidate(){preview=null;previewBody=null;confirm.checked=false;previewBox.replaceChildren();}
  draft.addEventListener('input',invalidate);draft.addEventListener('change',invalidate);
  function addLine(){if(lineInputs.length>=200)throw new Error('الحد الأقصى 200 بند لكل فاتورة.');const n=lineInputs.length+1,ref=field('مرجع البند '+n),external=field('مرجع الاستخدام لدى المزود '+n),units=field('وحدات البند '+n,'','number'),channel=selectField('قناة البند '+n,channels,'email'),link=selectField('الاستخدام المرتبط '+n,usageChoices(),''),value=field('مبلغ البند بأصغر وحدة نقدية '+n,'0','number');lineInputs.push({ref,external,units,value,channel,link});lineBox.append(h('article',{class:'card'},ref.node,external.node,channel.node,link.node,units.node,value.node));invalidate();}
  addLine();draft.append(lineBox,button('إضافة بند',()=>run(addLine)),button('حذف البند الأخير',()=>run(()=>{if(lineInputs.length>1){lineInputs.pop();lineBox.lastChild.remove();invalidate();}})));
  const body=()=>({provider_ref:invoiceProvider.input.value.trim(),invoice_ref:invoiceRef.input.value.trim(),currency:invoiceCurrency.input.value,total_minor:number(total.input),lines:lineInputs.map(x=>({line_ref:x.ref.input.value.trim(),external_ref:x.external.input.value.trim(),channel:x.channel.input.value,usage_id:x.link.input.value||null,units:number(x.units.input),amount_minor:number(x.value.input)}))});
  const previewButton=button('معاينة الفاتورة',()=>run(async()=>{invalidate();const candidate=body();const result=await api(path+'/invoices/preview',candidate);if(JSON.stringify(body())!==JSON.stringify(candidate)){invalidate();throw new Error('تغيّرت بيانات الفاتورة أثناء المعاينة؛ أعد المعاينة.');}preview=result;previewBody=candidate;renderComparison(previewBox,result.comparison,'المعاينة',candidate);}));
  const commitButton=button('تأكيد إدخال الفاتورة',()=>run(async()=>{
    if(!preview||!previewBody||!confirm.checked)throw new Error('عاين الفاتورة وأكد إدخالها أولًا.');
    const payload={invoice:previewBody,preview_token:preview.preview_token,confirm_import:true};confirm.checked=false;comparison.replaceChildren();
    try{await api(path+'/invoices',payload);invalidate();offsets.invoices=0;await loadInvoices();await loadUsage();status.textContent='حُفظت الفاتورة دون تحصيل.';}
    catch(error){await loadInvoices();await loadUsage();if(error.status)throw error;status.textContent='تعذر تأكيد النتيجة. راجع سجل الفواتير؛ إعادة نفس المرجع والبيانات لا تنشئ فاتورة أخرى.';}
  }));
  panel.append(rateForm,rateBox,sourceBox,usageBox,draft,previewButton,previewBox,h('label',{},confirm,'أؤكد إدخال الفاتورة المعاينة دون تحصيل'),commitButton,invoiceBox,comparison,button('تحديث سجل التكلفة',()=>run(async()=>{invalidate();comparison.replaceChildren();await loadRates();await loadSources();await loadUsage();await loadInvoices();})));
  await loadSources();await loadUsage();await loadInvoices();
}
