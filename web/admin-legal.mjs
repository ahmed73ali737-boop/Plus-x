import {h,api,field,selectField,check,button,modal,toast} from './ui.mjs';
import {policyText} from './legal-consent.mjs';

const actions=[['survey','الاستبيانات'],['poll','التصويت'],['feedback','التقييم والملاحظات'],['profile','بيانات التعريف'],['follow','طلبات التواصل']];
const channels=[['web','متصفح الويب'],['qr','رابط QR'],['kiosk','الكشك']];
export async function renderLegal({host,site,save,isActive=()=>true}){
  const initial=site.draft.legal_policy||{mode:'notice',actions:actions.map(x=>x[0]),channels:channels.map(x=>x[0])};
  const form=h('section',{class:'card form-card'}),mode=selectField('سياسة الاستلام',[['notice','عرض النص دون اشتراط موافقة إضافية'],['required','موافقة صريحة قبل استقبال المشاركات المحددة']],initial.mode);
  form.append(h('h2',{},'السياسة المنشورة وإثبات الموافقة'),h('p',{class:'notice'},'يبدأ أثر هذه الإعدادات عند نشر النسخة. عند تغيير السياسة، تبقى المشاركات المرفوضة بسبب الموافقة محفوظة على الجهاز لإعادة المراجعة. موافقة التواصل والتسويق لا تُستنتج من هذه الموافقة.'),mode.node);
  const texts={};
  for(const [key,label,limit] of [['privacy','الخصوصية بالعربية',1500],['terms_ar','شروط الاستخدام بالعربية',3000],['privacy_en','Privacy notice (English)',1500],['terms_en','Terms of use (English)',3000]]){texts[key]=field(label,'textarea',site.draft[key]||'',{maxlength:limit});form.append(texts[key].node);}
  const options=(title,items,selected)=>{const group=h('fieldset',{},h('legend',{},title)),entries=items.map(([key,label])=>({key,field:check(label,selected.includes(key))}));group.append(...entries.map(x=>x.field.node));form.append(group);return entries;};
  const selectedActions=options('المشاركات التي تتطلب الموافقة',actions,initial.actions),selectedChannels=options('قنوات الإدخال',channels,initial.channels);
  const channelScope=()=>{for(const item of selectedChannels){if(mode.input.value==='required')item.field.input.checked=true;item.field.input.disabled=mode.input.value==='required';}};
  mode.input.addEventListener('change',channelScope);channelScope();
  form.append(h('p',{class:'notice small'},'الموافقة الإلزامية تشمل الويب وQR والكشك. يبلّغ المتصفح عن مصدر الإدخال، ولذلك لا يسمح تغيير المصدر بإسقاط الموافقة.'));
  form.append(button('حفظ السياسة كمسودة',async()=>{
    const old=structuredClone(site.draft);
    site.draft.legal_policy={mode:mode.input.value,actions:selectedActions.filter(x=>x.field.input.checked).map(x=>x.key),channels:selectedChannels.filter(x=>x.field.input.checked).map(x=>x.key)};
    for(const [key,value] of Object.entries(texts))site.draft[key]=value.input.value;
    try{await save(site);}catch(error){site.draft=old;throw error;}
  }));host.append(form);
  const evidence=h('section',{class:'card form-card'},h('h2',{},'إثباتات الموافقة المستلمة'));
  host.append(evidence);let offset=0,epoch=0;
  async function load(){const request=++epoch,result=await api('/api/admin/sites/'+encodeURIComponent(site.id)+'/legal-consent?offset='+offset+'&limit=30');if(!isActive()||request!==epoch)return;
    evidence.replaceChildren(h('h2',{},'إثباتات الموافقة المستلمة'),h('p',{class:'muted'},'يثبت السجل النص المعروض والإقرار ووقت استلام الخادم. لا يثبت هوية الشخص، ولا ينشئ موافقات بأثر رجعي.'));
    if(!result.receipts.length)evidence.append(h('p',{},'لا توجد إثباتات ضمن هذه الصفحة. المشاركات السابقة لا تُحتسب موافقات تلقائيًا.'));
    for(const row of result.receipts)evidence.append(h('article',{class:'card mini'},h('strong',{},(actions.find(x=>x[0]===row.kind)?.[1]||row.kind)+' · '+row.source),h('p',{},'المحتوى '+row.content_version+' · السياسة '+row.policy_version+' · '+new Date(row.received_at).toLocaleString('ar-YE')),h('code',{},row.id),button('عرض النص المثبت',async()=>{const detail=await api('/api/admin/sites/'+encodeURIComponent(site.id)+'/legal-consent/'+encodeURIComponent(row.id));if(!isActive())return;modal('إثبات الموافقة',h('div',{},h('p',{},'استلمت الموافقة: '+detail.received_at),h('p',{},'بصمة السياسة: '+detail.policy_hash),policyText(detail.policy_snapshot)),true);},'text-btn')));
    const previous=button('السابق',async()=>{offset=Math.max(0,offset-30);await load();},'btn secondary');previous.disabled=offset===0;
    const next=button('التالي',async()=>{offset+=30;await load();},'btn secondary');next.disabled=result.receipts.length<30;
    evidence.append(h('div',{class:'actions'},previous,next));
  }
  await load();
}
