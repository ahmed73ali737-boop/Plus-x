import {journalView} from './trial-journals.mjs';
import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';

const reasons={wrong_choice:'اختيار غير صحيح',new_terms:'تغير شروط الباقة',test_complete:'انتهاء التجربة'};
const errors={
  PRORATION_ALLOCATION_UNAVAILABLE:'لا يوجد رصيد متبقٍ بتوزيع مثبت لهذه التجربة.',
  PRORATION_CSV_INVALID:'تعذر قراءة الكشف. تحقق من الأعمدة وترميز UTF-8 وعدد الأسطر.',
  PRORATION_ACCOUNTS_INVALID:'اختر رموز حسابات مختلفة وصحيحة.',
  PRORATION_REVIEW_CHANGED:'تغيّر ارتباط القيد بالعكس. حدّث القيود وأعد تجهيز الكشف.',
  PRORATION_EVIDENCE_INCOMPLETE:'تعذر توثيق القيود من البيانات المحفوظة. راجع سجل التجربة.',
  PRORATION_TRIAL_ALREADY_RECORDED:'سُجل هذا الإجراء مسبقًا. حدّث السجل لمراجعة النتيجة.',
  PRORATION_SOURCE_STALE:'تغيّر الاشتراك أو الفاتورة. أعد تحميل الصفحة واحفظ معاينة جديدة.',
  PRORATION_TARGET_STALE:'تغيّر الإصدار المنشور. أعد تحميل الصفحة واحفظ معاينة جديدة.',
  PRORATION_TRIAL_PREVIEW_STALE:'تغيّرت المدخلات أو سياسة توزيع الرصيد. أعد المعاينة قبل الحفظ.',
  DECISION_CURRENCY:'عملة سياسة التوزيع تختلف عن عملة الفرق. راجع إعدادات المساحة.',
  PRORATION_TRIAL_INVALID:'تحقق من عدم تجاوز الدفعات لقيمة الفرق أو راجع القيد الأصلي وسبب العكس.',
  PRORATION_PREVIEW_MISSING:'المعاينة المطلوبة غير متاحة في هذه المساحة.'
};
function amount(value,simulation){
  const n=simulation.minor_unit_exponent;
  const digits=String(Math.abs(value)).padStart(n+1,'0');
  const number=n?digits.slice(0,-n)+'.'+digits.slice(-n):digits;
  return (value<0?'رصيد تجريبي ':value>0?'مبلغ تجريبي إضافي ':'صافي ')+number+' '+simulation.currency;
}
function movement(entry,s){
  const names={difference:'فرق الباقة',settlement:'تسوية مبلغ',credit_used:'استخدام رصيد',
    reverse_difference:'عكس الفرق',reverse_settlement:'عكس التسوية',reverse_credit_used:'عكس استخدام الرصيد'};
  const n=entry.movement_minor;
  const signed=(n<0?'−':n>0?'+':'')+String(Math.abs(n))+' '+s.currency;
  return h('p',{},names[entry.kind]+' بأصغر وحدة ',h('bdi',{dir:'ltr'},signed),' · المتبقي '+amount(entry.remaining_minor,s));
}
function trialReview(url,row){
  const labels={receivable:'ذمم العملاء',subscription:'فرق الاشتراك',cash:'التسوية',applied_credit:'الرصيد المستخدم'};
  const destinations={carry:'الرصيد المرحّل',offset:'المقاصة المقترحة',refund_review:'مراجعة الاسترداد'};
  const canAllocate=Boolean(row.allocation&&row.resulting_minor<0);
  const format=selectField('نطاق كشف التجربة '+row.revision,[['basic','الفرق والتسويات'],['allocation','مع توزيع الرصيد وعكسه']],'basic');
  if(canAllocate)Object.assign(labels,destinations);
  const fields={trial_digest:'بصمة التجربة',kind:'نوع الحركة',currency:'العملة',account:'رمز الحساب',
    debit_minor:'المدين',credit_minor:'الدائن',missing:'سطر مفقود',duplicate:'سطر مكرر'};
  const box=h('details',{},h('summary',{},'مراجعة كشف التجربة '+row.revision+' ومطابقته'));
  const status=h('p',{role:'status'}),output=h('div');
  const codes=Object.entries(labels).map(([key,label])=>[key,field('رمز حساب '+label,'text',key,{dir:'ltr',maxlength:32,required:true})]);
  const file=field('كشف التجربة للمطابقة','file','',{accept:'.csv,text/csv',style:'max-width:100%'});
  const prepare=button('تجهيز كشف التجربة',()=>run(false),'btn secondary');
  const compare=button('مطابقة أسطر الكشف',()=>run(true),'btn secondary');
  let busy=false;
  function clear(){output.replaceChildren();status.textContent='';}
  const extended=()=>canAllocate&&format.input.value==='allocation';
  function update(){
    clear();
    for(const [key,control] of codes){
      control.node.hidden=control.input.disabled=Object.hasOwn(destinations,key)&&!extended();
    }
  }
  format.input.onchange=update;update();
  for(const [,control] of codes)control.input.oninput=clear;
  file.input.onchange=clear;
  async function run(check){
    if(busy)return;
    clear();
    const accounts=Object.fromEntries(codes.filter(([,c])=>!c.node.hidden).map(([key,c])=>[key,c.input.value.trim()]));
    const body={accounts,include_allocation:extended(),preview_key:row.inputs.preview_key,revision:row.revision,reversal_revision:row.reversed_by||null};
    const selected=file.input.files?.[0];
    if(check&&(!selected||!selected.size||selected.size>65536)){
      status.textContent='اختر كشف CSV غير فارغ حتى 64 كيلوبايت.';return;
    }
    busy=true;format.input.disabled=true;
    const controls=[...box.querySelectorAll('input,button')];
    controls.forEach(c=>c.disabled=true);
    status.textContent='جارٍ التحقق من الأصل والتسويات…';
    try{
      if(check)body.content=new TextDecoder('utf-8',{fatal:true}).decode(await selected.arrayBuffer());
      const data=await api(url+'/review',body);
      if(!box.isConnected)return;
      const report=data.comparison;
      status.textContent=!report?'جُهّز الكشف دون ترحيل.':report.matched?'تطابقت جميع الأسطر.':
        'تطابق '+report.matched_rows+' من '+data.rows+' · أسطر إضافية '+report.extra_rows;
      output.append(h('p',{},'الأصل '+data.original_revision+(data.reversal_revision?' · العكس '+data.reversal_revision:' · دون عكس')+
        ' · المتبقي '+amount(data.remaining_minor,row.preview.simulation)),
        h('p',{},'العملة '+data.currency+' · المبالغ بأصغر وحدة · عدد الأسطر '+data.rows),
        h('code',{dir:'ltr',style:'overflow-wrap:anywhere'},data.digest));
      if(data.include_allocation)output.append(h('p',{},'صافي الذمم بعد التوزيع صفر. لا يُنفّذ الكشف مقاصة أو ردًا فعليًا.'));
      for(const r of data.balances)output.append(h('p',{},h('bdi',{dir:'ltr'},r.account),
        ' · مدين '+r.debit_minor+' · دائن '+r.credit_minor+' · الصافي '+r.net_minor));
      if(!data.balances.length)output.append(h('p',{},'الفرق صفر. أُدرج سطر تعريف لكل حركة دون قيد مالي.'));
      if(report&&report.supplied_debit_minor!=null)output.append(h('p',{},
        'مجموع الملف المرفوع · مدين '+report.supplied_debit_minor+' · دائن '+report.supplied_credit_minor+
        ' · '+(report.supplied_balanced?'متوازن داخليًا':'غير متوازن داخليًا'+
          (report.unbalanced_entries?.length?' ('+report.unbalanced_entries.length+' حركة غير متوازنة)':''))));
      if(report?.issues.length)output.append(h('ol',{},...report.issues.map(i=>h('li',{},
        'القيد '+i.revision+' · الحركة '+i.entry+' · السطر '+i.line+' · '+i.fields.map(k=>fields[k]).join('، ')))));
      output.append(button('تنزيل كشف التجربة CSV',()=>{
        const link=URL.createObjectURL(new Blob([data.csv],{type:'text/csv;charset=utf-8'}));
        h('a',{href:link,download:'trial-'+row.revision+'.csv'}).click();
        setTimeout(()=>URL.revokeObjectURL(link),30000);
      },'btn secondary'));
    }catch(e){status.textContent=errors[e.message]||msg(e);}
    finally{busy=false;controls.forEach(c=>c.disabled=false);format.input.disabled=false;
      for(const [,c] of codes)c.input.disabled=c.node.hidden;}
  }
  box.append(h('p',{},'يقتصر الكشف على التجربة المختارة وعكسها. أدخل رموزًا مختلفة تبدأ بحرف لاتيني أو رقم، ويمكن إضافة النقطة والشرطة والشرطة السفلية. تسري على هذه المراجعة فقط.'),
    ...(canAllocate?[format.node,h('p',{},'التوزيع اختياري ويستخدم سياسة الإصدار '+row.policy.revision+' المثبتة. يتطلب الملف القديم اختيار الفرق والتسويات فقط.')]:[]),
    ...codes.map(([,c])=>c.node),prepare,
    h('p',{},'للمطابقة اختر نسخة تجريبية بنفس الأعمدة والرموز. يُرسل الملف إلى خادم المنصة للمقارنة فقط. لا ترفع بيانات مصرفية.'),
    file.node,compare,status,output);
  return box;
}

