import {h,api,check,button,modal,toast} from './ui.mjs';
import {db,enqueue,sync,get} from './offline.mjs';

const kinds=new Set(['survey','poll','feedback','profile','follow']);
const retryCodes=new Set(['LEGAL_CONSENT_REQUIRED','LEGAL_POLICY_CHANGED']);
const kindLabels={survey:'الإجابات',poll:'التصويت',feedback:'التقييم أو الملاحظة',profile:'بيانات التعريف',follow:'طلب التواصل'};
export const isLegalRejection=error=>retryCodes.has(error);
const required=(policy,envelope)=>policy?.mode==='required'&&policy.actions.includes(envelope.kind)&&policy.channels.includes(envelope.source);

export function policyText(policy){
  const result=h('div',{class:'legal-policy-text'});
  for(const [key,label,lang] of [['privacy','الخصوصية','ar'],['terms_ar','شروط الاستخدام','ar'],['privacy_en','Privacy notice','en'],['terms_en','Terms of use','en']]){
    if(policy.texts?.[key])result.append(h('section',{lang,dir:lang==='ar'?'rtl':'ltr'},h('h4',{},label),h('p',{style:'white-space:pre-line'},policy.texts[key])));
  }
  return result;
}

function cachedPolicies(page,envelope){
  const policies=page.legal_policy?[page.legal_policy]:[];
  if(envelope.kind==='feedback'){
    const target=envelope.target.split(':')[0];
    if(target!==page.id){const other=target===page.event?.id?page.event:(page.agencies||[]).find(item=>item.id===target);if(other?.legal_policy)policies.push(other.legal_policy);}
  }
  return policies;
}

async function explicitConsent(policies,envelope){
  const active=policies.filter(policy=>required(policy,envelope));
  if(!active.length)return [];
  return new Promise((resolve,reject)=>{
    let accepted=false;
    const body=h('div',{},h('p',{},'راجع السياسة قبل إرسال '+(kindLabels[envelope.kind]||'المشاركة')+'. يمكنك إغلاق النافذة ومتابعة التصفح دون إرسالها.'),
      h('p',{class:'notice small'},'تُربط الموافقة بهذه المشاركة ونسخة السياسة. الموافقة التسويقية تبقى خيارًا منفصلًا في نموذج التواصل.'));
    const fields=active.map(policy=>{
      const field=check('أوافق صراحةً على السياسة المعروضة لهذه المشاركة مع '+policy.title+'.',false);
      body.append(h('section',{class:'card mini'},h('h3',{},policy.title),h('p',{class:'muted small'},'نسخة السياسة: '+policy.version+(policy.published_at?' · نشرت '+new Date(policy.published_at).toLocaleString('ar-YE'):'')),policyText(policy),field.node));
      return {policy,field};
    });
    const dialog=modal('مراجعة السياسة والموافقة',body,true);
    body.append(button('تأكيد الموافقة ومتابعة الإرسال',()=>{
      if(fields.some(item=>!item.field.input.checked))throw new Error('أكّد كل موافقة مطلوبة أو أغلق النافذة دون إرسال.');
      accepted=true;
      resolve(fields.map(({policy})=>({site_id:policy.site_id,version:policy.version,hash:policy.hash,accepted:true,language:'ar'})));
      dialog.close();
    }));
    dialog.addEventListener('close',()=>{if(!accepted)reject(new Error('لم تُرسل المشاركة؛ بقيت الموافقة غير مكتملة.'));},{once:true});
  });
}

export async function attachConsent(page,envelope,{refresh=false}={}){
  if(!kinds.has(envelope.kind))return envelope;
  const policies=refresh?(await api('/api/public/legal-context',{
    site_id:envelope.site_id,version:envelope.version,kind:envelope.kind,source:envelope.source,target:envelope.target
  })).policies:cachedPolicies(page,envelope);
  const consent=await explicitConsent(policies,envelope);
  const next={...envelope};delete next.legal_consent;
  if(consent.length)next.legal_consent=consent;
  return next;
}

async function replaceRejected(item,envelope){
  // Changing an unacknowledged request is forbidden. Only an explicit server
  // rejection may be reconsidered, with the original id and content preserved.
  const connection=await db();
  await new Promise((resolve,reject)=>{
    const tx=connection.transaction(['outbox','receipts'],'readwrite');
    const store=tx.objectStore('outbox'),request=store.get(item.id);let changed=false;
    request.onsuccess=()=>{
      const current=request.result;
      if(!current||current.status!=='rejected'||!isLegalRejection(current.error)||JSON.stringify(current.envelope)!==JSON.stringify(item.envelope)){tx.abort();return;}
      store.put({...current,status:'pending',error:undefined,envelope});tx.objectStore('receipts').delete(item.id);changed=true;
    };
    tx.oncomplete=()=>changed?resolve():reject(new Error('تغيّرت حالة المشاركة. حدّث القائمة أولًا.'));
    tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(new Error('تغيّرت حالة المشاركة؛ لم تُستبدل بياناتها.'));
  });
  await sync();
  return await get('receipts',item.id)||{id:item.id,status:'pending'};
}

export async function collectWithConsent(page,original,{onlineOnly=false}={}){
  let envelope=await attachConsent(page,original);
  const submit=async value=>onlineOnly?(await api('/api/collect',{items:[value]})).receipts[0]:enqueue(value);
  let receipt=await submit(envelope);
  if(receipt.status==='rejected'&&isLegalRejection(receipt.error)&&navigator.onLine){
    toast('تغيّرت سياسة الاستلام أو أصبحت الموافقة مطلوبة. راجع النص الحالي قبل إعادة الإرسال.');
    const renewed=await attachConsent(page,envelope,{refresh:true});
    receipt=onlineOnly?await submit(renewed):await replaceRejected({id:envelope.id,envelope},renewed);
  }
  return receipt;
}

export function legalRetryButton(item,onChanged=()=>{},context={}){
  if(!isLegalRejection(item.error))return null;
  if(item.envelope.site_id!==context.siteId||item.envelope.visitor_id!==context.visitorId||
      item.envelope.source==='kiosk'&&item.envelope.session_id!==context.sessionId){
    return h('p',{class:'muted small'},'تحتاج إعادة الموافقة إلى سياق الزائر الأصلي في الصفحة، وإلى جلسة الكشك الأصلية عند استخدامه. تبقى المشاركة محفوظة.');
  }
  return button('مراجعة السياسة وإعادة إرسال المشاركة',async()=>{
    if(!navigator.onLine)throw new Error('اتصل بالشبكة لعرض السياسة الحالية. المشاركة محفوظة.');
    const renewed=await attachConsent(null,item.envelope,{refresh:true});
    const receipt=await replaceRejected(item,renewed);
    if(receipt.status==='rejected')throw new Error(receipt.error);
    toast(receipt.status==='pending'?'حُفظت الموافقة الجديدة وتنتظر المشاركة المزامنة.':'تم استلام المشاركة بالموافقة الجديدة.');
    await onChanged();
  },'btn secondary small');
}
