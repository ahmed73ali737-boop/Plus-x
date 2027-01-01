import {h,api,button,field,download,msg} from './ui.mjs';
import {get,db,saveDeviceToken} from './offline.mjs';
import {deviceQueueBinding,manifestReadiness} from './guest.mjs';

const format='eventna-gate-v1',limit=8*1024*1024;
const encode=s=>new TextEncoder().encode(s);
const decode=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
function base64(bytes){
  let s='';
  for(let i=0;i<bytes.length;i+=8192)s+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(s);
}
function requireValid(ok){
  if(!ok)throw new Error('ملف غير صالح أو لا يخص هذه الفعالية والطرفية.');
}
async function binding(site){
  if(!globalThis.crypto?.subtle)throw new Error('النسخ المشفّر يتطلب اتصال HTTPS أو خادمًا محليًا آمنًا.');
  const token=(await get('bundles','device-auth'))?.data?.token;
  if(!token)throw new Error('اربط طرفية المشغّل أولًا. احتفظ برمز الربط الأصلي في مكان آمن.');
  const device=await deviceQueueBinding(token);
  return {token,device,event:site.id};
}
async function authorize(scope){
  const id=encodeURIComponent(scope.event);
  const [site,grants,response]=await Promise.all([
    api('/api/admin/sites/'+id),api('/api/admin/events/'+id+'/permissions'),
    fetch('/api/device/events/'+id+'/guest-manifest',{cache:'no-store',redirect:'error',
      headers:{'X-PulseX-Device-Token':scope.token},signal:AbortSignal.timeout(12000)})
  ]);
  if(!site.can_manage||!grants.permissions.includes('guests.checkin')||!response.ok)
    throw new Error('تعذّر تأكيد صلاحية المشرف أو الطرفية. لم تتغيّر البيانات.');
  const manifest=await response.json();
  requireValid(manifest.event_id===scope.event&&manifestReadiness(manifest).valid);
  return manifest;
}
async function cipher(scope,password,salt,iv,bytes,action){
  const material=await crypto.subtle.importKey('raw',encode(JSON.stringify([password,scope.token])),'PBKDF2',false,['deriveKey']);
  const key=await crypto.subtle.deriveKey({name:'PBKDF2',salt,iterations:600000,hash:'SHA-256'},
    material,{name:'AES-GCM',length:256},false,[action]);
  const additionalData=encode(JSON.stringify([format,location.origin,scope.event,scope.device]));
  return new Uint8Array(await crypto.subtle[action]({name:'AES-GCM',iv,additionalData},key,bytes));
}
function matches(row,scope){
  return row.event_id===scope.event&&row.device_binding===scope.device;
}
// Take the snapshot, or reconcile all records, in a single IndexedDB transaction.
// A concurrent receipt, re-pair or repeated import must never overwrite local work.
async function reconcile(scope,archive=null,apply=false){
  const connection=await db();
  return new Promise((resolve,reject)=>{
    const tx=connection.transaction(['bundles','checkin_outbox','checkin_receipts'],apply?'readwrite':'readonly');
    const queue=tx.objectStore('checkin_outbox'),receipts=tx.objectStore('checkin_receipts');
    const auth=tx.objectStore('bundles').get('device-auth'),pending=queue.getAll(),history=receipts.getAll();
    let result,failure;
    tx.oncomplete=()=>resolve(result);
    tx.onabort=()=>reject(failure||new Error('لم تكتمل العملية. تحقّق من مساحة التخزين وأعد المحاولة.'));
    history.onsuccess=()=>{
      try{
        requireValid(auth.result?.data?.token===scope.token);
        const rows=new Map(pending.result.map(r=>[r.id,r])),done=new Map(history.result.map(r=>[r.id,r]));
        if(!archive){
          result={created:new Date().toISOString(),
            scans:pending.result.filter(r=>matches(r,scope)&&r.status==='pending'&&!done.has(r.id)),
            reviews:history.result.filter(r=>matches(r,scope)&&r.review_id&&r.review_pending&&!r.reviewed_at)};
          return;
        }
        result={added:0,skipped:0};
        for(const row of archive.scans){
          if(rows.has(row.id)||done.has(row.id)){result.skipped++;continue;}
          if(apply)queue.add({...row,restored:true});
          result.added++;
        }
        for(const row of archive.reviews){
          const local=done.get(row.id);
          if(rows.has(row.id)||local&&(local.reviewed_at||local.review_pending||local.review_id!==row.review_id||!matches(local,scope))){
            result.skipped++;continue;
          }
          if(apply)receipts.put(local?{...local,review_pending:true}:row);
          result.added++;
        }
      }catch(error){failure=error;tx.abort();}
    };
  });
}
function validate(data,scope,manifest){
  requireValid(Array.isArray(data.scans)&&Array.isArray(data.reviews)&&Number.isFinite(Date.parse(data.created)));
  const ids=new Set();
  function check(row,checkpoint){
    requireValid(matches(row,scope)&&typeof row.id==='string'&&row.id.length>0&&!ids.has(row.id));
    ids.add(row.id);
    if(manifest.allowed_checkpoints&&!manifest.allowed_checkpoints.includes(checkpoint))
      throw new Error('تشمل النسخة نقطة لم تعد مخوّلة لهذه الطرفية. راجع المشرف قبل الاستعادة.');
  }
  for(const row of data.scans){
    const p=row.payload;
    requireValid(row.status==='pending'&&row.id===p?.scan_id&&p.mode===p.direction&&['entry','exit'].includes(p.mode)
      &&typeof p.guest_number==='string'&&Number.isFinite(Date.parse(p.client_time)));
    check(row,p.checkpoint);
  }
  for(const row of data.reviews){
    requireValid(row.review_pending===true&&!row.reviewed_at&&typeof row.review_id==='string'&&!!row.review_id);
    check(row,row.checkpoint);
  }
  requireValid(ids.size>0);
}
async function readFile(file,password,scope){
  if(!file||!file.size||file.size>limit)throw new Error('اختر ملف بوابة مشفّرًا لا يتجاوز ٨ ميغابايت.');
  try{
    const packet=JSON.parse(await file.text());
    requireValid(packet.format===format);
    const salt=decode(packet.salt),iv=decode(packet.iv);
    requireValid(salt.length===16&&iv.length===12);
    const plain=await cipher(scope,password,salt,iv,decode(packet.data),'decrypt');
    return JSON.parse(new TextDecoder().decode(plain));
  }catch{throw new Error('تعذّر فتح النسخة. راجع كلمة المرور والملف والفعالية ورمز الطرفية الأصلي.');}
}
export function gateBackupPanel(site){
  const output=h('p',{role:'status','aria-live':'polite'});
  const secret=field('كلمة مرور النسخة','password','',{minlength:12,maxlength:200,autocomplete:'new-password'});
  const picker=field('ملف الاستعادة','file','',{accept:'.json,application/json'});
  const fileLabel=h('span',{},'لم يُحدّد ملف');
  picker.node.hidden=true;
  picker.input.addEventListener('change',()=>{fileLabel.textContent=picker.input.files[0]?.name||'لم يُحدّد ملف';});
  const browse=h('div',{class:'gate-backup-file'},picker.node,h('button',{type:'button',class:'text-btn',onclick:()=>picker.input.click()},'اختيار ملف الاستعادة'),fileLabel);
  const summary=h('p',{class:'muted small'});
  const controls=h('fieldset',{class:'gate-archive-controls'});
  let staged;
  function reset(){staged=null;commit.hidden=true;output.textContent='';}
  async function run(task){
    controls.disabled=true;
    output.textContent='جارٍ التحقق…';
    try{await task();}catch(e){reset();output.textContent=msg(e);}
    finally{controls.disabled=false;}
  }
  function password(){
    if(secret.input.value.trim().length<12)throw new Error('استخدم كلمة مرور للنسخة من ١٢ محرفًا على الأقل.');
    return secret.input.value;
  }
  const create=button('تنزيل نسخة مشفّرة',()=>run(async()=>{
    reset();
    const pass=password(),scope=await binding(site);
    if(navigator.onLine)await authorize(scope);
    else{
      const cached=await get('guest_manifests',site.id);
      requireValid(cached?.token===scope.token&&cached.data?.event_id===site.id&&manifestReadiness(cached.data).valid);
    }
    const data=await reconcile(scope);
    if(!data.scans.length&&!data.reviews.length)throw new Error('لا توجد حركات أو تأكيدات معلّقة لهذه الطرفية في الفعالية.');
    const salt=crypto.getRandomValues(new Uint8Array(16)),iv=crypto.getRandomValues(new Uint8Array(12));
    const bytes=encode(JSON.stringify(data));
    if(bytes.length>limit*0.74)throw new Error('الطابور أكبر من حد الملف. راجع المشرف للمزامنة قبل النسخ.');
    const encrypted=await cipher(scope,pass,salt,iv,bytes,'encrypt');
    if(!controls.isConnected)return;
    download('eventna-gate-'+Date.now()+'.json',JSON.stringify({format,salt:base64(salt),iv:base64(iv),data:base64(encrypted)}));
    secret.input.value='';
    output.textContent='تم تجهيز النسخة · حركات '+data.scans.length+' · مراجعات '+data.reviews.length;
  }));
  const preview=button('فحص النسخة',()=>run(async()=>{
    reset();
    const pass=password(),scope=await binding(site);
    const data=await readFile(picker.input.files[0],pass,scope);
    const manifest=await authorize(scope);
    validate(data,scope,manifest);
    const stats=await reconcile(scope,data);
    output.textContent='نسخة '+new Date(data.created).toLocaleString('ar-YE')+' · حركات '+data.scans.length+
      ' · تأكيدات مراجعة '+data.reviews.length+' · ستُضاف '+stats.added+' · موجودة مسبقًا '+stats.skipped;
    secret.input.value='';
    if(stats.added){staged={data,device:scope.device};commit.hidden=false;}
  }),'btn secondary');
  const commit=button('استعادة إلى الطابور',()=>run(async()=>{
    const copy=staged;
    reset();
    if(!copy||!confirm('إضافة العمليات الناقصة فقط؟ ستتزامن من شاشة المسح عند الاتصال.')){output.textContent='لم تتغيّر البيانات.';return;}
    const scope=await binding(site);
    requireValid(copy.device===scope.device);
    validate(copy.data,scope,await authorize(scope));
    if(!controls.isConnected)return;
    const stats=await reconcile(scope,copy.data,true);
    output.textContent='تمت استعادة '+stats.added+' · تم تجاوز '+stats.skipped+' · افتح الماسح للمزامنة والمطابقة.';
    picker.input.value='';fileLabel.textContent='لم يُحدّد ملف';
    await refresh();
  }));
  commit.hidden=true;
  controls.append(secret.node,create,browse,preview,commit);
  controls.addEventListener('input',reset);
  const refresh=async()=>{
    try{
      const data=await reconcile(await binding(site));
      summary.textContent='حركات معلّقة '+data.scans.length+' · تأكيدات مراجعة معلّقة '+data.reviews.length;
    }catch(e){summary.textContent=msg(e);}
  };
  const original=field('رمز الطرفية الأصلي','password','',{autocomplete:'off',dir:'ltr'});
  const pairNote=h('p',{'aria-live':'polite'});
  const reconnect=button('التحقق وربط الطرفية',async()=>{
    pairNote.textContent='جارٍ التحقق…';
    reset();
    try{
      await saveDeviceToken(original.input.value,site.id);
      pairNote.textContent='تم التحقق من الطرفية وتجهيز سجل البوابة.';
      await refresh();
    }catch(e){pairNote.textContent=msg(e);}
    finally{original.input.value='';}
  },'btn secondary');
  const pair=h('details',{},h('summary',{class:'text-btn'},'ربط طرفية موجودة على هذا المتصفح'),
    h('p',{},'استخدم الرمز الصادر عند إنشاء الطرفية. الرمز الجديد لا يفتح نسخة طرفية أخرى.'),
    original.node,reconnect,pairNote);
  const panel=h('section',{class:'card gate-archive',id:'gate-archive'},h('h2',{},'نسخ طابور البوابة واستعادته'),
    h('p',{},site.draft.title),summary,button('تحديث الأعداد',refresh,'text-btn'),pair,
    h('p',{},'تشمل النسخة الحركات وتأكيدات المراجعة المعلّقة فقط. احتفظ بكلمة المرور ورمز ربط الطرفية الأصلي منفصلين. الاستعادة تتطلب اتصالًا وصلاحية الطرفية نفسها.'),
    controls,output,h('small',{},'أغلق شاشة المسح قبل الاستعادة. لن تُستبدل العمليات الموجودة أو الإيصالات السابقة.'));
  void refresh();
  return panel;
}