export function prorationTrials(base){
  const url=base+'/proration-trials';
  const panel=h('section',{class:'access-form','aria-label':'قيود فروقات الأسعار التجريبية'});
  const status=h('p',{role:'status'}),list=h('div');
  let busy=false,next=null;
  const refresh=button('تحديث القيود التجريبية',()=>load(true));
  const more=button('عرض قيود أقدم',()=>load(false));
  more.hidden=true;
  panel.append(h('h2',{},'قيود فروقات الأسعار التجريبية'),
    h('p',{},'كل معاينة تجربة مستقلة. لا نجمع مبالغ البدائل ولا نغيّر الرصيد أو الفواتير أو الباقة. يبقى أثر القيد بعد عكسه.'),
    refresh,status,list,more);

  function distribution(row,s){
    const value=n=>(n<0?'عكس ':'')+String(Math.abs(n))+' '+s.currency;
    return h('p',{},'توزيع الرصيد بعد التسويات بأصغر وحدة بإصدار '+row.policy.revision+
      ' · ترحيل '+value(row.allocation.carry_minor)+' · مقاصة '+value(row.allocation.offset_minor)+
      ' · مراجعة استرداد '+value(row.allocation.refund_review_minor));
  }
  function action(preview,revision=null){
    const reversing=revision!==null;
    const reason=reversing?selectField('سبب عكس القيد '+revision,[['','اختر السبب'],...Object.entries(reasons)],''):null;
    const payments=h('input',{type:'text',maxlength:512,placeholder:'100,50','aria-label':'مبالغ التسوية التجريبية'});
    const note=h('p',{'aria-live':'polite'}),details=h('div');
    let key=newRequestKey(),digest=null,saved=false,reviewed=false;
    function reset(){
      digest=null;key=newRequestKey();details.replaceChildren();note.textContent='';
      submit.disabled=reviewed||!!payments.value.trim();
    }
    payments.addEventListener('input',reset);
    reason?.input.addEventListener('change',reset);
    const inspect=button(reversing?'معاينة العكس التجريبي '+revision:'معاينة التسويات التجريبية',()=>send(true),'btn secondary');
    const submit=button(reversing?'عكس القيد التجريبي '+revision:'تسجيل فرق المعاينة تجريبيًا',()=>send(false));
    async function send(quote){
      if(busy||saved)return;
      if(reason&&!reason.input.value){note.textContent='اختر سبب العكس أولًا.';return;}
      const raw=payments.value.trim().replace(/[٠-٩۰-۹]/g,c=>String(c.charCodeAt(0)%16));
      const settlements=raw?raw.split(/[,،]/).map(x=>/^\d+$/.test(x.trim())?Number(x.trim()):NaN):[];
      if(settlements.length>24||settlements.some(x=>!Number.isSafeInteger(x)||x<=0)){
        note.textContent='أدخل حتى 24 مبلغًا صحيحًا موجبًا.';return;
      }
      if(!quote&&(reviewed||settlements.length)&&!digest)return;
      busy=true;inspect.disabled=submit.disabled=payments.disabled=true;
      if(reason)reason.input.disabled=true;
      note.textContent=quote?'جارٍ احتساب المعاينة…':'جارٍ تسجيل النتيجة…';
      const body={request_key:key,preview_key:preview.request_key,settlements,
        action:reversing?'reverse':'simulate',original_revision:revision,reason:reason?.input.value||null};
      try{
        if(quote){
          reviewed=true;digest=null;details.replaceChildren();
          const result=await api(url+'/preview',body);
          const row=result.item,s=row.preview.simulation;
          details.append(h('p',{},'أثر الحركة · '+amount(row.delta_minor,s)),
            ...row.ledger.entries.map(e=>movement(e,s)));
          if(row.allocation)details.append(distribution(row,s));
          for(const journal of row.journals)details.append(journalView(journal));
          digest=result.digest;
          note.textContent='المعاينة قبل الحفظ · '+amount(row.resulting_minor,s);
          return;
        }
        if(digest)body.preview_digest=digest;
        const result=await api(url,body);
        saved=true;details.replaceChildren();
        note.textContent='حُفظ القيد التجريبي رقم '+result.item.revision+' دون أثر مالي.';
      }catch(e){
        if(e.status===409||e.status===403||e.status===404||e.status===401){
          digest=null;details.replaceChildren();
        }
        note.textContent=errors[e.message]||msg(e);
      }finally{
        busy=false;
        inspect.disabled=payments.disabled=saved;
        if(reason)reason.input.disabled=saved;
        submit.disabled=saved||(!digest&&(reviewed||!!raw));
      }
      if(saved)await load(true);
    }
    return h('div',{},reason?.node||h('label',{},'دفعات اختيارية بأصغر وحدة مفصولة بفواصل. عاين الدفعات قبل الحفظ.',payments),inspect,details,submit,note);
  }
  function render(row){
    const p=row.preview,s=p.simulation;
    const reversed=row.inputs.action==='reverse';
    const card=h('article',{class:'card'},
      h('h3',{},(reversed?'عكس تجريبي رقم ':'قيد تجريبي رقم ')+row.revision),
      h('p',{},p.target_plan_code+' · إصدار '+p.target_plan_version+' · فاتورة المصدر '+p.source_invoice_id),
      h('p',{},'توقيت الفرق '+s.effective_at+' · سُجّل '+row.created_at),
      h('p',{},'حركة القيد · '+amount(row.delta_minor,s)));
    for(const journal of row.journals||[])card.append(journalView(journal));
    if(row.allocation)card.append(distribution(row,s));
    if(row.ledger)card.append(h('details',{},h('summary',{},'المتبقي التجريبي · '+amount(row.ledger.remaining_minor,s)),
      ...row.ledger.entries.map(e=>movement(e,s))));
    if(row.inputs.preview_digest)card.append(h('details',{},h('summary',{},'بصمة معاينة التسوية المعتمدة'),
      h('code',{dir:'ltr'},row.inputs.preview_digest.match(/.{16}/g).map(part=>[part,h('wbr',{})]))));
    if(reversed)card.append(h('p',{},'عكس للقيد '+row.inputs.original_revision+' · '+reasons[row.inputs.reason]+' · '+amount(row.resulting_minor,s)));
    else if(row.reversed_by)card.append(h('p',{},'عُكس بالقيد '+row.reversed_by));
    else card.append(action(p,row.revision));
    if(!reversed)card.append(trialReview(url,row));
    return card;
  }
  async function load(reset){
    if(busy)return;
    busy=true;refresh.disabled=more.disabled=true;status.textContent='جارٍ تحميل القيود…';
    try{
      const page=await api(url+(reset?'':'?before='+next));
      const cards=page.items.map(render);
      if(reset)list.replaceChildren();
      list.append(...cards);
      next=page.next_before;more.hidden=!next;
      status.textContent=list.childElementCount?'':'لم تُسجل قيود تجريبية بعد.';
    }catch(e){
      list.replaceChildren();more.hidden=true;
      status.textContent='تعذر تحميل القيود. '+msg(e);
    }finally{busy=false;refresh.disabled=more.disabled=false;}
  }
  void load(true);
  return {panel,action};
}
