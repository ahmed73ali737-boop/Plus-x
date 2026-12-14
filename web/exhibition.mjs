function inWindow(record,at=Date.now()){return (!record.start||Date.parse(record.start)<=at)&&(!record.end||Date.parse(record.end)>at);}
function openPoll(record){return record.enabled&&record.status==='open'&&inWindow(record);}
function records(page,kind){const sections=page?.config?.sections,sectionFor={service:'services',offer:'offers',ad:'offers',fact:'facts',poll:'polls',question:'questions',media:'media'};return (page?.config?.records||[]).filter(r=>r.enabled&&(!kind||r.kind===kind)&&(!['offer','ad'].includes(r.kind)||inWindow(r))&&(!Array.isArray(sections)||!sectionFor[r.kind]||sections.some(s=>s.key===sectionFor[r.kind]&&s.enabled))).sort((a,b)=>(a.order||0)-(b.order||0));}
function first(page,kind){return records(page,kind).find(r=>kind!=='poll'||openPoll(r))||null;}
function text(v,fallback=''){return String(v||fallback).trim();}
function targetFor(ctx,page,r,fallback){return r?.code?ctx.itemLink(page.id,r.code):ctx.sectionLink(fallback);}
function action(ctx,label,href,klass='expo-btn primary'){return ctx.h('a',{class:klass,href},label,ctx.icon('arrow',18));}
function miniMetric(ctx,label,value,sub=''){return ctx.h('div',{class:'expo-mini-metric'},ctx.h('small',{},label),ctx.h('strong',{},String(value)),sub?ctx.h('span',{},sub):null);}
function guestHref(page){const slug=page.kind==='event'?page.slug:page.event?.slug||'';return slug?`/e/${slug}/guest`:'#';}
function empty(ctx,message){return ctx.h('div',{class:'expo-empty'},ctx.h('p',{},message));}
function factValue(record){if(record.display==='text')return text(record.body).slice(0,120)||'حقيقة نصية';if(['trend','comparison'].includes(record.display)&&Array.isArray(record.series)&&record.series.length)return record.series.length+' قيم منشورة';if(record.display==='timeline'&&Array.isArray(record.timeline)&&record.timeline.length)return record.timeline.length+' مراحل منشورة';return `${record.value??'—'}${record.unit?` ${record.unit}`:''}`;}

function rts(page,ctx){
 const services=records(page,'service').slice(0,6),facts=records(page,'fact').slice(0,3),poll=first(page,'poll'),questions=first(page,'question');
 const capabilities=services;
 const hero=ctx.h('section',{class:'expo-stage expo-rts-stage','aria-label':'RTS exhibition experience'},
   ctx.h('div',{class:'expo-rts-copy'},
     ctx.h('div',{class:'expo-status-line'},ctx.h('span',{class:'expo-live-dot'}),ctx.h('span',{},'RTS / EXHIBITION EXPERIENCE'),ctx.h('small',{},page.offline?'SAVED CONTENT':'PUBLISHED CONTENT')),
     ctx.h('p',{class:'expo-overline'},'EXPLORE · CONNECT · PARTICIPATE'),
     ctx.h('h1',{},text(page.config.title,'RTS')),
     ctx.h('p',{class:'expo-rts-tagline'},text(page.config.subtitle)),
     ctx.h('p',{class:'expo-rts-description'},text(page.config.description)),
     ctx.h('div',{class:'expo-actions'},action(ctx,'استكشف القدرات',ctx.sectionLink('services')),poll?action(ctx,'شارك في التصويت',targetFor(ctx,page,poll,'polls'),'expo-btn ghost'):questions?action(ctx,'شاركنا رأيك',ctx.sectionLink('questions'),'expo-btn ghost'):null,action(ctx,'بطاقة الزائر',guestHref(page),'expo-btn line'))),
   ctx.h('div',{class:'expo-rts-system','aria-label':'RTS system map'},
     ctx.h('div',{class:'expo-rts-system-head'},ctx.h('span',{},'CAPABILITY MAP'),ctx.h('span',{class:'expo-rts-pulse'},'● PUBLISHED')),
     ctx.h('div',{class:'expo-rts-core'},ctx.h('span',{class:'expo-rts-ring ring-a'}),ctx.h('span',{class:'expo-rts-ring ring-b'}),ctx.h('div',{class:'expo-rts-core-label'},ctx.h('small',{},'RTS CONTENT'),ctx.h('strong',{},String(Math.min(capabilities.length,5)).padStart(2,'0')),ctx.h('span',{},'قدرات معروضة في الخريطة'))),
     ctx.h('div',{class:'expo-rts-nodes'},capabilities.slice(0,5).map((r,i)=>ctx.h('a',{href:targetFor(ctx,page,r,'services'),class:'expo-rts-node','data-node':String(i+1)},ctx.h('span',{},String(i+1).padStart(2,'0')),ctx.h('strong',{},r.title)))),
     !capabilities.length?empty(ctx,'لم تُنشر خدمات أو قدرات في هذه الصفحة بعد.'):null,
     ctx.h('div',{class:'expo-rts-telemetry'},miniMetric(ctx,'PUBLISHED SERVICES',records(page,'service').length,'مواد منشورة'),miniMetric(ctx,'OPEN POLLS',records(page,'poll').filter(openPoll).length,'متاحة الآن'),miniMetric(ctx,'CONTENT MODE',page.offline?'SAVED':'PUBLISHED','نسخة المحتوى'))));
 const strip=ctx.h('section',{class:'expo-rts-strip'},
   ctx.h('div',{class:'expo-rts-strip-title'},ctx.h('small',{},'RTS CAPABILITY RAIL'),ctx.h('strong',{},'اختر نقطة وادخل التجربة مباشرة')),
   capabilities.length?ctx.h('div',{class:'expo-rts-cap-grid'},capabilities.slice(0,6).map((r,i)=>ctx.h('a',{class:'expo-rts-cap',href:targetFor(ctx,page,r,'services')},ctx.h('span',{},`0${i+1}`.slice(-2)),ctx.h('strong',{},r.title),ctx.h('small',{},r.body||'افتح التفاصيل المنشورة')))):empty(ctx,'ستظهر هنا الخدمات التي تنشرها الجهة.'),
   facts.length?ctx.h('div',{class:'expo-rts-facts'},facts.map(f=>miniMetric(ctx,f.title,factValue(f),f.source||'المصدر غير محدد'))):null);
 return {hero,after:strip,mode:'rts'};
}

