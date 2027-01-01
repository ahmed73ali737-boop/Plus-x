import {icon} from './icons.mjs';
import {collectWithConsent,legalRetryButton} from './legal-consent.mjs';
import {sectionsMeta,snippet,route,sectionLink,itemLink} from './catalog.mjs';
import{newRequestKey,h,root,api,field,selectField,check,button,modal,toast,brand,media,msg,labels}from'./ui.mjs';
import{bundle,enqueue,prepare,status,backup,sync,activate,saveDeviceToken,deviceHeartbeat}from'./offline.mjs';
import{question,visible}from'./questions.mjs';
import{exhibitionExperience}from'./exhibition.mjs';
import{adMeasurementKey,campaignMeasurement,campaignVisible,initializeCampaignProjection,startCampaignRefresh}from'./public-campaigns.mjs';
const params=new URLSearchParams(location.search);let page,preview=params.has('preview'),kiosk=params.get('kiosk')==='1',source=kiosk?'kiosk':params.get('source')==='qr'?'qr':'web';let visitor,session;const timers=[];
const serviceTypes={service:'خدمة',product:'منتج',platform:'منصة',app:'تطبيق',solution:'حل',feature:'ميزة',package:'باقة',offer:'عرض'};
const participationTypes={exhibitor:'عارض',sponsor:'راعٍ',partner:'شريك',speaker:'متحدث / جهة',media:'إعلام',vendor:'مزود'};
const personRoles={owner:'مالك',manager:'مدير',member:'عضو',representative:'ممثل الجهة',staff:'فريق العمل',speaker:'متحدث'};
const peopleMeta={icon:'building',eyebrow:'MEET THE PEOPLE',description:'تعرّف على الأشخاص الذين اختارت جهاتهم إظهار بطاقاتهم التعريفية للجمهور.'};
const discoveryState=new Map();let contentStale=false,resultsBusy=false,peopleBusy=false,peopleRefreshPending=false,peopleUnavailable=false,publicNav,peopleWasAvailable=false;
function sectionMeta(key){return key==='people'?peopleMeta:sectionsMeta[key]||{};}
function publicRoute(hash=location.hash){
  const raw=String(hash||''),cut=raw.indexOf('?'),base=cut<0?raw:raw.slice(0,cut);
  const query=new URLSearchParams(cut<0?'':raw.slice(cut+1));
  const match=base.match(/^#person\/([^/]+)$/);
  if(match){try{return {type:'person',id:decodeURIComponent(match[1]),query};}catch{return {type:'missing',query};}}
  return {...route(base),query};
}
function personLink(id){return '#person/'+encodeURIComponent(id);}
function normalizedSearch(value){return String(value||'').normalize('NFKC').toLocaleLowerCase('ar').replace(/[\u064b-\u065f\u0670\u0640]/g,'').replace(/[أإآٱ]/g,'ا').replace(/ى/g,'ي').replace(/\s+/g,' ').trim();}
function matchesSearch(value,query){const text=normalizedSearch(value);return normalizedSearch(query).split(' ').filter(Boolean).every(word=>text.includes(word));}
function serviceType(r){return Object.hasOwn(serviceTypes,r.subtype)?r.subtype:'service';}
function serviceLabel(r){return serviceTypes[serviceType(r)];}
function sessionLine(r){
  if(r.kind!=='session'||(!r.room&&!r.speakers?.length))return null;
  return h('p',{class:'public-session-info'},r.room?h('strong',{},r.room):null,
    r.speakers?.length?h('span',{},r.speakers.join('، ')):null);
}
function recordBadges(r){return h('div',{class:'record-badges'},r.kind==='service'?h('span',{class:'tag'},serviceLabel(r)):null,r.tag?h('span',{class:'tag'},r.tag):r.kind!=='service'?h('span',{class:'tag'},labels[r.kind]||'اكتشف'):null);}
function discoveryKey(key){return 'px-public-discovery:'+page.id+':'+key;}
function readDiscovery(key){
  const current=publicRoute(),cacheKey=discoveryKey(key);let saved=discoveryState.get(cacheKey);
  if(!saved){try{saved=JSON.parse(sessionStorage.getItem(cacheKey)||'null');}catch{}}
  if(current.type==='section'&&current.key===key&&(current.query.has('q')||current.query.has('type')))saved={q:current.query.get('q')||'',type:current.query.get('type')||''};
  return {q:String(saved?.q||'').slice(0,120),type:String(saved?.type||'').slice(0,64)};
}
function discoveryQuery(state){const query=new URLSearchParams();if(state.q)query.set('q',state.q);if(state.type)query.set('type',state.type);return query.size?'?'+query.toString():'';}
function rememberDiscovery(key,state,updateURL=false){
  discoveryState.set(discoveryKey(key),{...state});try{sessionStorage.setItem(discoveryKey(key),JSON.stringify(state));}catch{}
  const current=publicRoute();if(updateURL&&current.type==='section'&&current.key===key)history.replaceState(history.state,'',sectionLink(key)+discoveryQuery(state));
}
function sectionHref(key){return sectionLink(key)+discoveryQuery(readDiscovery(key));}
function directory({key,items,label,searchLabel,searchText,render,filterLabel='التصنيف',filterOptions=[],filterValue=()=>'',empty='لا توجد مواد منشورة في هذا الدليل حاليًا.'}){
  if(!items.length)return h('div',{class:'empty-content'},icon(sectionMeta(key).icon||'search'),h('p',{},empty));
  const events=key==='events';
  const state=readDiscovery(key),allowed=new Set(filterOptions.map(([value])=>value));if(state.type&&!allowed.has(state.type))state.type='';
  const search=field(searchLabel,'search',state.q,{maxlength:120,autocomplete:'off',placeholder:events?'اسم الفعالية أو المكان…':'اكتب كلمة أو أكثر…'});
  const select=filterOptions.length?selectField(filterLabel,[['',events?'جميع المواعيد':'كل التصنيفات'],...filterOptions],state.type):null;
  const summary=h('p',{class:'directory-summary muted small',role:'status','aria-live':'polite','aria-atomic':'true'});
  const results=h('div',{class:'grid three directory-results'});
  const reset=button('مسح البحث والتصفية',()=>{state.q='';state.type='';search.input.value='';if(select)select.input.value='';draw(true);search.input.focus();},'text-btn');
  const controls=h('div',{class:'directory-controls',role:'search','aria-label':label},search.node,select?.node,reset);
  if(events){
    search.node.prepend(icon('search',21));
    select.node.prepend(icon('calendar',21));
  }
  function draw(persist=false){
    const selected=items.filter(item=>(!state.type||filterValue(item)===state.type)&&matchesSearch(searchText(item),state.q));
    results.replaceChildren(...(selected.length?selected.map(render):[h('div',{class:'empty-content directory-empty'},h('div',{},h('strong',{},'لا توجد نتائج مطابقة'),h('p',{class:'muted'},'جرّب كلمة أخرى أو امسح التصفية لعرض المواد المنشورة.')))]));
    summary.textContent=events?`النتائج: ${selected.length} من ${items.length}`:`${selected.length} من ${items.length} عنصر منشور`;
    reset.hidden=!state.q&&!state.type;rememberDiscovery(key,state,persist);
  }
  search.input.addEventListener('input',()=>{state.q=search.input.value.slice(0,120);draw(true);});
  select?.input.addEventListener('change',()=>{state.type=select.input.value;draw(true);});draw();
  return h('div',{class:'public-directory','data-directory':key},controls,summary,results);
}
function safePublicPeople(){return navigator.onLine!==false&&!page.offline&&!peopleUnavailable&&Array.isArray(page.people)?page.people.filter(p=>p&&typeof p.id==='string'&&typeof p.name==='string'&&p.name.trim()):[];}
function personPath(person){const path=String(person.detail_path||'');return path.startsWith('/')&&!path.startsWith('//')?path:pathFor(page)+personLink(person.id);}
function publicShareLink(path){const url=new URL(path,location.origin);url.search='';return url.href;}
function shareControl(path,label){return button('نسخ رابط '+label,async()=>{const link=publicShareLink(path);try{if(!navigator.clipboard?.writeText)throw new Error('clipboard');await navigator.clipboard.writeText(link);toast('نُسخ الرابط.');}catch{const value=field('الرابط العام','url',link,{readonly:true,dir:'ltr'});modal('رابط '+label,h('div',{},h('p',{},'يمكنك نسخ الرابط التالي ومشاركته.'),value.node));value.input.select();}},'btn secondary small');}
function coverMedia(config,className='about-image',title=config.title||'المحتوى التعريفي'){
  if(!config.cover)return null;
  const wrapper=h('div',{class:'public-cover '+(config.cover_type==='video'?'public-cover-video':'public-cover-image')});
  const fallback=h('p',{class:'media-unavailable',hidden:true,role:'status'},config.cover_type==='video'?'تعذر تحميل فيديو التعريف. يمكنك متابعة قراءة المحتوى.':'تعذر تحميل الصورة التعريفية.');
  const cover=config.cover==='/media/venue-demo.svg'?'/assets/media/expo.webp':config.cover;
  const element=config.cover_type==='video'?h('video',{class:className,src:config.cover,controls:true,preload:'metadata',playsinline:true,'aria-label':'فيديو تعريفي · '+title},'متصفحك لا يدعم تشغيل الفيديو.'):h('img',{src:cover,alt:title,class:className,loading:'lazy'});
  element.addEventListener('error',()=>{element.hidden=true;fallback.hidden=false;});wrapper.append(element,fallback);return wrapper;
}
function darkColor(value){const hex=String(value||'').replace('#','');if(!/^[\da-f]{6}$/i.test(hex))return false;return [.2126,.7152,.0722].reduce((sum,weight,index)=>sum+weight*parseInt(hex.slice(index*2,index*2+2),16)/255,0)<.45;}
function logoSource(config,context){
  // These brand surfaces have fixed backgrounds; browser preference alone must
  // not select a light mark for a surface that remains light.
  const fixedDark=context==='header'&&['rts_tech','tharawat_finance'].includes(config.template)||context==='footer'&&config.template==='rts_tech';
  const fixedLight=context==='footer'&&['easy_finance','tharawat_finance'].includes(config.template);
  const dark=context==='hero'?darkColor(config.secondary||'#0F3D46'):fixedDark||context==='header'&&document.documentElement.dataset.appearance==='dark'||!fixedLight&&darkColor(config.surface||'#FFFFFF');
  return dark?(config.logo_dark||config.logo):config.logo;
}
function siteLogo(config,className,context='header'){
  if(!config.logo&&!config.logo_dark)return null;const source=logoSource(config,context);
  const mark=h('span',{class:'brand-logo-fallback',hidden:true,'aria-label':config.title},String(config.title||'إيفنتنا').trim().slice(0,1));
  const picture=h('picture',{class:'public-logo'});
  const img=h('img',{src:source||undefined,alt:'شعار '+config.title,class:className,'data-logo-context':context,hidden:!source,onerror:()=>{img.hidden=true;mark.hidden=false;}});mark.hidden=!!source;picture.append(img,mark);return picture;
}
function refreshPublicLogos(){for(const img of document.querySelectorAll('[data-logo-context]')){const source=logoSource(page.config,img.dataset.logoContext),mark=img.parentElement.querySelector('.brand-logo-fallback');if(source&&img.getAttribute('src')!==source){img.src=source;img.hidden=false;mark.hidden=true;}else if(!source){img.hidden=true;mark.hidden=false;}}}
function applyPublicIcon(){const link=document.querySelector('link[rel="icon"]');if(!link)return;link.href=page.config.favicon||'/assets/eventna-icon.svg';if(page.config.favicon)link.removeAttribute('type');else link.type='image/svg+xml';}
function identity(){const event=page.event_id||page.id;const key='px-visitor-'+event;if(kiosk){visitor=sessionStorage.getItem('px-kiosk-visitor')||crypto.randomUUID();sessionStorage.setItem('px-kiosk-visitor',visitor);}else{visitor=localStorage.getItem(key)||crypto.randomUUID();localStorage.setItem(key,visitor);}const sk='px-session-'+page.id;session=sessionStorage.getItem(sk)||crypto.randomUUID();sessionStorage.setItem(sk,session);}
export function pathFor(p){
  if(p.kind==='platform')return '/';
  if(p.kind==='event')return '/e/'+encodeURIComponent(p.slug);
  const parent=p.event?.slug||p.event_slug;
  return parent?'/e/'+encodeURIComponent(parent)+'/p/'+encodeURIComponent(p.slug):location.pathname;
}
async function send(kind,payload={},target=''){if(preview){toast('معاينة فقط — لم تُحفظ بيانات ولم تتغير نتائج الجمهور.');return{status:'preview'};}if(contentStale)throw new Error('تغيّر المحتوى المنشور. حمّل النسخة الحالية قبل إرسال مشاركة جديدة.');const envelope={id:crypto.randomUUID(),site_id:page.id,version:page.version,kind,visitor_id:visitor,session_id:session,source,target,payload,client_time:new Date().toISOString()};let r;
const onlineOnly=['profile','follow'].includes(kind);if(onlineOnly&&!navigator.onLine)throw new Error('لا تُحفظ بيانات التواصل على التاب أثناء الانقطاع. أكمل التصفح دونها.');r=await collectWithConsent(page,envelope,{onlineOnly});
if(r.status==='rejected')throw new Error(r.error);if(!kind.startsWith('ad_'))toast(r.status==='pending'?'حُفظ على هذا الجهاز، وينتظر المزامنة.':'تم استلام مشاركتك. شكرًا لك!');return r;}
function openSitePolicies(){
  const body=h('div');
  for(const [key,label,language] of [
    ['privacy','الخصوصية','ar'],['privacy_en','Privacy notice','en'],
    ['terms_ar','شروط الاستخدام','ar'],['terms_en','Terms of use','en']
  ]){
    const value=page.config[key];
    if(value)body.append(h('section',{lang:language,dir:language==='ar'?'rtl':'ltr'},
      h('h3',{},label),h('p',{style:'white-space:pre-line'},value)));
  }
  body.append(h('p',{},'يمكن تصفح المحتوى والتفاعل دون إدخال الاسم والهاتف. الموافقة على المتابعة منفصلة.'));
  if(!preview&&page.version)body.append(h('small',{},'إصدار المحتوى المنشور: '+page.version));
  modal('الخصوصية والموافقة',body);
}
function welcome(){if(!page.config.welcome||preview||sessionStorage.getItem('welcomed-'+session))return;let step=0;const answers={};const content=h('div');const dialog=modal('أهلًا بك · الدخول متاح دون بيانات',content);const finish=()=>{sessionStorage.setItem('welcomed-'+session,'1');dialog.close();};function draw(){content.replaceChildren(h('p',{class:'muted'},'نرحّب بمشاركتك. كل البيانات التالية اختيارية، ويمكنك التخطي في أي وقت.'));if(step<3){const labels=[['phone','رقم الهاتف','tel'],['name','الاسم','text'],['job','العمل أو الجهة','text']];const[k,l,t]=labels[step];const f=field(l,t,answers[k]||'',{autocomplete:'off',maxlength:120});content.append(h('div',{class:'step-label'},`خطوة ${step+1} من 3 · اختيارية`),f.node,h('div',{class:'actions'},button('التالي',()=>{answers[k]=f.input.value;step++;draw();}),button('تخطي هذه الخطوة',()=>{step++;draw();},'btn secondary')),button('الدخول دون بيانات',finish,'text-btn'));}else{const consent=check('أوافق على مشاركة البيانات التي أدخلتها مع هذه الجهة للرد عليّ.');const marketing=check('أرغب باستقبال متابعة تسويقية — اختياري ومنفصل.');content.append(h('p',{},page.config.privacy),button('عرض سياسة الموقع وشروط الاستخدام',openSitePolicies,'text-btn'),consent.node,marketing.node,h('div',{class:'actions'},button('حفظ البيانات والدخول',async()=>{if(!consent.input.checked)throw new Error('يمكنك الدخول دون بيانات، أو الموافقة على مشاركتها.');if(!Object.values(answers).some(Boolean)){finish();return;}await send('profile',{...answers,consent:true,marketing:marketing.input.checked});finish();}),button('الدخول دون حفظ',finish,'btn secondary')));}}draw();}
function feedback(target,title,criteria=page.config.rating_criteria||[]){
 const targetId=String(target).split(':')[0],ratingScope=targetId===page.id?page.config:targetId===page.event?.id?page.event.config:(page.agencies||[]).find(agency=>agency.id===targetId);
 if(Array.isArray(ratingScope?.rating_criteria))criteria=ratingScope.rating_criteria;
 const targetVersion=targetId===page.id?page.version:targetId===page.event?.id?page.event.version:ratingScope?.version;
 const weighted=ratingScope?.rating_scoring==='weighted';
 const values={},moodLabels=['','ضعيف','مقبول','جيد','ممتاز','استثنائي'];
 const body=h('div',{class:'rating-experience'},
   h('div',{class:'rating-experience-head'},
     h('span',{class:'rating-kicker'},'YOUR VOICE / رأيك يهم'),
     h('h3',{},'قيّم تجربتك بلمسة واحدة'),
     h('p',{class:'muted'},'اختر ما يعكس تجربتك. الملاحظات خاصة بالإدارة ولا تُنشر تلقائيًا.')
   )
 );
 if(weighted)body.append(h('p',{class:'muted small rating-scoring-note'},'يُحسب الملخص المرجح للتقييم المكتمل لجميع المعايير، وفق الأوزان المبينة. يمكنك إرسال تقييم جزئي؛ تبقى درجاته ضمن متوسطات المعايير ولا يدخل الملخص المرجح.'));
 for(const c of(criteria.length?criteria:[{key:'overall',label:'التقييم العام',weight:100}])){
  const mood=h('span',{class:'rating-mood','aria-live':'polite'},'لم يتم الاختيار');
  const row=h('div',{class:'rating-row rating-criterion'},h('div',{class:'rating-row-head'},h('strong',{},c.label),weighted&&Number.isFinite(c.weight)?h('small',{class:'muted rating-weight'},'الوزن: '+formatFactNumber(c.weight)):null,mood));
  const stars=h('div',{class:'star-picker',role:'group','aria-label':c.label});
  for(let i=1;i<=5;i++){
   const b=h('button',{type:'button',class:'star-choice','aria-label':`${i} من 5 · ${moodLabels[i]}`,'aria-pressed':'false',onclick:()=>{
    values[c.key]=i;mood.textContent=moodLabels[i];
    for(const x of stars.children){const on=Number(x.dataset.value)<=i;x.classList.toggle('selected',on);x.setAttribute('aria-pressed',String(Number(x.dataset.value)===i));}
   }},'★');
   b.dataset.value=String(i);stars.append(b);
  }
  row.append(stars);body.append(row);
 }
 const note=field('ملاحظة — اختيارية','textarea','',{maxlength:2000,placeholder:'ما الذي أعجبك؟ وما الذي تتمنى تحسينه؟'});
 note.node.classList.add('rating-note');
 body.append(note.node);
 const d=modal('تقييم '+title,body);
 body.append(h('div',{class:'rating-submit'},button('إرسال التقييم',async()=>{
  if(!Object.keys(values).length&&!note.input.value.trim())throw new Error('اختر تقييمًا أو اكتب ملاحظة أولًا.');
  await send('feedback',{rating:values.overall||null,criteria:values,note:note.input.value.trim(),...(Number.isInteger(targetVersion)?{expected_target_version:targetVersion}:{})},target);d.close();
 },'btn rating-submit-btn')));
}
function contactForm(){const body=h('div',{},h('p',{class:'muted'},'اختر وسيلة مناسبة واترك ما يكفي فقط للتواصل معك.'));const fields={};for(const[k,l,t]of[['name','الاسم','text'],['phone','الهاتف','tel'],['email','البريد الإلكتروني','email'],['job','العمل / الجهة','text'],['message','كيف يمكننا مساعدتك؟','textarea']]){fields[k]=field(l,t);body.append(fields[k].node);}const preferred=selectField('أفضل وسيلة للتواصل',[['any','أي وسيلة متاحة'],['phone','اتصال هاتفي'],['whatsapp','واتساب'],['email','بريد إلكتروني']],'any');const consent=check('أوافق على مشاركة البيانات التي أدخلتها مع هذه الجهة لغرض التواصل فقط.');const marketing=check('أوافق بشكل منفصل على متابعة العروض والتحديثات.');const d=modal('طلب تواصل',body);body.append(preferred.node,button('عرض سياسة الموقع وشروط الاستخدام',openSitePolicies,'text-btn'),consent.node,marketing.node,button('إرسال طلب التواصل',async()=>{if(!consent.input.checked)throw new Error('CONTACT_CONSENT_REQUIRED');if(!fields.phone.input.value&&!fields.email.input.value&&!fields.message.input.value)throw new Error('أدخل هاتفًا أو بريدًا أو رسالة حتى نعرف كيف نتواصل معك.');await send('follow',{...Object.fromEntries(Object.entries(fields).map(([k,f])=>[k,f.input.value])),preferred_channel:preferred.input.value,consent:true,marketing:marketing.input.checked});d.close();}));}
function card(r,scope=page.id){const c=h('article',{class:'card'},media(r),h('div',{class:'card-body'},recordBadges(r),h('h3',{},r.title),sessionLine(r),r.start||r.end?h('p',{class:'muted small'},scheduleRange(r.start,r.end)):null,h('p',{},r.body)));const actions=h('div',{class:'actions'},h('a',{class:'section-link',href:itemLink(scope,r.code)},'عرض التفاصيل',icon('arrow',17)));if(r.url)actions.append(h('a',{class:'text-btn',href:r.url,target:'_blank',rel:'noopener noreferrer'},'استعرض المزيد ←'));if(['participant','sponsor','session','place','service'].includes(r.kind))actions.append(button('قيّم / أضف ملاحظة',()=>feedback(scope+':'+r.code,r.title,page.config.rating_criteria||[]),'text-btn'));c.lastChild.append(actions);return c;}
const adSeen=new Set();let adObserver,stopCampaignRefresh;
function ad(r){
 const format=textAdFormat(r.display||r.format||'spotlight');
 const c=h('aside',{class:'advert advert-'+format,'data-ad':r.code,'aria-label':'إعلان: '+r.title},
   h('span',{class:'ad-label'},'إعلان'),
   h('div',{class:'ad-media-wrap'},media(r,'ad-media')),
   h('div',{class:'ad-copy'},h('span',{class:'ad-kicker'},r.tag||'محتوى مميز'),h('h3',{},r.title),h('p',{},r.body))
 );
 c._pxAdRecord=r;
 if(r.url)c.append(h('a',{class:'btn small ad-cta',href:r.url,target:'_blank',rel:'noopener noreferrer',onclick:event=>{if(!c.isConnected||!publicRecord(r)){event.preventDefault();return;}send('ad_click',campaignMeasurement(r),r.code).catch(()=>{});}},'اكتشف العرض',icon('arrow',16)));
 if(!preview){adObserver??=new IntersectionObserver(entries=>{for(const e of entries){if(!e.isIntersecting||e.intersectionRatio<.5)continue;const record=e.target._pxAdRecord,key=adMeasurementKey(record);if(adSeen.has(key))continue;const t=setTimeout(()=>{const rect=e.target.getBoundingClientRect();if(e.target.isConnected&&publicRecord(record)&&rect.top<innerHeight*.75&&rect.bottom>innerHeight*.25&&!document.hidden){adSeen.add(key);send('ad_view',campaignMeasurement(record),record.code).catch(()=>{});}},1000);timers.push(t);}},{threshold:[.5]});adObserver.observe(c);}
 return c;
}
function textAdFormat(raw){const v=String(raw||'').toLowerCase().replace(/[^a-z0-9_-]/g,'');return ['banner','spotlight','visual','compact'].includes(v)?v:'spotlight';}
function enabled(r){if(!r.enabled||!campaignVisible(r,page,source,{preview}))return false;if(r.campaign&&!preview)return true;const now=Date.now();return(!r.start||Date.parse(r.start)<=now)&&(!r.end||Date.parse(r.end)>now);}
function publicRecord(r){return !!r.enabled&&campaignVisible(r,page,source,{preview})&&(!['offer','ad'].includes(r.kind)||enabled(r));}
function factNumber(value){if(typeof value==='number')return Number.isFinite(value)?value:null;if(typeof value!=='string'||!value.trim())return null;const result=Number(value);return Number.isFinite(result)?result:null;}
function formatFactNumber(value){return new Intl.NumberFormat('ar-YE',{maximumSignificantDigits:17}).format(value);}
function formatFactPercentage(ratio){const percent=ratio*100,rounded=Math.round(percent*100)/100;if(percent>0&&rounded===0)return 'أقل من ٠٫٠١٪';if(percent<100&&rounded===100)return 'أكثر من ٩٩٫٩٩٪';return (Math.abs(rounded-percent)>1e-10?'≈ ':'')+new Intl.NumberFormat('ar-YE',{maximumFractionDigits:2}).format(rounded)+'٪';}
function factSeries(record){if(!Array.isArray(record.series)||record.series.length<2||record.series.length>24)return [];return record.series.every(p=>p&&typeof p.label==='string'&&p.label.trim()&&factNumber(p.value)!==null)?record.series.map(p=>({label:p.label,value:factNumber(p.value)})):[];}
function svgElement(name,attrs={},children=[]){const node=document.createElementNS('http://www.w3.org/2000/svg',name);for(const [key,value]of Object.entries(attrs))node.setAttribute(key,String(value));node.append(...children);return node;}
function seriesTable(series,unit){
  const rows=series.map(point=>h('tr',{},h('th',{scope:'row'},point.label),h('td',{},formatFactNumber(point.value)+(unit?' '+unit:''))));
  return h('table',{class:'fact-data-table'},h('caption',{},'القيم المنشورة'+(unit?' · '+unit:'')),h('thead',{},h('tr',{},h('th',{scope:'col'},'البند'),h('th',{scope:'col'},'القيمة'))),h('tbody',{},...rows));
}
function trendFigure(record,series){
  const values=series.map(p=>p.value),minimum=Math.min(...values),maximum=Math.max(...values),span=maximum-minimum||1;
  const coordinates=series.map((p,i)=>({x:20+i*280/(series.length-1),y:maximum===minimum?70:120-(p.value-minimum)*100/span}));
  const difference=series.at(-1).value-series[0].value;
  const chart=svgElement('svg',{viewBox:'0 0 320 140',class:'fact-trend-chart','aria-hidden':'true',focusable:'false'},[
    svgElement('line',{x1:20,y1:120,x2:300,y2:120,stroke:'currentColor',opacity:'.2'}),
    svgElement('polyline',{points:coordinates.map(p=>`${p.x},${p.y}`).join(' '),fill:'none',stroke:'currentColor','stroke-width':3,'stroke-linejoin':'round'}),
    ...coordinates.map(p=>svgElement('circle',{cx:p.x,cy:p.y,r:3,fill:'currentColor'}))]);
  return h('figure',{class:'fact-figure'},chart,h('figcaption',{},h('strong',{},difference>0?'↑ زيادة ':difference<0?'↓ انخفاض ':'دون تغير بين أول وآخر نقطة ',difference===0?'':formatFactNumber(Math.abs(difference))+(record.unit?' '+record.unit:'')),h('p',{class:'muted small'},'النقاط بالترتيب المنشور، وبمسافات متساوية؛ المسافات لا تمثل مدة زمنية. المدى المعروض: '+formatFactNumber(minimum)+' — '+formatFactNumber(maximum)+'.')),seriesTable(series,record.unit));
}
function comparisonFigure(record,series){
  const minimum=Math.min(0,...series.map(p=>p.value)),maximum=Math.max(0,...series.map(p=>p.value)),range=maximum-minimum||1,zero=-minimum/range*100;
  const rows=series.map(p=>{const start=Math.min(0,p.value)-minimum,width=Math.abs(p.value)/range*100;return h('div',{class:'fact-comparison-row'},h('div',{class:'between'},h('span',{},p.label),h('strong',{},formatFactNumber(p.value)+(record.unit?' '+record.unit:''))),h('div',{class:'fact-comparison-track','aria-hidden':'true',style:'--zero:'+zero+'%'},h('span',{class:'fact-comparison-bar'+(p.value<0?' negative':''),style:'left:'+(start/range*100)+'%;width:'+width+'%'})));});
  return h('figure',{class:'fact-figure'},h('div',{class:'fact-comparison-chart'},rows),h('figcaption',{class:'muted small'},'مقارنة القيم المنشورة بالمقياس نفسه'+(record.unit?' · '+record.unit:'')+'؛ الخط يحدد الصفر.'),seriesTable(series,record.unit));
}
function timelineEntries(record){
  if(!Array.isArray(record.timeline)||!record.timeline.length||record.timeline.length>24)return [];
  return record.timeline.every(p=>p&&typeof p.title==='string'&&p.title.trim()&&typeof p.date==='string'&&Number.isFinite(Date.parse(p.date)))?[...record.timeline].sort((a,b)=>Date.parse(a.date)-Date.parse(b.date)):[];
}
function facts(records){return h('div',{class:'facts-grid'},records.map(r=>{
  const display=['number','text','bar','percentage','donut','trend','comparison','timeline'].includes(r.display)?r.display:'number';
  const article=h('article',{class:'fact fact-'+display},h('h3',{},r.title));const value=factNumber(r.value),maximum=factNumber(r.maximum),series=factSeries(r),timeline=timelineEntries(r);
  const scalar=()=>h('strong',{class:'fact-value'},value===null?'قيمة غير متاحة':formatFactNumber(value),r.unit?h('small',{},' '+r.unit):null);
  if(display==='text')article.append(h('p',{class:'fact-text preserve-lines'},r.body||'لا توجد تفاصيل نصية منشورة.'));
  else if(display==='timeline'&&timeline.length)article.append(h('ol',{class:'fact-timeline-list'},timeline.map(p=>h('li',{},h('time',{datetime:p.date},dateText(p.date)),h('strong',{},p.title),p.body?h('p',{class:'muted preserve-lines'},p.body):null))));
  else if((display==='trend'||display==='comparison')&&series.length)article.append(display==='trend'?trendFigure(r,series):comparisonFigure(r,series));
  else if(['bar','percentage','donut'].includes(display)&&value!==null&&maximum!==null&&maximum>0&&value>=0&&value<=maximum){
    const ratio=value/maximum,percentage=formatFactPercentage(ratio);
    if(display==='donut')article.append(h('div',{class:'fact-donut-chart',role:'img','aria-label':r.title+' · '+percentage,style:'--fact-ratio:'+(ratio*100)+'%'},h('strong',{},percentage)));
    else if(display==='percentage')article.append(h('strong',{class:'fact-value'},percentage));else article.append(scalar());
    if(display!=='donut')article.append(h('progress',{max:maximum,value,'aria-label':r.title+' · '+percentage}));
    article.append(h('p',{class:'muted small fact-denominator'},formatFactNumber(value)+' من '+formatFactNumber(maximum)+(r.unit?' '+r.unit:'')));
  }else{
    article.append(scalar());
    if(['trend','comparison','timeline'].includes(display))article.append(h('p',{class:'muted small'},'قيمة منشورة مفردة؛ لم تُنشر '+(display==='timeline'?'مراحل مؤرخة':display==='trend'?'سلسلة قيم لعرض الاتجاه':'قيم متعددة للمقارنة')+'.'));
    else if(['bar','percentage','donut'].includes(display))article.append(h('p',{class:'muted small'},'لا يمكن رسم نسبة: يلزم مقدار بين صفر والحد المنشور'+(maximum===null?'':' ('+formatFactNumber(maximum)+')')+'.'));
  }
  if(display!=='text'&&r.body)article.append(h('p',{class:'muted preserve-lines'},r.body));
  article.append(h('small',{class:'muted fact-source'},'المصدر: '+(r.source||'لم يحدد')));return article;
}));}
function surveyBlock(records){
 const groups=Object.groupBy(records,r=>r.form_id),wrap=h('div',{class:'stack'}),surveyMap=Object.fromEntries((page.config.surveys||[]).map(s=>[s.id,s]));
 for(const[id,qsRaw]of Object.entries(groups)){
  const qs=qsRaw.sort((a,b)=>a.order-b.order),meta=surveyMap[id]||{id,title:'استبيان',description:'شاركنا رأيك.',completion:'شكرًا لك، تم استلام إجاباتك.',presentation:'one_page',show_progress:true,submit_label:'إرسال الاستبيان'},inputs={};
  const body=h('form',{class:'survey card survey-experience survey-'+(meta.presentation||'one_page'),'data-form':id});
  const info=h('div',{class:'card-body survey-body'},h('div',{class:'survey-head'},h('span',{class:'eyebrow'},'استبيان تفاعلي'),h('span',{class:'survey-time'},qs.length<=4?'أقل من دقيقة':qs.length<=8?'حوالي دقيقتين':'بضع دقائق')),h('h3',{},meta.title),meta.description?h('p',{class:'muted'},meta.description):null);
  const progressText=h('p',{class:'survey-progress'},`${qs.length} أسئلة · الحقول المعلّمة * مطلوبة`),progressBar=h('progress',{class:'survey-step-progress',max:Math.max(1,qs.length),value:1});if(meta.show_progress!==false)info.append(progressText,progressBar);body.append(info);
  let step=0;const questionHost=h('div',{class:'survey-question-host','aria-live':'polite'});info.append(questionHost);
  function values(){return Object.fromEntries(Object.entries(inputs).map(([k,x])=>[k,x.get()]));}
  function visibleQuestions(){const vals=values();return qs.filter(q=>visible(q,vals));}
  function validateQuestion(q){const x=inputs[q.code],v=x.get();const missing=q.required&&(v===null||v===''||Array.isArray(v)&&!v.length);if(missing){x.node.classList.add('question-error');x.node.scrollIntoView({behavior:'smooth',block:'center'});toast('أكمل السؤال المطلوب أولًا.',true);return false;}x.node.classList.remove('question-error');return true;}
  function changed(){const vals=values();for(const q of qs)inputs[q.code].node.hidden=!visible(q,vals);if(meta.presentation==='stepper')drawStep();}
  for(const q of qs){const x=question(q,changed);inputs[q.code]=x;questionHost.append(x.node);}
  const controls=h('div',{class:'survey-controls'}),back=button('السابق',()=>{step=Math.max(0,step-1);drawStep();},'btn secondary'),next=button('التالي',()=>{const list=visibleQuestions();const q=list[step];if(q&&!validateQuestion(q))return;step=Math.min(list.length-1,step+1);drawStep();},'btn secondary'),submit=h('button',{type:'submit',class:'btn'},meta.submit_label||'إرسال الاستبيان');controls.append(back,next,submit);info.append(controls);
  function drawStep(){const list=visibleQuestions();if(!list.length)return;step=Math.max(0,Math.min(step,list.length-1));for(const q of qs)inputs[q.code].node.hidden=meta.presentation==='stepper'?q.code!==list[step].code:!visible(q,values());if(meta.presentation==='stepper'){back.hidden=step===0;next.hidden=step>=list.length-1;submit.hidden=step<list.length-1;if(meta.show_progress!==false){progressText.textContent=`السؤال ${step+1} من ${list.length}`;progressBar.max=list.length;progressBar.value=step+1;}}else{back.hidden=true;next.hidden=true;submit.hidden=false;if(meta.show_progress!==false){progressText.textContent=`${list.length} أسئلة · الحقول المعلّمة * مطلوبة`;progressBar.max=list.length;progressBar.value=list.length;}}}
  drawStep();
  body.addEventListener('submit',async ev=>{ev.preventDefault();submit.disabled=true;try{const visibleNow=visibleQuestions();const allowed=new Set(visibleNow.map(q=>q.code));const answers=Object.fromEntries(Object.entries(inputs).filter(([k])=>allowed.has(k)).map(([k,x])=>[k,x.get()]));const missing=visibleNow.filter(q=>q.required&&(answers[q.code]===null||answers[q.code]===''||Array.isArray(answers[q.code])&&!answers[q.code].length));if(missing.length){const idx=visibleNow.findIndex(q=>q.code===missing[0].code);if(meta.presentation==='stepper'&&idx>=0){step=idx;drawStep();}inputs[missing[0].code].node.classList.add('question-error');inputs[missing[0].code].node.scrollIntoView({behavior:'smooth',block:'center'});throw new Error('ANSWER_REQUIRED');}const r=await send('survey',{answers},id);if(r.status!=='preview')info.append(h('p',{class:'success'},r.status==='pending'?'حُفظت الإجابات محليًا وستُزامن عند عودة الاتصال.':meta.completion));}catch(e){toast(msg(e),true);}finally{submit.disabled=false;}});
  wrap.append(body);
 }
 return wrap;
}
function pollAvailability(q){
  if(contentStale)return {open:false,label:'تغيّرت النسخة المنشورة'};
  if(!q.enabled||q.status!=='open')return {open:false,label:'التصويت مغلق'};
  if(q.start&&Date.parse(q.start)>Date.now())return {open:false,label:'لم يبدأ التصويت بعد'};
  if(!enabled(q))return {open:false,label:'انتهت فترة التصويت'};
  return {open:true,label:'التصويت متاح'};
}
function updatePollControls(){for(const box of document.querySelectorAll('[data-poll-code]')){const q=page.config.records.find(r=>r.kind==='poll'&&r.code===box.dataset.pollCode);const state=q?pollAvailability(q):{open:false,label:'التصويت غير متاح'};const controls=box.querySelector('.poll-controls');if(controls)controls.disabled=!state.open;const label=box.querySelector('.poll-availability');if(label)label.textContent=state.label;}}
function pollBlock(q){
  const availability=pollAvailability(q),box=h('article',{class:'card poll-experience','data-poll-code':q.code});
  const body=h('div',{class:'card-body poll-body'},h('div',{class:'poll-head'},h('span',{class:'eyebrow'},'تصويت الجمهور'),h('span',{class:'poll-live-badge poll-availability',role:'status'},availability.label)));
  const x=question(q),controls=h('fieldset',{class:'poll-controls',disabled:!availability.open});
  const submit=h('button',{type:'button',class:'btn',onclick:async()=>{submit.disabled=true;try{if(!pollAvailability(q).open)throw new Error(pollAvailability(q).label);const answer=x.get();if(answer===null||answer===''||(Array.isArray(answer)&&!answer.length))throw new Error('اختر إجابة قبل إرسال التصويت.');if(!navigator.onLine)toast('التصويت غير المتصل معلّق، ولا يُحتسب إلا إن كان مفتوحًا عند المزامنة.');await send('poll',{answer},q.code);await refreshResults();}catch(error){toast(msg(error),true);}finally{submit.disabled=false;updatePollControls();}}},'إرسال التصويت');
  controls.append(x.node,submit);body.append(controls);
  if(q.start||q.end)body.append(h('p',{class:'muted small'},scheduleRange(q.start,q.end)));
  if(q.show_results===true&&q.poll_style!=='secret')body.append(h('div',{class:'poll-results live-results','data-results':q.code,'aria-live':'polite'},preview?'معاينة دون نتائج جمهور.':'النتائج المستلمة تظهر عند الاتصال.'));
  else body.append(h('p',{class:'muted small'},'نتائج هذا التصويت غير منشورة للجمهور.'));
  box.append(body);return box;
}
function clearPollResults(message){for(const node of document.querySelectorAll('[data-results]'))node.replaceChildren(h('small',{class:'warning'},message));}
function markContentStale(){
  contentStale=true;clearPollResults('تغيّرت النسخة المنشورة. حُمّل المحتوى السابق؛ حمّل النسخة الحالية لعرض نتائجها.');updatePollControls();
  if(!document.getElementById('publication-change-notice')&&mainHost)mainHost.before(h('aside',{id:'publication-change-notice',class:'notice publication-change',role:'status'},h('p',{},'نُشرت نسخة أحدث من هذه الصفحة. أوقِف إرسال المشاركات حتى تحميلها؛ إجاباتك الحالية باقية في الصفحة.'),button('تحميل النسخة المنشورة',()=>location.reload(),'btn small')));
}
async function refreshResults(){
  updatePollControls();if(preview||!page||resultsBusy||document.hidden)return;
  if(contentStale){clearPollResults('حمّل النسخة المنشورة الحالية لعرض النتائج.');return;}
  if(!document.querySelector('[data-results]')&&!document.querySelector('[data-poll-code]'))return;
  resultsBusy=true;
  try{
    const requestedPage=page.id,requestedVersion=page.version,x=await api('/api/public/site/'+encodeURIComponent(page.slug)+'/results');
    if(page.id!==requestedPage||page.version!==requestedVersion)return;
    if(contentStale){clearPollResults('حمّل النسخة المنشورة الحالية لعرض النتائج.');return;}
    if(x.version!==requestedVersion){markContentStale();return;}
    if(!x.polls||typeof x.polls!=='object'||Array.isArray(x.polls))throw new Error('RESULTS_UNAVAILABLE');
    // Visit every rendered result, including questions withdrawn from the response.
    for(const target of document.querySelectorAll('[data-results]')){
      const qcode=target.dataset.results,q=page.config.records.find(r=>r.kind==='poll'&&r.code===qcode),result=x.polls[qcode];
      if(!q||!q.enabled||q.show_results!==true||q.poll_style==='secret'||!result){target.replaceChildren(h('small',{class:'muted'},'لم تعد نتائج هذا التصويت متاحة للعرض العام.'));continue;}
      const ballots=factNumber(result.ballots),counts=result.counts;
      if(ballots===null||ballots<0||!Number.isInteger(ballots)||!counts||typeof counts!=='object'||Array.isArray(counts)){target.replaceChildren(h('small',{class:'warning'},'النتائج غير متاحة الآن.'));continue;}
      const time=new Date(x.as_of);target.replaceChildren(h('small',{class:'muted'},`${ballots} أصوات مستلمة · نسخة ${x.version}`+(Number.isNaN(time.valueOf())?'':' · تحديث '+time.toLocaleTimeString('ar-YE'))));
      const entries=Object.entries(counts);
      if(!entries.length)target.append(h('p',{class:'muted small'},'لا توجد أصوات مستلمة بعد.'));
      if(q.qtype==='multiple_choice')target.append(h('p',{class:'muted small'},'يمكن للصوت اختيار أكثر من إجابة؛ مقام النسب هو عدد الأصوات المستلمة.'));
      for(const [key,raw]of entries){const count=factNumber(raw);if(count===null||count<0||!Number.isInteger(count))continue;const title=q.options?.find(o=>o.key===key)?.label||key;target.append(h('div',{class:'result-row'},h('span',{},title),h('strong',{},formatFactNumber(count)),h('progress',{max:Math.max(ballots,count,1),value:count,'aria-label':title+' · '+count+' من '+ballots+' أصوات'})));}
    }
  }catch{clearPollResults('النتائج غير متاحة الآن. أُخفيت الأرقام السابقة؛ ستتم إعادة المحاولة عند الاتصال.');}
  finally{resultsBusy=false;}
}
function agendaSessions(){
  if(page.kind==='platform'||!enabledSections().some(section=>section.key==='event'))return [];
  return recordsOf('session',page.event?.config||page.config);
}
function agendaLink(){
  return h('a',{class:'btn secondary agenda-link',href:sectionLink('agenda')},icon('calendar',18),'برنامج الجلسات');
}
function agendaSection(){
  const host=h('div',{class:'event-agenda'},h('p',{role:'status'},'جارٍ تحميل البرنامج…'));
  const options={event:page.event||page,records:agendaSessions(),shared:preview||kiosk||params.get('operator')==='1',offline:!!page.offline,matchesSearch,isStale:()=>contentStale};
  async function load(){
    try{
      const {renderAgenda}=await import('./event-agenda.mjs');
      if(host.isConnected)renderAgenda(host,options);
    }catch{
      host.replaceChildren(h('p',{role:'alert'},'تعذّر تحميل البرنامج. تحقق من الاتصال ثم أعد المحاولة.'),button('إعادة المحاولة',load));
    }
  }
  void load();
  return host;
}
function sectionContent(key){const records=page.config.records.filter(publicRecord);const own=k=>records.filter(r=>r.kind===k).sort((a,b)=>a.order-b.order);const ecfg=page.event?.config||page.config;const eid=page.event?.id||page.id;const eventRecords=ecfg.records||[];
if(key==='event'){const fragment=h('div',{},h('p',{class:'lead'},ecfg.description),h('p',{class:'muted'},ecfg.location));if(ecfg.start)fragment.append(h('p',{class:'tag'},dateText(ecfg.start)+(ecfg.end?' — '+dateText(ecfg.end):'')));if(agendaSessions().length)fragment.append(agendaLink());fragment.append(h('h3',{},'الجهات المشاركة'),agencyDirectory());for(const[k,label]of[['participant','دليل المشاركين الإضافي'],['sponsor','الرعاة'],['session','البرنامج والأحداث'],['place','المكان والأجنحة'],['news','آخر المستجدات']]){const list=eventRecords.filter(r=>r.kind===k&&publicRecord(r));if(list.length)fragment.append(h('h3',{class:'subheading'},label),h('div',{class:'grid'},list.map(r=>card(r,eid))));}fragment.append(button('تقييم عام للفعالية',()=>feedback(eid+':general',ecfg.title,ecfg.rating_criteria||[]),'btn secondary'));return fragment;}
if(key==='facts')return facts(own('fact'));
if(key==='about')return h('div',{class:'about-block'},h('p',{class:'lead'},page.config.description),coverMedia(page.config));
if(key==='services'){const items=own('service'),types=new Set(items.map(serviceType));return directory({key,items,label:'دليل الخدمات والمنتجات',searchLabel:'ابحث في الخدمات والمنتجات',searchText:r=>[r.title,r.body,r.tag,serviceLabel(r)].join(' '),filterLabel:'نوع ما يتم عرضه',filterOptions:Object.entries(serviceTypes).filter(([type])=>types.has(type)),filterValue:serviceType,render:r=>card(r),empty:'لا توجد خدمات أو منتجات منشورة حاليًا.'});}
if(key==='people')return peopleDirectory();
if(key==='questions')return surveyBlock(own('question'));
if(key==='polls')return h('div',{class:'grid'},own('poll').map(pollBlock));
if(key==='ratings')return h('div',{class:'rating-cta rating-cta-experience'},h('div',{class:'rating-cta-copy'},h('span',{class:'rating-kicker'},'RATE THE MOMENT'),h('h3',{},'كيف كانت تجربتك؟'),h('p',{},'ثوانٍ قليلة تكفي. قيّم الزيارة أو اترك ملاحظة تساعدنا على تحسين التجربة التالية.')),h('div',{class:'rating-cta-visual','aria-hidden':'true'},h('span',{},'★'),h('span',{},'★'),h('span',{},'★'),h('span',{},'★'),h('span',{},'★')),button('ابدأ التقييم',()=>feedback(page.id+':general',page.config.title,page.config.rating_criteria||[]),'btn rating-open-btn'));
if(key==='contact')return h('div',{},h('div',{class:'grid'},own('contact').map(r=>card(r))),h('div',{class:'card contact-cta'},h('div',{class:'card-body'},h('h3',{},'تحتاج تواصلًا مباشرًا؟'),h('p',{class:'muted'},'اترك وسيلة التواصل المناسبة أو رسالة قصيرة. لا تحتاج إلى إنشاء حساب.'),button('إرسال طلب تواصل',contactForm))));
if(key==='offers')return h('div',{},h('div',{class:'grid'},own('offer').map(r=>card(r))),...own('ad').filter(enabled).map(ad));
if(key==='media')return h('div',{class:'grid'},own('media').map(r=>card(r)));
return h('div');}
async function connectionBar(){const b=document.getElementById('connection-status');if(!b)return;const s=await status();b.textContent=(navigator.onLine?'اتصال متاح':'دون اتصال')+` · ${s.pending} بانتظار المزامنة`+(s.rejected?` · ${s.rejected} يحتاج مراجعة`:'');b.className=s.pending||s.rejected?'connection warning':'connection';}
async function offlinePanel(){const s=await status();const token=field('رمز ربط الطرفية — من لوحة الإدارة','password','',{autocomplete:'off'});const pairState=h('div');const body=h('div',{},h('p',{},'جهّز الصفحة قبل فصل الإنترنت. لا تحذف بيانات المتصفح، ولا تستخدم التصفح الخفي.'),h('p',{class:'muted'},'المحتوى المحمّل يستمر على الجهاز. النتائج العامة والتحديثات تحتاج اتصالًا.'),h('div',{class:'card mini'},h('h3',{},'ربط هذه الطرفية'),h('p',{class:'muted small'},'أنشئ الطرفية من الإدارة ← الأجهزة والطرفيات، ثم الصق الرمز الذي يظهر مرة واحدة.'),token.node,button('حفظ الرمز واختبار الربط',async()=>{await saveDeviceToken(token.input.value,'',page.id);token.input.value='';const x=await deviceHeartbeat(false);pairState.replaceChildren(h('div',{class:'notice'},x.authorization_failed?'رفض الخادم تفويض الطرفية. راجع رمز الربط وصلاحية الجهاز مع المنظم؛ العمليات المعلقة محفوظة.':x.paired&&!x.offline?'تم ربط الطرفية وإرسال نبضة التشغيل.':'حُفظ الرمز، لكن الخادم غير متاح الآن.'));}),pairState),h('div',{class:'actions'},button('تحميل صفحات الفعالية ووسائطها',async()=>{const result=await prepare(page);body.append(h('div',{class:'notice'},`تم حفظ ${result.pages} صفحة و${result.assets} ملفات. غير المتاح: ${result.missing.length}. تخزين مستمر: ${result.persistent?'مسموح':'غير مضمون'}.`));if(result.missing.length)body.append(h('pre',{},result.missing.join('\n')));}),button('مزامنة الآن',async()=>{await sync();await connectionBar();toast('تمت محاولة المزامنة. راجع عدد المعلّق.');},'btn secondary')));if(s.rejected)body.append(h('h3',{},'طلبات غير محتسبة تحتاج مراجعة'),h('ul',{},s.items.filter(x=>x.status==='rejected').map(x=>h('li',{},x.id+' — '+x.error,legalRetryButton(x,()=>connectionBar(),{siteId:page.id,visitorId:visitor,sessionId:session})))));modal('حالة الجهاز والعمل دون اتصال',body,true);}
function resetKiosk(){sessionStorage.removeItem('px-kiosk-visitor');sessionStorage.removeItem('px-session-'+page.id);location.reload();}
async function requestAccess(){const role=selectField('أريد الانضمام كـ',[['organizer','جهة منظمة لفعالية'],['participant','جهة مشاركة في فعالية'] ],page.kind==='event'?'participant':'organizer'),org=field('اسم الجهة / المؤسسة','text','',{required:true,maxlength:200}),name=field('اسم مسؤول التواصل','text','',{required:true,maxlength:160}),phone=field('رقم الهاتف','tel','',{required:true,maxlength:40,inputmode:'tel',autocomplete:'tel',dir:'ltr'}),ptype=selectField('نوع المشاركة',[['exhibitor','عارض'],['sponsor','راعٍ'],['partner','شريك'],['speaker','متحدث/جهة'],['media','إعلام'],['vendor','مزود']],'exhibitor'),account=check('أحتاج حساب تحكم للجهة',true),message=field('ملاحظات أو تعريف مختصر','textarea');const body=h('form',{},h('p',{class:'muted'},'الزائر لا يحتاج حسابًا. الجهات تستطيع طلب الانضمام من الموقع العام؛ الطلب يخضع للاعتماد. يمكن أن تكون الجهة للعرض فقط أو تحصل على طلب حساب يعتمد أولًا ثم يعيّن صاحبه كلمة المرور من رابط المتابعة.'),role.node,org.node,name.node,phone.node,ptype.node,account.node,message.node);role.input.addEventListener('change',()=>{ptype.node.hidden=role.input.value!=='participant';});ptype.node.hidden=role.input.value!=='participant';let requestKey=newRequestKey();body.addEventListener('input',()=>{requestKey=newRequestKey();});const d=modal('الانضمام إلى إيفنتنا',body);body.append(button('إرسال طلب الانضمام',async()=>{if(!body.reportValidity())return;const payload={request_key:requestKey,site_id:role.input.value==='organizer'?'platform':page.id,requested_role:role.input.value,organization_name:org.input.value,contact_name:name.input.value,phone:phone.input.value,participation_type:ptype.input.value,wants_account:account.input.checked,message:message.input.value};const r=await api('/api/signup-request',payload);d.close();location.href='/account/request#'+encodeURIComponent(r.tracking_token);}));}
// Open landing sections, full section routes and item routes share this exact renderer.
let mainHost;
const sectionKinds={facts:['fact'],services:['service'],questions:['question'],polls:['poll'],offers:['offer','ad'],media:['media'],contact:['contact']};
const sectionForKind={service:'services',question:'questions',poll:'polls',fact:'facts',offer:'offers',ad:'offers',media:'media',contact:'contact',news:'event',participant:'event',sponsor:'event',session:'event',place:'event'};
function enabledSections(){const sections=page.config.sections.filter(s=>s.enabled&&s.key!=='people').sort((a,b)=>a.order-b.order);if(page.kind!=='platform'&&safePublicPeople().length)sections.push({key:'people',title:'الأشخاص',enabled:true,order:1000,layout:'cards',preview_count:3});return sections;}
function recordsOf(kind,config=page.config){return(config.records||[]).filter(r=>publicRecord(r)&&r.kind===kind).sort((a,b)=>a.order-b.order);}
function fullLink(key,label='استعرض القسم كاملًا'){return h('a',{class:'section-link',href:sectionHref(key)},label,icon('arrow',19));}
function publicAgencyLink(a){return '/e/'+(page.event?.slug||page.slug)+'/p/'+a.slug;}
function agencyCard(a){return h('article',{class:'card agency-card'},h('a',{href:publicAgencyLink(a),class:'entity-link'},a.logo?h('img',{src:a.logo,alt:'شعار '+a.title,class:'agency-directory-logo',loading:'lazy',onerror:e=>{e.currentTarget.hidden=true;}}):h('span',{class:'entity-icon',style:'--accent:'+a.primary},icon('building',28)),h('h3',{},a.title),h('p',{class:'muted'},snippet(a.subtitle,90)),h('div',{class:'record-badges'},a.participation?.booth?h('span',{class:'tag'},'الجناح '+a.participation.booth):null,participationTypes[a.participation?.participation_type]?h('span',{class:'tag'},participationTypes[a.participation.participation_type]):null),h('span',{class:'section-link'},'زيارة صفحة الجهة',icon('arrow',18))),button('تقييم الجهة',()=>feedback(a.id+':general',a.title,a.rating_criteria||[]),'text-btn'));}
function agencyDirectory(){const items=page.agencies||[],types=new Set(items.map(a=>a.participation?.participation_type));return directory({key:'event',items,label:'دليل الجهات المشاركة',searchLabel:'ابحث باسم الجهة أو الجناح أو التصنيف',searchText:a=>[a.title,a.subtitle,a.description,a.participation?.booth,a.participation?.summary,participationTypes[a.participation?.participation_type]].join(' '),filterLabel:'نوع المشاركة',filterOptions:Object.entries(participationTypes).filter(([type])=>types.has(type)),filterValue:a=>a.participation?.participation_type||'',render:agencyCard,empty:'لا توجد صفحات جهات متاحة في الدليل حاليًا.'});}
function personCard(person){return h('article',{class:'card person-card'},h('div',{class:'card-body'},h('span',{class:'tag'},personRoles[person.person_role]||'مشارك'),h('h3',{},h('a',{href:personLink(person.id)},person.name)),person.job_title?h('p',{},person.job_title):null,h('p',{class:'muted'},person.agency?.title||person.organization?.name||''),person.participation?.booth?h('span',{class:'tag'},'الجناح '+person.participation.booth):null,h('a',{class:'section-link',href:personLink(person.id)},'عرض البطاقة التعريفية',icon('arrow',18))));}
function peopleDirectory(){const items=safePublicPeople(),roles=new Set(items.map(p=>p.person_role));return directory({key:'people',items,label:'دليل الأشخاص',searchLabel:'ابحث بالاسم أو الصفة أو الجهة',searchText:p=>[p.name,p.job_title,personRoles[p.person_role],p.agency?.title,p.organization?.name,p.participation?.booth].join(' '),filterLabel:'الصفة المنشورة',filterOptions:Object.entries(personRoles).filter(([role])=>roles.has(role)),filterValue:p=>p.person_role,render:personCard,empty:page.offline||peopleUnavailable?'دليل الأشخاص يحتاج اتصالًا للتحقق من البطاقات المتاحة للعرض العام.':'لا توجد بطاقات أشخاص منشورة حاليًا.'});}
function personDetail(person){const path=personPath(person),agencyPath=path.split('#')[0];return h('article',{class:'detail-article person-detail'},h('div',{class:'detail-copy'},h('span',{class:'tag'},personRoles[person.person_role]||'مشارك'),person.job_title?h('p',{class:'lead'},person.job_title):null,h('dl',{class:'person-context'},person.organization?.name?[h('dt',{},'المؤسسة'),h('dd',{},person.organization.name)]:null,person.agency?.title?[h('dt',{},'صفحة الجهة'),h('dd',{},h('a',{href:agencyPath,class:'section-link'},person.agency.title,icon('arrow',16)))]:null,person.participation?.booth?[h('dt',{},'الجناح'),h('dd',{},person.participation.booth)]:null),person.participation?.summary?h('p',{class:'preserve-lines muted'},person.participation.summary):null,h('div',{class:'actions'},shareControl(path,'البطاقة'),h('a',{class:'btn secondary small',href:sectionHref('people')},'العودة إلى دليل الأشخاص'))));}
function browseCard(r,scope=page.id){return h('article',{class:'card browse-card'},h('a',{href:itemLink(scope,r.code),class:'card-cover-link'},r.media_type==='video'?null:media(r),h('div',{class:'card-body'},recordBadges(r),r.media_type==='video'&&r.media?h('span',{class:'media-format'},icon('play',16),'فيديو في التفاصيل'):null,h('h3',{},r.title),sessionLine(r),h('p',{class:'muted'},snippet(r.body)||'افتح التفاصيل لاستعراض المحتوى والمشاركة.'),h('span',{class:'section-link'},'اكتشف التفاصيل',icon('arrow',18)))));}
function emptySection(key){return h('div',{class:'empty-content'},icon(sectionMeta(key).icon||'spark',26),h('div',{},h('strong',{},key==='offers'?'لا توجد عروض متاحة الآن':'لا يوجد محتوى منشور حاليًا'),h('p',{class:'muted'},key==='offers'?'تظهر العروض خلال فترة الإتاحة المحددة لها. يمكنك استكشاف بقية الصفحة.':'يمكنك استكشاف بقية الأقسام المتاحة.')));}
function dateText(value){if(!value)return 'يُعلن الموعد لاحقًا';const raw=String(value),dateOnly=/^\d{4}-\d{2}-\d{2}$/.test(raw),d=dateOnly?new Date(raw+'T12:00:00'):new Date(raw);return Number.isNaN(d.valueOf())?'موعد غير محدد':d.toLocaleDateString('ar-YE',{day:'numeric',month:'long',year:'numeric'});}
function scheduleText(value){if(/^\d{4}-\d{2}-\d{2}$/.test(String(value)))return dateText(value);const date=new Date(value);return Number.isNaN(date.valueOf())?'موعد غير محدد':date.toLocaleString('ar-YE',{day:'numeric',month:'long',year:'numeric',hour:'2-digit',minute:'2-digit',timeZoneName:'short'});}
function scheduleRange(start,end){return (start?'من '+scheduleText(start):'')+(end?(start?' · ':'')+'حتى '+scheduleText(end):'');}
function eventCard(e){
  const path='/e/'+encodeURIComponent(e.slug);
  const status=e.status||'current';
  const label=status==='upcoming'?'قادمة':status==='completed'?'منتهية':'جارية / متاحة';
  return h('article',{class:'card event-card'},
    e.cover?coverMedia(e,'record-media',e.title):h('div',{class:'event-placeholder'},icon('calendar',42)),
    h('div',{class:'card-body'},
      h('div',{class:'event-meta'},h('span',{class:'tag status-'+status},label),
        h('span',{},icon('calendar',17),e.start||e.end?scheduleRange(e.start,e.end):dateText(e.start)),
        e.location?h('span',{},icon('location',17),e.location):null),
      h('h3',{},e.title),h('p',{class:'muted'},snippet(e.subtitle)),
      h('div',{class:'event-actions'},
        h('a',{class:'btn small',href:path},'زيارة موقع الفعالية',icon('arrow',18)),
        shareControl(path,'الفعالية'))));
}
function eventDirectory(){return directory({key:'events',items:page.events||[],label:'دليل الفعاليات',searchLabel:'ابحث عن فعالية',searchText:e=>[e.title,e.subtitle,e.location].join(' '),filterLabel:'موعد الفعالية',filterOptions:[['current','جارية / متاحة'],['upcoming','قادمة'],['completed','منتهية']],filterValue:e=>e.status||'current',render:eventCard,empty:'لا توجد فعاليات منشورة متاحة حاليًا.'});}
function sectionConfig(key){return (page.config.sections||[]).find(s=>s.key===key)||{key,layout:'cards',preview_count:3};}
function previewLimit(key){const n=Number(sectionConfig(key).preview_count||3);return Math.max(1,Math.min(6,n));}
function previewGrid(key,children){return h('div',{class:'grid three section-grid layout-'+(sectionConfig(key).layout||'cards')},children);}
function previewContent(key){
  const meta=sectionMeta(key);
  if(key==='event'){
    const ecfg=page.event?.config||page.config;const scope=page.event?.id||page.id;
    const body=h('div',{},h('div',{class:'event-summary'},h('div',{},h('span',{class:'tag'},icon('calendar',16),dateText(ecfg.start)),h('h3',{},ecfg.title),h('p',{class:'muted'},snippet(ecfg.description,200))),h('div',{class:'event-stats'},h('strong',{},page.agencies.length),h('span',{},'صفحات جهات متاحة'),Number.isFinite(ecfg.expected_entities)&&ecfg.expected_entities>0?h('small',{class:'muted'},'عدد الجهات المخطط له: '+ecfg.expected_entities):null)),page.agencies.length?previewGrid('event',page.agencies.slice(0,previewLimit('event')).map(agencyCard)):h('p',{class:'muted'},'لا توجد صفحات جهات متاحة في الدليل حاليًا.'),fullLink('event','البحث في دليل الجهات'));
    if(agendaSessions().length)body.append(agendaLink());
    const shared=(ecfg.records||[]).filter(r=>r.enabled&&['sponsor','session','place'].includes(r.kind)).slice(0,previewLimit('event'));
    if(shared.length)body.append(previewGrid('event',shared.map(r=>browseCard(r,scope))));
    return body;
  }
  if(key==='about')return h('div',{class:'about-preview'},h('div',{},h('h3',{},page.config.subtitle||page.config.title),h('p',{class:'lead'},snippet(page.config.description,330)),fullLink('about','تعرّف علينا أكثر')),h('div',{class:'about-promise'},icon('spark',36),h('strong',{},'معًا نصنع تجربة أقرب'),h('p',{},'استكشف خدماتنا، شارك برأيك، وتواصل معنا بطريقتك.')));
  if(key==='people'){const people=safePublicPeople();return people.length?previewGrid('people',people.slice(0,previewLimit('people')).map(personCard)):emptySection(key);}
  if(key==='facts'){const rs=recordsOf('fact');return rs.length?facts(rs.slice(0,previewLimit('facts'))):emptySection(key);}
  if(key==='questions'){
    const qs=recordsOf('question');const groups={};for(const q of qs)(groups[q.form_id]??=[]).push(q);
    return qs.length?previewGrid('questions',Object.entries(groups).slice(0,previewLimit('questions')).map(([id,list])=>h('article',{class:'card engagement-card'},h('span',{class:'surface-icon'},icon('message',28)),h('span',{class:'tag'},list.length+' أسئلة · '+id),h('h3',{},list[0].title),h('p',{class:'muted'},'اختيارات وتقييمات وآراء. الاسم والهاتف ليسا شرطًا للمشاركة.'),h('a',{class:'btn',href:itemLink(page.id,list[0].code)},'ابدأ الاستبيان',icon('arrow',18))))):emptySection(key);
  }
  if(key==='polls'){const rs=recordsOf('poll');return rs.length?previewGrid('polls',rs.slice(0,previewLimit('polls')).map(r=>h('article',{class:'card engagement-card'},h('span',{class:'surface-icon'},icon('chart',28)),h('span',{class:'tag'},pollAvailability(r).label),h('h3',{},r.title),h('p',{class:'muted'},r.options?.length?r.options.length+' خيارات · '+(pollAvailability(r).open?'شارك باختيارك':'استعرض السؤال وحالته'):'استعرض التصويت'),h('a',{class:'btn',href:itemLink(page.id,r.code)},pollAvailability(r).open?'شارك في التصويت':'استعرض التصويت',icon('arrow',18))))):emptySection(key);}
  if(key==='ratings')return h('div',{class:'rating-cta'},h('div',{},h('div',{class:'stars','aria-hidden':'true'},'☆ ☆ ☆ ☆ ☆'),h('h3',{},'تجربتك تهمّنا. كيف كانت زيارتك؟'),h('p',{},'تقييم مستقل أو ملاحظة خاصة، دون نشر بياناتك للجمهور.')),h('a',{href:sectionLink(key),class:'btn'},'شارك تقييمك',icon('star',18)));
  const rs=(page.config.records||[]).filter(r=>publicRecord(r)&&(sectionKinds[key]||[]).includes(r.kind)).sort((a,b)=>a.order-b.order);
  if(key==='contact'&&!rs.length)return h('div',{class:'rating-cta'},h('p',{},'اترك وسيلة تواصل اختيارية ليعود فريق الجهة إليك.'),h('a',{href:sectionLink(key),class:'btn'},'تواصل معنا'));
  return rs.length?previewGrid(key,rs.slice(0,previewLimit(key)).map(r=>browseCard(r))):emptySection(key);
}
function sectionShell(key,title,index,content){const meta=sectionMeta(key),sc=sectionConfig(key);return h('section',{id:key,class:'section landing-section section-layout-'+(sc.layout||'cards'),'data-section':key},h('div',{class:'section-heading'},h('div',{class:'heading-copy'},h('span',{class:'eyebrow'},meta.eyebrow||'EXPLORE'),h('h2',{},title),h('p',{class:'section-description'},meta.description||'')),fullLink(key)),content);}
function renderHome(){
  if(page.kind==='platform'){
    mainHost.append(h('section',{id:'events',class:'section landing-section event-list','data-section':'events'},
      h('div',{class:'section-heading'},h('h2',{},'الفعاليات الجارية والقادمة'),h('a',{class:'section-link',href:sectionLink('events')},'دليل الفعاليات',icon('arrow',19))),
      eventDirectory()));
    mainHost.append(h('section',{class:'section join-section',id:'join'},h('div',{class:'join-panel'},h('h2',{},'هل تمثل جهة أو تنظّم فعالية؟'),h('p',{},'أرسل بيانات الجهة للمراجعة. بعد الموافقة يمكنك إدارة الفعالية أو المشاركة فيها حسب صلاحياتك.'),button('طلب اشتراك / حساب',requestAccess,'btn'),h('a',{href:'/assets/public-site/',class:'btn secondary'},'دليل المنظّمين'),h('a',{href:'/start#download',class:'btn secondary'},'خيارات التطبيق'))));
    mainHost.append(sectionShell('about','عن المنصة',2,previewContent('about')));
    if(recordsOf('fact').length)mainHost.append(sectionShell('facts','حقائق وأرقام',3,previewContent('facts')));
    const ns=recordsOf('news');if(ns.length)mainHost.append(sectionShell('news','مستجدات وقصص من التجربة',4,ns.length?h('div',{class:'grid three'},ns.slice(0,3).map(r=>browseCard(r))):emptySection('news')));return;
  }
  let idx=0;for(const s of enabledSections()){
    mainHost.append(sectionShell(s.key,s.title,++idx,previewContent(s.key)));
    // A campaign targeted to "all" is inserted once, not ten copies on one page.
    const ads=recordsOf('ad').filter(r=>enabled(r)&&(r.placement===s.key||(r.placement==='all'&&idx===3))).slice(0,2);
    if(ads.length)mainHost.append(h('div',{class:'ad-break','data-campaign-break':s.key},ads.map(ad)));
  }
}
function resolveItem(scope,code){let config;if(scope===page.id)config=page.config;else if(scope===page.event?.id)config=page.event.config;else return null;return(config.records||[]).find(r=>r.code===code&&publicRecord(r)&&(scope===page.id||!['poll','question'].includes(r.kind)));}
function recordDetail(r,scope){
  if(r.kind==='question')return surveyBlock(recordsOf('question').filter(q=>q.form_id===r.form_id));
  if(r.kind==='poll')return pollBlock(r);
  if(r.kind==='fact')return facts([r]);
  if(r.kind==='ad')return ad(r);
  const content=h('article',{class:'detail-article'},media(r,'detail-media'),h('div',{class:'detail-copy'},recordBadges(r),sessionLine(r),r.start||r.end?h('p',{class:'muted'},scheduleRange(r.start,r.end)):null,h('p',{class:'lead preserve-lines'},r.body||'لا توجد تفاصيل إضافية منشورة.'),h('div',{class:'actions'},r.url?h('a',{href:r.url,class:'btn',target:'_blank',rel:'noopener noreferrer'},'الموقع أو الرابط المرتبط',icon('arrow',18)):null,['participant','sponsor','session','place','service'].includes(r.kind)?button('قيّم / أضف ملاحظة',()=>feedback(scope+':'+r.code,r.title,page.config.rating_criteria||[]),'btn secondary'):null,shareControl(pathFor(page)+itemLink(scope,r.code),'المادة'))));
  if(r.kind==='session'&&agendaSessions().length)content.querySelector('.actions').prepend(agendaLink());
  return content;
}
function fullSection(key){
  if(page.kind==='platform'){
    if(key==='events')return eventDirectory();
    if(key==='news')return h('div',{class:'grid three'},recordsOf('news').map(r=>card(r)));
  }
  const content=sectionContent(key);return content.textContent.trim()||content.querySelector('img,video')?content:emptySection(key);
}
function renderRoute(scroll=true){
  adObserver?.disconnect();
  const state=publicRoute();const validKeys=page.kind==='platform'?['events','about','facts','news']:enabledSections().map(s=>s.key);
  if(page.kind==='platform'){
    publicNav.hidden=state.type==='home';
    for(const link of document.querySelectorAll('#platform-links a')){
      const href=link.getAttribute('href');
      if(href==='#'+(state.key||state.anchor||''))link.setAttribute('aria-current','page');
      else link.removeAttribute('aria-current');
    }
  }
  mainHost.querySelector('.event-agenda')?.dispatchEvent(new Event('agenda-close'));
  mainHost.replaceChildren();document.querySelectorAll('.hero,.expo-stage,.expo-home-only,.brand-live').forEach(node=>node.hidden=state.type!=='home');
  if(state.type!=='home')for(const video of document.querySelectorAll('.hero video,.expo-stage video,.expo-home-only video'))video.pause();
  document.querySelectorAll('[data-nav-key]').forEach(a=>a.setAttribute('aria-current',state.type==='section'&&a.dataset.navKey===state.key?'page':'false'));
  if(state.type==='home')renderHome();
  else{
    let title='',content=null,back='';
    if(state.type==='section'&&state.key==='agenda'&&page.kind!=='platform'&&validKeys.includes('event')){
      title='برنامج الجلسات';content=agendaSection();back='event';
    }else if(state.type==='section'&&validKeys.includes(state.key)){title=page.kind==='platform'?({events:'الفعاليات والتجارب',about:'عن المنصة',facts:'الحقائق والأرقام',news:'المستجدات والنتائج المنشورة'})[state.key]:enabledSections().find(s=>s.key===state.key).title;content=fullSection(state.key);}
    if(state.type==='item'){
      const item=resolveItem(state.scope,state.code);const key=item?(page.kind==='platform'&&item.kind==='news'?'news':sectionForKind[item.kind]):'';
      if(item&&validKeys.includes(key)){title=item.kind==='question'?'الاستبيان · '+item.form_id:item.title;content=recordDetail(item,state.scope);back=key;}
    }
    if(state.type==='person'){const person=safePublicPeople().find(p=>p.id===state.id);if(person){title=person.name;content=personDetail(person);back='people';}}
    if(!content){title='هذا المحتوى غير متاح';content=h('div',{class:'empty-content'},h('p',{},state.type==='person'?'البطاقة غير منشورة حاليًا أو تعذر التحقق من إتاحتها. يمكنك استكشاف البطاقات المتاحة من الصفحة الرئيسية.':'ربما أُخفي القسم أو لم تُنشر المادة، أو انتهت فترة إتاحتها. يمكنك العودة واستكشاف الأقسام المتاحة.'));}
    mainHost.append(h('nav',{class:'breadcrumb','aria-label':'مسار الصفحة'},h('a',{href:'#'},'الرئيسية'),h('span',{},' / '),back?h('a',{href:sectionHref(back)},back==='people'?'الأشخاص':page.config.sections.find(s=>s.key===back)?.title||'القسم'):null,h('span',{},title)),h('section',{class:'section detail-section'},h('div',{class:'section-heading'},h('div',{},h('span',{class:'eyebrow'},'EXPLORE THE DETAILS'),h('h1',{tabindex:'-1'},title)),h('a',{class:'btn secondary',href:back?sectionHref(back):'#'},back?'العودة إلى القسم':'كل الأقسام')),content));
  }
  if(scroll){window.scrollTo({top:0,behavior:'instant'});if(state.type!=='home')mainHost.querySelector('h1')?.focus({preventScroll:true});}
  refreshResults();
}
function publicKeys(){return page.kind==='platform'?[{key:'events',title:'الفعاليات'},{key:'about',title:'عن المنصة'},{key:'facts',title:'الحقائق'},{key:'news',title:'المستجدات'}]:enabledSections();}
function refreshPublicNav(){if(!publicNav)return;publicNav.replaceChildren(...publicKeys().map(s=>h('a',{href:'#'+s.key,'data-nav-key':s.key},icon(sectionMeta(s.key).icon||'spark',17),s.title)));if(agendaSessions().length){
    const link=h('a',{href:sectionLink('agenda'),'data-nav-key':'agenda'},icon('calendar',17),'برنامج الجلسات');
    publicNav.querySelector('[data-nav-key="event"]')?.after(link);
  }
  const state=publicRoute();for(const a of publicNav.querySelectorAll('[data-nav-key]'))a.setAttribute('aria-current',state.type==='section'&&a.dataset.navKey===state.key?'page':'false');}
function peopleViewRelevant(){const state=publicRoute();return state.type==='person'||state.type==='section'&&state.key==='people'||state.type==='home'&&peopleWasAvailable;}
function reconcilePeopleView(){
  refreshPublicNav();const state=publicRoute();
  if(state.type==='person'||state.type==='section'&&state.key==='people'){
    const active=document.activeElement,label=active?.closest('[data-directory="people"]')?active.getAttribute('aria-label'):null,start=active?.selectionStart,end=active?.selectionEnd;
    renderRoute(false);if(label){const next=Array.from(mainHost.querySelectorAll('input,select')).find(input=>input.getAttribute('aria-label')===label);if(next){next.focus({preventScroll:true});if(typeof start==='number'&&typeof next.setSelectionRange==='function')next.setSelectionRange(start,end);}}
    if(state.type==='person'&&!safePublicPeople().some(person=>person.id===state.id))mainHost.querySelector('h1')?.focus({preventScroll:true});return;
  }
  if(state.type==='home'){const old=mainHost.querySelector('[data-section="people"]');if(safePublicPeople().length){const section=sectionShell('people','الأشخاص',enabledSections().length,previewContent('people'));if(old)old.replaceWith(section);else mainHost.append(section);}else old?.remove();}
}
async function refreshPeople(){
  if(preview||document.hidden||page.kind==='platform'||!peopleViewRelevant()||navigator.onLine===false)return;
  // A visibility or route change during a request needs a fresh projection.
  if(peopleBusy){peopleRefreshPending=true;return;}
  const requestedPage=page;
  peopleBusy=true;
  try{
    const fresh=await api('/api/public/site/'+encodeURIComponent(page.slug));
    if(requestedPage!==page||peopleRefreshPending||navigator.onLine===false)return;
    if(fresh.id!==page.id||!Array.isArray(fresh.people))throw new Error('DIRECTORY_UNAVAILABLE');
    const changed=peopleUnavailable||page.offline||JSON.stringify(page.people||[])!==JSON.stringify(fresh.people);
    peopleUnavailable=false;page.people=fresh.people;peopleWasAvailable=peopleWasAvailable||fresh.people.length>0;
    if(fresh.version!==page.version)markContentStale();else if(page.offline){page.offline=false;document.querySelector('.offline-notice')?.remove();}
    if(changed)reconcilePeopleView();
  }catch{
    if(requestedPage!==page)return;
    const hadPeople=safePublicPeople().length>0;peopleUnavailable=true;page.people=[];if(hadPeople||publicRoute().type==='person'||publicRoute().key==='people')reconcilePeopleView();}
  finally{
    peopleBusy=false;
    if(peopleRefreshPending){peopleRefreshPending=false;refreshPeople();}
  }
}
let timedContentSignature='',timedAdSignature='',exhibitionNodes=[];
function exhibitionPage(){return {...page,config:{...page.config,records:(page.config.records||[]).filter(publicRecord)}};}
function refreshExhibition(){
  if(!exhibitionNodes.length)return;const experience=exhibitionExperience(exhibitionPage(),{h,icon,itemLink,sectionLink});if(!experience)return;
  if(page.config.cover)experience.hero.append(h('div',{class:'exhibition-cover'},coverMedia(page.config,'exhibition-cover-media')));
  const nodes=[experience.hero];if(experience.after){experience.after.classList.add('expo-home-only');nodes.push(experience.after);}exhibitionNodes[0].before(...nodes);for(const node of exhibitionNodes)node.remove();exhibitionNodes=nodes;
  if(publicRoute().type!=='home')for(const node of nodes)node.hidden=true;
}
function reconcileCampaignView(changedCodes=new Set()){
  if(!mainHost)return;
  const state=publicRoute();
  if(state.type==='home'){
    // Update only advertising surfaces. Active forms elsewhere on the landing
    // page keep their answers, focus and validation state during campaign refresh.
    adObserver?.disconnect();
    const offers=mainHost.querySelector('[data-section="offers"]');
    if(offers){const section=enabledSections().find(item=>item.key==='offers');if(section)offers.replaceWith(sectionShell('offers',section.title,0,previewContent('offers')));}
    for(const node of mainHost.querySelectorAll('[data-campaign-break]'))node.remove();
    let index=0;for(const section of enabledSections()){
      index++;const anchor=Array.from(mainHost.querySelectorAll('[data-section]')).find(node=>node.dataset.section===section.key);
      const records=recordsOf('ad').filter(record=>record.placement===section.key||record.placement==='all'&&index===3).slice(0,2);
      if(anchor&&records.length)anchor.after(h('div',{class:'ad-break','data-campaign-break':section.key},records.map(ad)));
    }
    if(adObserver)for(const node of mainHost.querySelectorAll('[data-ad]'))adObserver.observe(node);
  }else if(state.type==='section'&&state.key==='offers'||state.type==='item'&&changedCodes.has(state.code))renderRoute(false);
}
function refreshTimedContent(){
  if(!page||document.hidden)return;updatePollControls();
  const ads=(page.config.records||[]).filter(r=>r.kind==='ad'),adSignature=ads.map(r=>adMeasurementKey(r)+':'+enabled(r)).join('|');
  if(adSignature!==timedAdSignature){const prior=timedAdSignature;timedAdSignature=adSignature;if(prior)reconcileCampaignView(new Set(ads.map(record=>record.code)));}
  const signature=(page.config.records||[]).filter(r=>['offer','poll'].includes(r.kind)).map(r=>r.code+':'+enabled(r)).join('|');
  if(signature===timedContentSignature)return;const initial=!timedContentSignature;timedContentSignature=signature;if(initial)return;
  const state=publicRoute(),raw=state.type==='item'?(page.config.records||[]).find(r=>r.code===state.code):null;
  refreshExhibition();if(state.type==='home'||state.type==='section'&&state.key==='offers'||raw&&['offer','ad'].includes(raw.kind))renderRoute(false);
}
function brandLiveLayer(){
  const tpl=page?.config?.template||'';
  if(!['rts_tech','easy_finance','tharawat_finance'].includes(tpl))return null;
  const records=(page.config.records||[]).filter(enabled);
  const facts=records.filter(r=>r.kind==='fact').slice(0,3);
  const services=records.filter(r=>r.kind==='service').slice(0,4);
  const activePolls=records.filter(r=>r.kind==='poll'&&r.status==='open');
  if(tpl==='rts_tech'){
    return h('section',{class:'brand-live rts-live','aria-label':'RTS live experience'},
      h('div',{class:'brand-live-status'},h('span',{class:'live-signal'}),h('strong',{},'RTS PUBLISHED CONTENT'),h('small',{},page.offline?'SAVED CONTENT':'PUBLISHED CONTENT')),
      h('div',{class:'live-metrics'},
        h('div',{},h('small',{},'SHOWN SERVICES'),h('strong',{},String(services.length).padStart(2,'0'))),
        h('div',{},h('small',{},'OPEN POLLS'),h('strong',{},String(activePolls.length).padStart(2,'0'))),
        h('div',{},h('small',{},'PUBLISHED QUESTIONS'),h('strong',{},String(records.filter(r=>['question','poll','rating'].includes(r.kind)).length).padStart(2,'0')))),
      h('a',{href:services[0]?itemLink(page.id,services[0].code):sectionLink('services'),class:'brand-live-action'},'ENTER EXPERIENCE',icon('arrow',18)));
  }
  if(tpl==='easy_finance'){
    return h('section',{class:'brand-live easy-live','aria-label':'Easy live experience'},
      h('div',{class:'easy-live-copy'},h('span',{class:'live-signal'}),h('div',{},h('strong',{},'Easy · explore in one tap'),h('small',{},page.offline?'محتوى محفوظ على هذا الجهاز':'استكشف المحتوى المنشور وشارك برأيك'))),
      h('div',{class:'easy-live-rail'},(services.length?services:records.filter(r=>['offer','fact'].includes(r.kind)).slice(0,4)).map((r,i)=>h('a',{href:itemLink(page.id,r.code),class:'easy-live-chip'},h('span',{},String(i+1).padStart(2,'0')),h('strong',{},r.title)))),
      activePolls[0]?h('a',{href:itemLink(page.id,activePolls[0].code),class:'brand-live-action'},'صوّت الآن',icon('arrow',18)):null);
  }
  const insights=[...facts,...records.filter(r=>['news','offer'].includes(r.kind))].slice(0,4);
  return h('section',{class:'brand-live tharawat-live','aria-label':'Tharawat live experience'},
    h('div',{class:'tharawat-live-title'},h('span',{class:'eyebrow'},'THARAWAT · LIVE PERSPECTIVE'),h('strong',{},'المعلومة تتحول إلى تجربة قابلة للاستكشاف')),
    h('div',{class:'tharawat-live-ticker'},(insights.length?insights:[{title:'اكتشف المحتوى والتجربة',value:'•'}]).map(r=>h('a',{href:r.code?itemLink(page.id,r.code):'#about',class:'tharawat-tick'},h('small',{},r.kind==='fact'?'INSIGHT':'DISCOVER'),h('strong',{},r.kind==='fact'?String(r.value)+(r.unit?' '+r.unit:''):r.title),r.kind==='fact'?h('span',{},r.title):null))),
    h('span',{class:'tharawat-live-mark'},'ث'));
}

const defaultPlatformTitle='إيفنتنا — مساحة التجارب الحيّة';

function platformHeader(logo){
  const nav=h('nav',{id:'platform-links','aria-label':'التنقل العام'},
    h('a',{href:'#'},'الرئيسية'),h('a',{href:'#events'},'الفعاليات'),
    h('a',{href:'/plans'},'الباقات'),h('a',{href:'#about'},'عن المنصة'),
    h('a',{href:'/start'},'التطبيق'),h('a',{href:'/help'},'الأسئلة الشائعة'),
    h('a',{class:'mobile-entry','data-session-link':'account',href:'/account/login'},'تسجيل الدخول'),
    h('a',{class:'mobile-entry','data-session-link':'workspace',href:'/account/signup'},'طلب حساب'));
  const toggle=h('button',{type:'button',class:'nav-toggle','aria-label':'قائمة التنقل',
    'aria-expanded':'false','aria-controls':nav.id},icon('menu'));
  function expand(open){
    toggle.setAttribute('aria-expanded',String(open));
    nav.classList.toggle('expanded',open);
    toggle.replaceChildren(icon(open?'close':'menu'));
  }
  toggle.addEventListener('click',()=>expand(!nav.classList.contains('expanded')));
  nav.addEventListener('click',()=>expand(false));
  const bar=h('div',{class:'topbar-inner'},logo,toggle,nav,
    h('div',{class:'entry-links'},
      h('a',{'data-session-link':'account',href:'/account/login'},'تسجيل الدخول'),
      h('a',{'data-session-link':'workspace',href:'/account/signup',class:'btn'},'طلب حساب')));
  bar.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&nav.classList.contains('expanded')){expand(false);toggle.focus();}
  });
  bar.addEventListener('focusout',event=>{
    if(!bar.contains(event.relatedTarget)&&nav.classList.contains('expanded'))expand(false);
  });
  return h('header',{class:'topbar site-topbar platform-header'},bar);
}

