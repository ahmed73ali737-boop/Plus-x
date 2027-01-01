import {usagePolicyTerms} from './tenant-usage.mjs';
import {policyTerms} from './subscription-access.mjs';
import {api,brand,button,h,root} from './ui.mjs';

const limits={sites:'المواقع',devices:'الأجهزة',users:'المستخدمون'};
const features={certificates:'الشهادات',invitations:'الدعوات',reports:'التقارير'};
// Decimal string arithmetic keeps every allowed safe integer exact, including
// three-decimal currencies at amounts where floating point division rounds.
function priceText(price){
  const digits=String(price.amount_minor).padStart(price.minor_unit_exponent+1,'0');
  const exponent=price.minor_unit_exponent;
  return (exponent?digits.slice(0,-exponent)+'.'+digits.slice(-exponent):digits)+' '+price.currency;
}
function planCard(plan){
  const d=plan.definition;
  return h('article',{class:'published-plan'},h('h2',{},d.name),
    h('p',{class:'plan-price'},h('bdi',{dir:'ltr'},priceText(d.price)),' / ',d.price.interval==='year'?'سنة':'شهر'),
    h('p',{class:'muted'},'الإصدار المنشور '+plan.version+' · '+plan.plan_code),
    h('h3',{},'الحدود'),h('dl',{},Object.entries(limits).map(([key,label])=>
      h('div',{},h('dt',{},label),h('dd',{},d.limits[key]===null?'غير محدود':String(d.limits[key]))))),
    h('h3',{},'المزايا'),h('ul',{},Object.entries(features).map(([key,label])=>
      h('li',{},label+' — '+(d.features[key]?'متاح':'غير مشمول')))),
    policyTerms(d),usagePolicyTerms(d),h('a',{class:'btn',href:'/account/plan-selection?'+new URLSearchParams({plan:plan.plan_code,version:String(plan.version)})},'اختيار الباقة'));
}
function planExplorer(cards) {
  const entries=[];
  const query=h('input',{type:'search',placeholder:'اسم الباقة أو رمزها','aria-label':'البحث في الباقات'});
  const period=h('select',{'aria-label':'دورة الفوترة'},
    h('option',{value:''},'جميع الدورات'),h('option',{value:'month'},'شهري'),h('option',{value:'year'},'سنوي'));
  const feature=h('select',{'aria-label':'الميزة المطلوبة'},h('option',{value:''},'جميع المزايا'),
    Object.entries(features).map(([key,label])=>h('option',{value:key},label)));
  const summary=h('p',{class:'muted',role:'status'});
  const comparison=h('div',{class:'plan-comparison'});
  const reset=button('مسح التصفية',()=>{query.value=period.value=feature.value='';filter();},'text-btn');
  const panel=h('section',{class:'plan-explorer',hidden:true,'aria-label':'استكشاف الباقات'},
    h('div',{class:'plan-filters'},query,period,feature,reset),summary,comparison);
  function filter(){
    const needle=query.value.trim().toLowerCase();
    let count=0;
    for(const {plan,card} of entries){
      const d=plan.definition;
      card.hidden=!(d.name+' '+plan.plan_code).toLowerCase().includes(needle)
        || Boolean(period.value && period.value!==d.price.interval)
        || Boolean(feature.value && !d.features[feature.value]);
      if(!card.hidden)count++;
    }
    const selected=entries.filter(entry=>entry.check.checked).length;
    summary.textContent=(count?'النتائج: '+count+' من '+entries.length+' باقات محمّلة':'لا توجد نتائج ضمن الباقات المحمّلة')
      +' · للمقارنة: '+selected+' من 3';
  }
  function compare(){
    const selected=entries.filter(entry=>entry.check.checked);
    for(const {check} of entries)check.disabled=selected.length===3&&!check.checked;
    comparison.replaceChildren();
    if(selected.length){
      const clear=button('إلغاء المقارنة',()=>{
        for(const {check} of entries)check.checked=false;
        compare();query.focus();
      },'text-btn');
      comparison.append(h('div',{class:'actions'},h('strong',{},selected.length===1?'اختر باقة أخرى للمقارنة':'مقارنة الباقات'),clear));
    }
    if(selected.length>=2){
      const row=(label,value)=>h('tr',{},h('th',{scope:'row'},label),selected.map(({plan})=>h('td',{},value(plan.definition))));
      const table=h('table',{'aria-label':'مقارنة الباقات المحددة'},
        h('thead',{},h('tr',{},h('th',{scope:'col'},'الباقة'),selected.map(({plan})=>h('th',{scope:'col'},plan.definition.name)))),
        h('tbody',{},row('السعر',d=>h('bdi',{dir:'ltr'},priceText(d.price))),
          row('الفوترة',d=>d.price.interval==='year'?'سنوية':'شهرية'),
          Object.entries(limits).map(([key,label])=>row(label,d=>d.limits[key]===null?'غير محدود':String(d.limits[key]))),
          Object.entries(features).map(([key,label])=>row(label,d=>d.features[key]?'متاح':'غير مشمول'))));
      comparison.append(h('div',{class:'plan-table',tabindex:0,role:'region','aria-label':'جدول مقارنة الباقات'},table));
    }
    filter();
  }
  query.addEventListener('input',filter);
  period.addEventListener('change',filter);
  feature.addEventListener('change',filter);
  return {panel,append(plans){
    for(const plan of plans){
      const card=planCard(plan);
      const check=h('input',{type:'checkbox','aria-label':'مقارنة '+plan.definition.name,onchange:compare});
      card.prepend(h('label',{class:'compare-choice'},check,'أضف للمقارنة'));
      entries.push({plan,card,check});
      cards.append(card);
    }
    panel.hidden=!entries.length;
    compare();
  }};
}
export async function publicPlansPage(){
  document.documentElement.dir='rtl';document.documentElement.lang='ar';
  document.title='الباقات المنشورة | إيفنتنا';
  document.head.append(h('link',{rel:'stylesheet',href:'/assets/public-plans.css'}));
  const cards=h('div',{class:'published-plans-grid'}),status=h('div',{'aria-live':'polite'}),actions=h('div',{class:'actions'});
  const explorer=planExplorer(cards);
  const main=h('main',{id:'main-content',class:'published-plans-main'},h('h1',{},'الباقات المنشورة'),
    h('p',{},'تعرف على أسعار الباقات ومزاياها وحدودها في أحدث إصدار منشور.'),
    h('p',{class:'plans-notice'},'اختيار الباقة ينتقل إلى تأكيد المالك بعد تسجيل الدخول. لا دفع تلقائي، وإنشاء الحساب لا يفعّل باقة تلقائيًا.'),explorer.panel,cards,status,actions);
  root.replaceChildren(h('a',{href:'#main-content',class:'skip-link'},'انتقل إلى المحتوى'),
    h('header',{class:'plans-header'},brand(),h('nav',{'aria-label':'التنقل العام'},
      h('a',{href:'/'},'الرئيسية'),h('a',{'data-session-link':'account',href:'/account/login'},'تسجيل الدخول'),h('a',{'data-session-link':'workspace',href:'/account/signup'},'إنشاء حساب'))),main);
  async function load(after=''){
    status.replaceChildren(h('p',{role:'status'},'جارٍ تحميل الباقات…'));
    actions.replaceChildren();cards.setAttribute('aria-busy','true');
    try{
      const result=await api('/api/public/commercial/plans?limit=20&after='+encodeURIComponent(after));
      explorer.append(result.plans);status.replaceChildren();
      if(!cards.children.length)status.append(h('div',{class:'empty-content'},h('p',{},'لا توجد باقات منشورة حاليًا.'),h('a',{class:'text-btn',href:'/help'},'الأسئلة الشائعة')));
      if(result.next_after)actions.append(button('عرض المزيد من الباقات',()=>load(result.next_after)));
    }catch{
      status.replaceChildren(h('p',{role:'alert'},'تعذر تحميل الباقات. تحقق من الاتصال وأعد المحاولة.'));
      actions.append(button('إعادة المحاولة',()=>load(after)));
    }finally{cards.setAttribute('aria-busy','false');}
  }
  await load();
}
