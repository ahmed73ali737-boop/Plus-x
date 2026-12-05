import {h} from './ui.mjs';

export function policyTerms(definition){
 const policy=definition?.access_policy||{grace_days:0,pending_access:'deny'};
 return h('div',{class:'subscription-policy'},
  h('p',{},'فترة السماح: '+policy.grace_days+' يومًا بعد نهاية العقد المفعّل.'),
  h('p',{},policy.pending_access==='previous_contract'?
   'عند انتظار تسوية البديل أو بداية عقد قادم، يستمر الوصول المسموح للعقد السابق حتى موعده النهائي فقط. لا تُمنح ميزات البديل قبل تفعيله.':
   'لا يستمر وصول هذا العقد عند استبداله بعقد ينتظر التسوية.'),
  h('p',{},'السماح لا يسوّي فاتورة ولا يمدد فترة الفوترة. الإلغاء أو تعليق المساحة يوقف الوصول.'));
}

export function accessSummary(access){
 if(!access)return h('div',{});
 if(access.blocked_by)return h('p',{},'الوصول متوقف لأن المساحة معلقة أو مغلقة.');
 if(access.source==='unsubscribed')return h('p',{},'الاستخدام بلا عقد غير مقيد بحصة باقة.');
 if(!access.available)return h('p',{},'لا يوجد وصول تعاقدي متاح حاليًا؛ راجع حالة الاشتراك والفترة.');
 return h('div',{},h('p',{},(access.source==='previous'?'الوصول من العقد السابق: ':'الوصول من العقد الحالي: ')+access.plan_code+' · إصدار '+access.version),
  h('p',{},'نهاية الوصول الحصرية: '+new Date(access.until).toLocaleString('ar',{timeZone:'UTC'})+' UTC'),
  access.source==='previous'?h('p',{},'تطبق الحدود الأصغر بين العقد السابق والبديل. تبقى ميزات العقد السابق فقط حتى تفعيل البديل وبدء فترته.'):null);
}
