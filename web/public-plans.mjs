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
export async function publicPlansPage(){
  document.documentElement.dir='rtl';document.documentElement.lang='ar';
  document.title='الباقات المنشورة | إيفنتنا';
  document.head.append(h('link',{rel:'stylesheet',href:'/assets/public-plans.css'}));
  const cards=h('div',{class:'published-plans-grid'}),status=h('div',{'aria-live':'polite'}),actions=h('div',{class:'actions'});
  const main=h('main',{id:'main-content',class:'published-plans-main'},h('h1',{},'الباقات المنشورة'),
    h('p',{},'تعرف على أسعار الباقات ومزاياها وحدودها في أحدث إصدار منشور.'),
    h('p',{class:'plans-notice'},'اختيار الباقة ينتقل إلى تأكيد المالك بعد تسجيل الدخول. لا دفع تلقائي، وإنشاء الحساب لا يفعّل باقة تلقائيًا.'),cards,status,actions);
  root.replaceChildren(h('a',{href:'#main-content',class:'skip-link'},'انتقل إلى المحتوى'),
    h('header',{class:'plans-header'},brand(),h('nav',{'aria-label':'التنقل العام'},
      h('a',{href:'/'},'الرئيسية'),h('a',{href:'/account'},'حسابي'),h('a',{href:'/account/login'},'تسجيل الدخول'),h('a',{href:'/account/signup'},'إنشاء حساب'))),main);
  async function load(after=''){
    status.replaceChildren(h('p',{role:'status'},'جارٍ تحميل الباقات…'));
    actions.replaceChildren();cards.setAttribute('aria-busy','true');
    try{
      const result=await api('/api/public/commercial/plans?limit=20&after='+encodeURIComponent(after));
      cards.append(...result.plans.map(planCard));status.replaceChildren();
      if(!cards.children.length)status.append(h('div',{class:'empty-content'},h('p',{},'لا توجد باقات منشورة حاليًا.'),h('a',{class:'text-btn',href:'/help'},'الأسئلة الشائعة')));
      if(result.next_after)actions.append(button('عرض المزيد من الباقات',()=>load(result.next_after)));
    }catch{
      status.replaceChildren(h('p',{role:'alert'},'تعذر تحميل الباقات. تحقق من الاتصال وأعد المحاولة.'));
      actions.append(button('إعادة المحاولة',()=>load(after)));
    }finally{cards.setAttribute('aria-busy','false');}
  }
  await load();
}