function easy(page,ctx){
 const services=records(page,'service').slice(0,6),poll=first(page,'poll'),offer=first(page,'offer');
 const quick=services;
 const hero=ctx.h('section',{class:'expo-stage expo-easy-stage','aria-label':'Easy exhibition experience'},
   ctx.h('div',{class:'expo-easy-copy'},
     ctx.h('span',{class:'expo-easy-badge'},ctx.h('span',{class:'expo-live-dot'}),'EASY LIVE · EXHIBITION MODE'),
     ctx.h('h1',{},text(page.config.title,'Easy')),
     ctx.h('p',{class:'expo-easy-tagline'},text(page.config.subtitle)),
     ctx.h('p',{class:'expo-easy-description'},text(page.config.description)),
     ctx.h('div',{class:'expo-actions'},action(ctx,'ابدأ جولة Easy',ctx.sectionLink('services'),'expo-btn easy-primary'),poll?action(ctx,'صوّت الآن',targetFor(ctx,page,poll,'polls'),'expo-btn easy-soft'):null,action(ctx,'بطاقة الزائر',guestHref(page),'expo-btn easy-line')),
     ctx.h('div',{class:'expo-easy-trust'},ctx.h('span',{},'● تجربة بدون تسجيل إجباري'),ctx.h('span',{},page.offline?'● محتوى محفوظ على الجهاز':'● محتوى منشور'))),
   ctx.h('div',{class:'expo-easy-device-wrap'},
     ctx.h('div',{class:'expo-easy-halo halo-a'}),ctx.h('div',{class:'expo-easy-halo halo-b'}),
     ctx.h('div',{class:'expo-easy-phone'},
       ctx.h('div',{class:'expo-easy-phone-top'},ctx.h('span',{class:'expo-easy-avatar'},'E'),ctx.h('div',{},ctx.h('small',{},'مرحبًا بك في'),ctx.h('strong',{},'Easy Experience')),ctx.h('span',{class:'expo-easy-signal'},'◉')),
       ctx.h('div',{class:'expo-easy-balance'},ctx.h('small',{},'اختَر ما يهمك اليوم'),ctx.h('strong',{},'كل شيء أقرب'),ctx.h('span',{},'استكشف · صوّت · قيّم')),
       quick.length?ctx.h('div',{class:'expo-easy-quick'},quick.slice(0,4).map((r,i)=>ctx.h('a',{href:targetFor(ctx,page,r,'services'),class:'expo-easy-quick-item'},ctx.h('span',{class:'expo-easy-quick-icon'},['↗','◌','⌁','◎'][i]||'•'),ctx.h('strong',{},r.title)))):empty(ctx,'لم تُنشر خدمات في هذه الصفحة بعد.'),
       offer?ctx.h('a',{class:'expo-easy-offer',href:targetFor(ctx,page,offer,'offers')},ctx.h('span',{},'عرض المعرض'),ctx.h('strong',{},offer.title),ctx.icon('arrow',17)):null)));
 const rail=ctx.h('section',{class:'expo-easy-journey'},
   ctx.h('div',{class:'expo-easy-journey-head'},ctx.h('span',{class:'expo-overline'},'ONE TAP JOURNEY'),ctx.h('h2',{},'اكتشف Easy بطريقتك'),ctx.h('p',{},'افتح الخدمة للتعرف على محتواها المنشور، أو شارك برأيك من الأقسام المتاحة.')),
   quick.length?ctx.h('div',{class:'expo-easy-feature-grid'},quick.slice(0,8).map((r,i)=>ctx.h('a',{class:'expo-easy-feature',href:targetFor(ctx,page,r,'services')},ctx.h('span',{class:'expo-easy-feature-num'},String(i+1).padStart(2,'0')),ctx.h('strong',{},r.title),ctx.h('p',{},r.body||'افتح التجربة وتعرّف على التفاصيل.'),ctx.h('span',{class:'expo-easy-open'},'افتح التجربة ←')))):empty(ctx,'لا توجد خدمات منشورة للاستكشاف حاليًا.'));
 return {hero,after:rail,mode:'easy'};
}

