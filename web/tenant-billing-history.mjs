import {api,button,h,msg} from './ui.mjs';
export async function billingHistory(main,base){
  const panel=h('section',{class:'access-form','aria-label':'سجل قرارات الاشتراك'}),list=h('div',{}),status=h('p',{'aria-live':'polite'});
  let after='',busy=false;
  const actions={reactivate:'إعادة الاشتراك لفترة جديدة',withdraw_cancel:'سحب الإلغاء المجدول',cancel_effective:'نفاذ الإلغاء المجدول',enroll:'إنشاء الاشتراك',change:'تغيير الباقة',renew:'تجديد',cancel:'إلغاء',manual_reconciliation:'مصالحة يدوية',proration_preview:'معاينة احتساب نسبي — دون أثر مالي'};
  const more=button('المزيد من قرارات الاشتراك',()=>load(false)),reload=button('تحديث سجل الاشتراك',()=>load(true));
  panel.append(h('h2',{},'سجل قرارات الاشتراك'),h('p',{},'لقطات الإيصالات الأصلية حسب مرجع العملية، وليست مرتبة زمنيًا. حالة الفاتورة الحالية معروضة بصورة مستقلة. التاريخ غير المتاح لا يُستنتج.'),status,list,reload,more);main.append(panel);
  async function load(reset){
    if(busy)return;busy=true;more.disabled=reload.disabled=true;status.textContent='جارٍ تحميل السجل…';
    try{
      const data=await api(base+'/history?limit=25&after='+encodeURIComponent(reset?'':after));if(reset)list.replaceChildren();
      for(const item of data.items){
        const snap=item.snapshot,request=snap.request||{},response=snap.response||{},sub=response.subscription||{},invoice=response.invoice||{},current=item.current_invoice;
        const article=h('article',{class:'card'},h('h3',{},(request.action==='cancel'&&request.timing==='period_end'?'إلغاء بنهاية الفترة':actions[request.action])||('عملية مسجلة: '+(request.action||'غير محددة'))),
          h('p',{},'مرجع العملية: '+item.receipt_key));
        if(!response.simulation)article.append(h('p',{},'إصدار الاشتراك: '+(sub.revision??'غير متاح')),
          h('p',{},'الباقة: '+(sub.plan_code||invoice.plan_code||'غير متاح')+' · إصدار '+(sub.version??invoice.plan_version??'غير متاح')),
          h('p',{},'الفترة: '+(sub.period_start||invoice.period_start||'غير متاح')+' — '+(sub.period_end||invoice.period_end||'غير متاح')),
          h('p',{},'حالة الاشتراك في الإيصال: '+(sub.status||'غير متاحة')),
          h('p',{},'تاريخ مستند الفاتورة الأصلي: '+(invoice.created_at||'غير متاح')));
        if(response.simulation){
          const simulation=response.simulation,policy=simulation.policy||{},currency=simulation.currency||'غير متاحة';
          article.append(h('p',{},'معاينة محفوظة فقط: لا رصيد أو فاتورة أو تغيير اشتراك ناتج عنها.'),
            h('p',{},'الباقة المستهدفة: '+(response.target_plan_code||'غير متاحة')+' · إصدار '+(response.target_plan_version??'غير متاح')),
            h('p',{},'الفاتورة المصدر: '+(response.source_invoice_id||'غير متاحة')+' · إصدار الاشتراك المصدر: '+(response.source_subscription_revision??'غير متاح')),
            h('p',{},'وقت النفاذ المحتسب: '+(simulation.effective_at||'غير متاح')),
            h('p',{},'الفترة المحتسبة: '+(simulation.period_start||'غير متاحة')+' — '+(simulation.period_end||'غير متاحة')),
            h('p',{},'أساس الحساب: '+({seconds:'الثواني',days:'الأيام'}[policy.basis]||policy.basis||'غير متاح')+' · التقريب: '+({half_up:'النصف للأعلى',down:'للأسفل'}[policy.rounding]||policy.rounding||'غير متاح')),
            h('p',{},'القيم التالية بأصغر وحدة للعملة: '+currency),
            h('p',{},'المبلغ الإضافي المقترح: '+(simulation.proposed_charge_minor??'غير متاح')),
            h('p',{},'الرصيد المقترح: '+(simulation.proposed_credit_minor??'غير متاح')),
            h('p',{},'الفرق المحسوب: '+(simulation.difference_minor??'غير متاح')),
            h('p',{},'تاريخ حفظ المعاينة: '+(response.created_at||'غير متاح')));
        }
        if(response.reactivation){
          const accepted=response.reactivation.accepted_preview||{};
          article.append(h('p',{},'إعادة الاشتراك بسعر كامل دون احتساب نسبي أو استعادة تفويض التجديد.'),
            h('p',{},'وقت التأكيد: '+response.reactivation.confirmed_at),
            h('p',{},'الفاتورة السابقة: '+response.reactivation.previous_invoice_id),
            h('p',{},'الطرف عند التأكيد: '+(accepted.subscriber_party?.data.legal_name||'غير محدد')));
        }
        if(invoice.subscriber_party)article.append(h('p',{},'الطرف في المستند: '+invoice.subscriber_party.data.legal_name+' · إصدار الملف '+invoice.subscriber_party.revision));
        if(invoice.id)article.append(h('p',{},'الفاتورة: '+invoice.id),h('p',{},'حالتها في الإيصال: '+invoice.status+' · حالتها الآن: '+(current?.status||'غير متاحة')),
          h('p',{},'المبلغ بأصغر وحدة للعملة: '+invoice.amount_minor+' '+invoice.currency),h('p',{},'التسوية في الإيصال: '+(invoice.settlement||'غير مسواة')));
        if(request.reference)article.append(h('p',{},'مرجع المصالحة: '+request.reference),h('p',{},'تاريخ التسوية: '+(invoice.settled_at||'غير متاح')));
        list.append(article);
      }
      after=data.next_after;more.hidden=!after;status.textContent=list.childElementCount?'تم تحميل السجل.':'لا توجد قرارات اشتراك محفوظة.';
    }catch(e){status.textContent=msg(e);}finally{busy=false;more.disabled=reload.disabled=false;}
  }
  await load(true);
}
