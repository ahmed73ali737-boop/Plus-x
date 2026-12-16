import {journalView} from './trial-journals.mjs';
import {api,button,h,msg,newRequestKey,selectField} from './ui.mjs';

const reasons={wrong_choice:'اختيار غير صحيح',new_terms:'تغير شروط الباقة',test_complete:'انتهاء التجربة'};
const errors={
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
    return h('p',{},'توزيع الرصيد بعد التسويات بإصدار '+row.policy.revision+
      ' · ترحيل '+amount(row.allocation.carry_minor,s)+' · مقاصة '+amount(row.allocation.offset_minor,s)+
      ' · مراجعة استرداد '+amount(row.allocation.refund_review_minor,s));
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
