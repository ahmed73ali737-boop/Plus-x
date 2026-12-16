import {journalView} from './trial-journals.mjs';
import {api,button,h,msg,newRequestKey,selectField} from './ui.mjs';

const reasons={wrong_choice:'اختيار غير صحيح',new_terms:'تغير شروط الباقة',test_complete:'انتهاء التجربة'};
const errors={
  PRORATION_TRIAL_ALREADY_RECORDED:'سُجل هذا الإجراء مسبقًا. حدّث السجل لمراجعة النتيجة.',
  PRORATION_SOURCE_STALE:'تغيّر الاشتراك أو الفاتورة. أعد تحميل الصفحة واحفظ معاينة جديدة.',
  PRORATION_TARGET_STALE:'تغيّر الإصدار المنشور. أعد تحميل الصفحة واحفظ معاينة جديدة.',
  PRORATION_TRIAL_INVALID:'راجع القيد الأصلي وسبب العكس.',
  PRORATION_PREVIEW_MISSING:'المعاينة المطلوبة غير متاحة في هذه المساحة.'
};
function amount(value,simulation){
  const n=simulation.minor_unit_exponent;
  const digits=String(Math.abs(value)).padStart(n+1,'0');
  const number=n?digits.slice(0,-n)+'.'+digits.slice(-n):digits;
  return (value<0?'رصيد تجريبي ':value>0?'مبلغ تجريبي إضافي ':'صافي ')+number+' '+simulation.currency;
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

  function action(preview,revision=null){
    const reversing=revision!==null;
    const reason=reversing?selectField('سبب عكس القيد '+revision,[['','اختر السبب'],...Object.entries(reasons)],''):null;
    const payments=h('input',{type:'text',placeholder:'100,50','aria-label':'مبالغ التسوية التجريبية'});
    payments.addEventListener('input',()=>{key=newRequestKey();});
    const note=h('p',{'aria-live':'polite'});
    let key=newRequestKey();
    reason?.input.addEventListener('change',()=>{key=newRequestKey();note.textContent='';});
    const submit=button(reversing?'عكس القيد التجريبي '+revision:'تسجيل فرق المعاينة تجريبيًا',async()=>{
      if(busy)return;
      if(reason&&!reason.input.value){note.textContent='اختر سبب العكس أولًا.';return;}
      const settlements=payments.value.trim()?payments.value.split(/[,،]/).map(x=>Number(x.trim())):[];
      if(settlements.length>24||settlements.some(x=>!Number.isSafeInteger(x)||x<=0)){
        note.textContent='أدخل حتى 24 مبلغًا صحيحًا موجبًا.';return;
      }
      busy=true;submit.disabled=true;payments.disabled=true;
      if(reason)reason.input.disabled=true;
      note.textContent='جارٍ تسجيل النتيجة…';
      try{
        const result=await api(url,{request_key:key,preview_key:preview.request_key,
          settlements,action:reversing?'reverse':'simulate',original_revision:revision,reason:reason?.input.value||null});
        note.textContent='حُفظ القيد التجريبي رقم '+result.item.revision+' دون أثر مالي.';
      }catch(e){
        note.textContent=errors[e.message]||msg(e);
        submit.disabled=false;payments.disabled=false;
        if(reason)reason.input.disabled=false;
        busy=false;return;
      }
      busy=false;
      await load(true);
    });
    return h('div',{},reason?.node||h('label',{},'دفعات تجريبية اختيارية بأصغر وحدة مفصولة بفواصل',payments),submit,note);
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
    if(row.allocation)card.append(h('p',{},'توزيع الرصيد بعد التسويات بإصدار '+row.policy.revision+
      ' · ترحيل '+amount(row.allocation.carry_minor,s)+' · مقاصة '+amount(row.allocation.offset_minor,s)+
      ' · مراجعة استرداد '+amount(row.allocation.refund_review_minor,s)));
    if(row.ledger)card.append(h('details',{},h('summary',{},'المتبقي التجريبي · '+amount(row.ledger.remaining_minor,s)),
      ...row.ledger.entries.map(e=>h('p',{},'الحركة '+amount(e.movement_minor,s)+' · المتبقي '+amount(e.remaining_minor,s)))));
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