function tharawat(page,ctx){
 const services=records(page,'service').slice(0,5),facts=records(page,'fact').slice(0,3),poll=first(page,'poll'),offer=first(page,'offer');
 const hero=ctx.h('section',{class:'expo-stage expo-tharawat-stage','aria-label':'Tharawat exhibition experience'},
   ctx.h('div',{class:'expo-tharawat-copy'},
     ctx.h('div',{class:'expo-tharawat-monogram'},'ث'),
     ctx.h('span',{class:'expo-tharawat-edition'},'THARAWAT · EXHIBITION EDITION'),
     ctx.h('h1',{},text(page.config.title,'ثروات')),
     ctx.h('p',{class:'expo-tharawat-tagline'},text(page.config.subtitle)),
     ctx.h('p',{class:'expo-tharawat-description'},text(page.config.description)),
     ctx.h('div',{class:'expo-actions'},action(ctx,'استكشف الرؤية',ctx.sectionLink('services'),'expo-btn tharawat-primary'),poll?action(ctx,'شارك بصوتك',targetFor(ctx,page,poll,'polls'),'expo-btn tharawat-ghost'):null,action(ctx,'بطاقة الزائر',guestHref(page),'expo-btn tharawat-line'))),
   ctx.h('div',{class:'expo-tharawat-horizon'},
     ctx.h('div',{class:'expo-tharawat-orbit'},ctx.h('span',{class:'orbit orbit-1'}),ctx.h('span',{class:'orbit orbit-2'}),ctx.h('div',{class:'expo-tharawat-orbit-core'},ctx.h('small',{},'PUBLISHED PERSPECTIVE'),ctx.h('strong',{},facts[0]?factValue(facts[0]):'—'),ctx.h('span',{},facts[0]?.title||'لا توجد حقيقة منشورة'))),
     ctx.h('div',{class:'expo-tharawat-notes'},
       facts.slice(0,3).map((f,i)=>ctx.h('a',{href:targetFor(ctx,page,f,'facts'),class:'expo-tharawat-note'},ctx.h('span',{},`0${i+1}`.slice(-2)),ctx.h('strong',{},f.title),ctx.h('small',{},f.source||'المصدر غير محدد'))),
       !facts.length?empty(ctx,'لم تُنشر حقائق أو أرقام في هذه الصفحة بعد.'):null,
       offer?ctx.h('a',{href:targetFor(ctx,page,offer,'offers'),class:'expo-tharawat-note offer'},ctx.h('span',{},'NOW'),ctx.h('strong',{},offer.title),ctx.h('small',{},'Explore opportunity')):null)));
 const salon=ctx.h('section',{class:'expo-tharawat-salon'},
   ctx.h('div',{class:'expo-tharawat-salon-head'},ctx.h('span',{class:'expo-tharawat-rule'}),ctx.h('div',{},ctx.h('small',{},'THARAWAT DISCOVERY SALON'),ctx.h('h2',{},'من المعلومة إلى مساحة حوار')),ctx.h('span',{class:'expo-tharawat-rule'})),
   services.length?ctx.h('div',{class:'expo-tharawat-service-grid'},services.map((r,i)=>ctx.h('a',{class:'expo-tharawat-service',href:targetFor(ctx,page,r,'services')},ctx.h('span',{class:'expo-tharawat-index'},String(i+1).padStart(2,'0')),ctx.h('div',{},ctx.h('strong',{},r.title),ctx.h('p',{},r.body||'افتح التفاصيل المنشورة للخدمة.')),ctx.h('span',{class:'expo-tharawat-arrow'},'↙')))):empty(ctx,'لا توجد خدمات منشورة في هذه الصفحة حاليًا.'));
 return {hero,after:salon,mode:'tharawat'};
}

export function exhibitionExperience(page,ctx){
 const tpl=page?.config?.template||'';
 if(tpl==='rts_tech')return rts(page,ctx);
 if(tpl==='easy_finance')return easy(page,ctx);
 if(tpl==='tharawat_finance')return tharawat(page,ctx);
 return null;
}