function discoveryHero(c){
  const standard=c.title===defaultPlatformTitle;
  return h('section',{class:'hero discovery-hero'},
    h('div',{class:'hero-content'},
      h('div',{class:'discovery-label'},icon('ticket',22),'دليل المعارض والفعاليات'),
      h('h1',{},standard?['اكتشف الفعاليات',h('span',{},'وعِش التجربة')]:c.title),
      h('p',{},c.subtitle||snippet(c.description,185)),
      h('div',{class:'actions'},
        h('a',{href:'#events',class:'btn'},'استكشف الفعاليات',icon('arrow',20)),
        h('a',{href:'#join',class:'btn hero-secondary'},icon('building',19),'للمنظّمين'))));
}

export async function publicPage(slug){
  timedAdSignature='';
  stopCampaignRefresh?.();page=preview?await api('/api/admin/sites/'+params.get('preview')+'/preview'):await bundle(slug,source);initializeCampaignProjection(page);if(page.kind==='platform'&&page.config.title==='Eventna إيفنتنا — مساحة التجارب الحيّة')page={...page,config:{...page.config,title:defaultPlatformTitle}};contentStale=false;peopleUnavailable=false;peopleWasAvailable=Array.isArray(page.people)&&page.people.length>0;timedContentSignature='';exhibitionNodes=[];identity();applyPublicIcon();document.title=page.config.title+' | إيفنتنا';document.documentElement.style.setProperty('--accent',page.config.primary);document.documentElement.style.setProperty('--secondary',page.config.secondary||'#0F3D46');document.documentElement.style.setProperty('--theme-accent',page.config.accent||page.config.primary);document.documentElement.style.setProperty('--page-bg',page.config.background||'#F5F8FA');document.documentElement.style.setProperty('--surface',page.config.surface||'#FFFFFF');document.documentElement.style.setProperty('--text-color',page.config.text_color||'#17313B');document.documentElement.style.setProperty('--radius',String(page.config.radius||22)+'px');document.body.dataset.template=page.config.template||'fintech';document.body.dataset.cards=page.config.card_style||'soft';document.body.dataset.hero=page.config.hero_style||'split';document.body.dataset.font=page.config.font||'system';document.body.dataset.buttons=page.config.button_style||'rounded';document.body.dataset.nav=page.config.nav_style||'clean';document.body.dataset.density=page.config.density||'comfortable';document.body.dataset.width=page.config.content_width||'wide';document.body.dataset.headings=page.config.heading_scale||'balanced';document.body.dataset.surface=kiosk?'kiosk':params.get('operator')==='1'?'operator':source==='qr'?'mobile-qr':'web';root.replaceChildren();document.body.classList.add('public-site');
  const c=page.config;const home=pathFor(page);const publicMark=(c.title||'إيفنتنا').trim().slice(0,1).toUpperCase()||'E';const guestEventSlug=page.kind==='event'?page.slug:page.event?.slug||'';const branded=['rts_tech','easy_finance','tharawat_finance'].includes(c.template);
  const platform=page.kind==='platform';
  document.body.classList.toggle('eventna-default',!branded&&!platform&&c.template==='fintech');
  document.body.classList.toggle('eventna-platform',platform);
  const visitorNav=branded?h('nav',{class:'toplinks brand-visitor-nav','aria-label':'التنقل في تجربة المعرض'},page.event?h('a',{href:'/e/'+page.event.slug},'المعرض'):null,h('a',{href:'#services'},'استكشف'),h('a',{href:'#polls'},'صوّت'),h('a',{href:'#questions'},'شاركنا رأيك'),guestEventSlug?h('a',{href:'/e/'+guestEventSlug+'/guest'},'بطاقة الزائر'):null,h('a',{href:'/start'},'التطبيق')):h('nav',{class:'toplinks','aria-label':'التنقل العام'},h('a',{href:'/'},'المنصة'),h('a',{href:'/help'},'الأسئلة الشائعة'),page.event?h('a',{href:'/e/'+page.event.slug},'موقع المعرض'):null,h('a',{href:'#about'},'عن الصفحة'),h('a',{href:'/start',class:'studio-link'},icon('layers',17),'التطبيق'),kiosk||preview?null:h('a',{'data-session-link':'account',href:'/account/login'},'تسجيل الدخول'));
  const siteBrand=(context='header')=>h('a',{href:home,class:'brand'+(branded?' exhibition-brand':'')},siteLogo(c,branded?'exhibition-brand-logo':'public-brand-logo',context)||h('span',{class:'brandmark'},platform?'E':publicMark),h('span',{},platform&&c.title===defaultPlatformTitle?'إيفنتنا':c.title||'إيفنتنا'));
  const header=platform?platformHeader(siteBrand()):h('header',{class:'topbar site-topbar'+(branded?' brand-exhibition-topbar':'')},h('div',{class:'topbar-inner'},siteBrand(),visitorNav,branded||kiosk||preview?null:h('a',{'data-session-link':'workspace',href:'/account/signup',class:'btn secondary small'},'طلب حساب')));root.append(h('a',{href:'#main-content',class:'skip-link'},'انتقل إلى المحتوى'),header);
  if(preview)root.append(h('div',{class:'preview-banner'},'وضع المعاينة · نسخة المسودة · لا تُسجل أصوات أو إحصائيات'));
  if(preview&&page.public_visibility?.visible===false){const reasons={SITE_NOT_PUBLISHED:'لم تُنشر هذه الصفحة بعد.',EVENT_NOT_PUBLISHED:'لم تُنشر الفعالية المرتبطة بعد.',EVENT_PRIVATE:'الفعالية غير متاحة للتصفح العام.',PARTICIPATION_NOT_PUBLIC:'حالة المشاركة أو فترة إتاحتها تمنع ظهور الصفحة للجمهور.'};root.append(h('div',{class:'notice preview-availability'},'المعاينة متاحة للإدارة. '+(reasons[page.public_visibility.reason]||'الصفحة غير متاحة للجمهور حاليًا.')));}
  if(params.get('demo')==='1'||(platform&&c.description?.includes('بيانات عرض تجريبية')))root.append(h('div',{class:'pilot-note'},h('span',{class:'status-dot'}),'بيئة تجربة · المحتوى النموذجي توضيحي، وليس بيانات حضور فعلية'));
  if(page.offline)root.append(h('div',{class:'notice offline-notice'},'تصفح نسخة محفوظة على الجهاز · آخر تنزيل: '+new Date(page.cached_at).toLocaleString('ar-YE')+' · النتائج والتحديثات تحتاج اتصالًا.'));
  const keys=publicKeys();
  const primary=page.kind==='platform'?'events':keys.some(s=>s.key==='services')?'services':keys[0]?.key;
  const second=keys.some(s=>s.key==='questions')?'questions':page.kind==='platform'?'about':keys[1]?.key;
  const exhibition=exhibitionExperience(exhibitionPage(),{h,icon,itemLink,sectionLink});
  const heroText=h('div',{class:'hero-content'},h('span',{class:'hero-kicker'},icon('spark',17),page.kind==='platform'?'منصة للتجارب التي تترك أثرًا':page.kind==='event'?'الفعالية · المعرفة · التجربة':'تعرف علينا. استكشف. وشاركنا رأيك.'),siteLogo(c,'site-logo','hero'),h('h1',{},c.title),h('p',{class:'hero-subtitle'},c.subtitle),h('p',{class:'hero-description'},snippet(c.description,185)),h('div',{class:'actions'},primary?h('a',{href:sectionLink(primary),class:'btn'},page.kind==='platform'?'استكشف الفعاليات':'اكتشف ما نقدمه',icon('arrow',19)):null,second?h('a',{href:sectionLink(second),class:'btn hero-secondary'},second==='questions'?'شاركنا رأيك':'تعرّف أكثر'):null,guestEventSlug?h('a',{href:'/e/'+guestEventSlug+'/guest',class:'btn hero-secondary'},'بطاقة الزائر'):null),h('div',{class:'hero-assurances'},h('span',{},icon('check',16),'تصفح بحرية'),h('span',{},icon('shield',16),'البيانات الشخصية اختيارية')));
  const stage=h('div',{class:'hero-art'},h('div',{class:'visual-grid'}),h('div',{class:'visual-disc'}),c.cover?coverMedia(c,'hero-picture'):h('div',{class:'hero-logo'},icon('spark',92)),h('div',{class:'float-card float-top'},h('span',{class:'surface-icon'},icon('layers',21)),h('div',{},h('strong',{},keys.length+' أقسام قابلة للاستكشاف'),h('small',{},'محتوى مرتبط بمدخلات الجهة'))),h('div',{class:'float-card float-bottom'},h('span',{class:'surface-icon'},icon('message',21)),h('div',{},h('strong',{},'رأيك يصنع فرقًا'),h('small',{},'أسئلة وتصويت وتقييم اختياري'))));
  if(exhibition){if(c.cover)exhibition.hero.append(h('div',{class:'exhibition-cover'},coverMedia(c,'exhibition-cover-media')));root.append(exhibition.hero);exhibitionNodes=[exhibition.hero];if(exhibition.after){exhibition.after.classList.add('expo-home-only');root.append(exhibition.after);exhibitionNodes.push(exhibition.after);}}else if(platform&&!c.cover&&!c.logo&&!c.logo_dark)root.append(discoveryHero(c));
  else root.append(h('section',{class:'hero'+(c.cover?' has-cover':'')},heroText,stage));
  const liveLayer=exhibition?null:brandLiveLayer();if(liveLayer)root.append(liveLayer);
  const nav=h('nav',{class:'section-nav site-section-nav','aria-label':'أقسام الصفحة'});publicNav=nav;refreshPublicNav();
  root.append(nav);mainHost=h('main',{class:'public-main',id:'main-content'});root.append(mainHost);renderRoute(false);window.addEventListener('hashchange',()=>{const r=publicRoute();renderRoute(r.type!=='home');if(r.type==='home'&&r.anchor)requestAnimationFrame(()=>document.getElementById(r.anchor)?.scrollIntoView({behavior:'smooth',block:'start'}));refreshPeople();});
  stopCampaignRefresh=startCampaignRefresh({getPage:()=>page,source,preview,onChanged:reconcileCampaignView,onVersionChanged:markContentStale});
  const initial=publicRoute();
  if(initial.type==='home'&&initial.anchor)requestAnimationFrame(()=>document.getElementById(initial.anchor)?.scrollIntoView({block:'start',behavior:'instant'}));
  const floating=(kiosk||params.get('operator')==='1'||preview)?h('div',{class:'devicebar'},button('تجهيز دون إنترنت',offlinePanel,'text-btn'),h('span',{id:'connection-status',class:'connection'},'جارٍ فحص المزامنة'),kiosk?button('زائر جديد',resetKiosk,'btn small'):button('وضع التاب',()=>{const u=new URL(location.href);u.searchParams.set('kiosk','1');location.href=u.href;},'text-btn')):null;
  const closing=branded?({
    rts_tech:['RTS / NEXT STEP','حوّل الفكرة إلى مسار رقمي قابل للتنفيذ.','اختر القدرة الأقرب لاحتياجك، شارك رأيك، واترك إشارة واضحة للخطوة التالية.'],
    easy_finance:['EASY / ONE MORE TAP','خطوتك التالية أسهل.','جرّب الخدمة التي تهمك، صوّت، أو اترك لنا ما تريد أن يصبح أبسط.'],
    tharawat_finance:['THARAWAT / NEXT PERSPECTIVE','الرؤية تبدأ من سؤال جيّد.','استكشف المسار الأقرب لك وشاركنا ما يستحق أن نراه من زاوية مختلفة.']
  })[c.template]:['EXPERIENCES THAT CONNECT','كل مشاركة بداية لفكرة جديدة.','استكشف المحتوى أو شارك برأيك. أنت تختار طريقة تفاعلك.'];
  const footerNav=branded?h('nav',{},page.event?h('a',{href:'/e/'+page.event.slug},'المعرض'):h('a',{href:'/'},'الفعالية'),button('الخصوصية والموافقة',openSitePolicies,'text-btn')):h('nav',{},h('a',{href:'/'},'المنصة'),button('طلب حساب للجهة',requestAccess,'text-btn'),button('الخصوصية والموافقة',openSitePolicies,'text-btn'));
  root.append(...(platform?[]:[h('section',{class:'closing-cta'+(branded?' exhibition-closing':'')},h('div',{},h('span',{class:'eyebrow'},closing[0]),h('h2',{},closing[1]),h('p',{},closing[2])),h('a',{href:second?sectionLink(second):'#',class:'btn'},branded?'شارك في التجربة':'استكشف التجربة',icon('arrow',18)))]),...(floating?[floating]:[]),h('footer',{class:'footer'+(branded?' exhibition-footer':'')},h('div',{},siteBrand('footer'),h('p',{},branded?'مساحة معرض حيّة للاستكشاف والتفاعل.':'تجربة تصنعها الجهة، ورأي يترك أثرًا.'),page.kind!=='platform'?h('small',{class:'platform-attribution'},'Powered by إيفنتنا · Live Experience Platform'):null),footerNav,h('small',{},'إيفنتنا · Live Experience & Insights Platform')));
  window.addEventListener('px-sync',connectionBar);window.addEventListener('online',connectionBar);window.addEventListener('offline',connectionBar);await connectionBar();activate();if(!preview&&page.kind!=='platform'){const visitKey='visited-'+page.id+'-'+session;if(!sessionStorage.getItem(visitKey)){await enqueue({id:crypto.randomUUID(),site_id:page.id,version:page.version,kind:'visit',visitor_id:visitor,session_id:session,source,target:'',payload:{},client_time:new Date().toISOString()});sessionStorage.setItem(visitKey,'1');}welcome();}
  if(kiosk&&!preview){let idle;const reset=()=>{clearTimeout(idle);idle=setTimeout(resetKiosk,120000);};for(const ev of ['pointerdown','keydown','touchstart'])document.addEventListener(ev,reset,{passive:true});reset();}
  refreshTimedContent();refreshPeople();const logoObserver=new MutationObserver(refreshPublicLogos);logoObserver.observe(document.documentElement,{attributes:true,attributeFilter:['data-appearance']});
  timers.push(setInterval(()=>{refreshResults();refreshTimedContent();},5000),setInterval(refreshPeople,60000));
  document.addEventListener('visibilitychange',()=>{if(!document.hidden){refreshResults();refreshTimedContent();refreshPeople();}});
  window.addEventListener('offline',()=>{clearPollResults('لا يوجد اتصال لتحديث النتائج؛ أُخفيت الأرقام السابقة.');if(peopleWasAvailable){peopleUnavailable=true;page.people=[];reconcilePeopleView();}});
  window.addEventListener('online',()=>{refreshResults();refreshPeople();});
  window.addEventListener('pagehide',()=>{for(const timer of timers)clearInterval(timer);stopCampaignRefresh?.();adObserver?.disconnect();logoObserver.disconnect();},{once:true});
}
