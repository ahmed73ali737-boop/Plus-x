import {gateBackupPanel} from './gate-backup.mjs';
import {setupPanel} from './event-setup.mjs';
import {runtimePanel} from './runtime-setup.mjs';
import {reportButton,directoryFilters} from './custom-reports.mjs';
import {renderDeviceOperations} from './device-operations.mjs';
import {renderLegal} from './admin-legal.mjs';
import {renderAccessPolicies} from './access-policy.mjs';
import {renderCampaigns} from './admin-campaigns.mjs';
import {openRegisteredMediaUpload} from './registered-media.mjs';
import {ownerRecoveryAdminPage} from './tenant-owner-recovery.mjs';
import {renderMetricsDashboard} from './admin-metrics.mjs';
import {platformFaqPage} from './tenant-faq.mjs';
import {tenantOwnershipSetup} from './tenant-ownership-setup.mjs';
import {planCatalog} from './plan-catalog.mjs';
import {renderCertificates} from './certificates.mjs';
import {openRecovery,passwordPair,validatePasswords,resetManagedPassword} from './account.mjs';
import {preferencePanel} from './preferences.mjs';
import {icon} from './icons.mjs';
import{sessionResourceKey,newRequestKey,h,root,api,field,selectField,check,button,modal,toast,brand,labels,types,setCSRF,msg,isoToLocalInput,localInputToISO}from'./ui.mjs';
import {backup,saveDeviceToken} from './offline.mjs';
import {attendanceDashboard} from './admission-live.mjs';
import {renderInvitations,renderReception} from './invitations.mjs';
import {renderCommittee} from './committee.mjs';
import {admissionDesk} from './admission-desk.mjs';
import {storyboard} from './storyboard.mjs';
let stopCampaigns=()=>{},stopOwnerRecovery=()=>{};
let siteSelectionRevision=0,adminViewRevision=0,requestedSiteId=null;
let user,allSites=[],current,tab=new URLSearchParams(location.search).get('certificates')==='legacy'?'certificates':'overview',host;
const tabs=[['overview','نظرة عامة'],['setup','إعداد الفعالية'],['identity','الهوية والقالب'],['legal','السياسة وإثبات الموافقة'],['sections','أقسام الصفحة'],['organizations','المؤسسات والمشاركات'],['guests','الزوار و QR'],['invitations','الدعوات وتأكيد الحضور'],['certificates','الشهادات'],['committee','اللجان والصلاحيات'],['content','الفعالية والخدمات'],['storyboard','ترتيب التجربة'],['questions','إدخال الأسئلة'],['polls','التصويت'],['ratings','التقييم والملاحظات'],['ads','الإعلانات والعروض'],['campaigns','الحملات ومراجعة العرض'],['facts','الحقائق والأرقام'],['import','Excel / CSV'],['metrics','النتائج والتقارير'],['preview','معاينة الصفحة'],['devices','الأجهزة والطرفيات'],['users','الحسابات'],['account_requests','طلبات الحسابات'],['audit','السجل والتدقيق'],['plan_catalog','دليل الباقات'],['access_policy','سياسة غير المشتركين'],['faq','الأسئلة الشائعة'],['tenant_ownership_setup','إعداد ملكية الموارد'],['owner_recovery','استعادة ملكية المساحات'],['messaging','مزود الرسائل'],['runtime','الخادم والربط'],['settings','الإعدادات والإشعارات']];
async function save(site=current,{notify=true}={}){const x=await api('/api/admin/sites/'+site.id,{draft_rev:site.draft_rev,config:site.draft},'PUT');site.draft_rev=x.draft_rev;if(notify)toast(current===site?'حُفظت المسودة. اضغط نشر لتظهر للزوار.':'حُفظت مسودة '+site.draft.title+'. اضغط نشر لتظهر للزوار.');return x;}
async function reload(){const siteId=current.id;if(requestedSiteId!==siteId)return;if(await selectSite(siteId))await renderTab();}

const admissionTools={guests:'guests.read',invitations:'invitations.manage',committee:'committee.manage',certificates:'certificates.manage'};
function visibleTab(key){
  if(key==='setup')return current.kind==='event'&&current.can_manage===true;
  if(['runtime','faq','messaging','plan_catalog','access_policy','tenant_ownership_setup','owner_recovery'].includes(key))return user.role==='platform';
  if(key==='account_requests')return !!user.can_review_account_requests||['platform','organizer'].includes(user.role);
  if(current.organization_only)return ['organizations','settings'].includes(key);
  if(key==='certificates'&&user.self_certificates&&new URLSearchParams(location.search).get('certificates')!=='legacy')return true;
  if(Object.hasOwn(admissionTools,key))return current.kind==='event'&&current.permissions?.includes(admissionTools[key]);
  if(current.can_manage===false)return key==='settings'||(key==='metrics'&&!current.admission_only);
  return key!=='users'||user.role!=='agency';
}
const studioGroups=[
  ['إدارة الفعالية','grid',['overview','setup','organizations','guests','invitations','certificates','committee']],
  ['تصميم التجربة','layers',['identity','sections','content','storyboard','import','preview']],
  ['التفاعل والنتائج','chart',['questions','polls','ratings','ads','campaigns','facts','metrics']],
  ['إدارة المنصة','building',['plan_catalog','users','account_requests','access_policy','tenant_ownership_setup','owner_recovery','messaging','faq']],
  ['التشغيل والأمان','shield',['devices','legal','audit','runtime','settings']]
];
function navButtons(){
  const available=tabs.filter(([key])=>visibleTab(key));
  function entry([key,label]){
    const item=button(label,async()=>{
      if(!canLeaveEditor())return;
      tab=key;
      await renderTab();
      if(matchMedia('(max-width: 960px)').matches)host.focus();
    },'nav-item'+(tab===key?' active':''));
    item.dataset.tab=key;
    if(tab===key)item.setAttribute('aria-current','page');
    return item;
  }
  const groups=studioGroups.map(([name,symbol,keys])=>{
    const items=available.filter(([key])=>keys.includes(key));
    return items.length?h('section',{class:'nav-group','aria-label':name},
      h('h2',{},icon(symbol,17),name),items.map(entry)):null;
  });
  const other=available.filter(([key])=>!studioGroups.some(([, ,keys])=>keys.includes(key)));
  return [...groups.filter(Boolean),...other.map(entry)];
}
export async function adminPage(){try{const me=await api('/api/auth/me');user=me.user;setCSRF(me.csrf,me.idle_timeout_seconds);}catch(error){
  if(error.status===401)return loginPage();
  root.replaceChildren(h('main',{class:'error-page'},h('h1',{},'تعذر التحقق من الجلسة'),
    h('p',{role:'alert'},'تحقق من الاتصال ثم أعد المحاولة.'),
    button('إعادة المحاولة',()=>location.reload()),h('a',{href:'/',class:'text-btn'},'الرئيسية')));
  return;
}if(user.must_change_password)return forcePasswordChange();try{const certificates=await api("/api/self-certificates/access");user.self_certificates=certificates.can_manage||certificates.has_history;}catch{user.self_certificates=false;}if(user.role==='attendee'&&!user.management_access){location.href='/account';return;}try{await loadSites();}catch(e){if(user.self_certificates&&e.status===403){location.href='/certificates';return;}throw e;}}
async function selectSite(id){
  const generation=++siteSelectionRevision;requestedSiteId=id;
  try{
  const item=allSites.find(x=>x.id===id);
  const next=item?.organization_only?{...item,can_manage:false,draft:{title:item.title,records:[],sections:[]},permissions:[],draft_rev:0,published_version:0}:item?.admission_only
    ?{...item,kind:'event',can_manage:false,draft:{title:item.title,records:[],sections:[]},draft_rev:0,published_version:0}
    :await api('/api/admin/sites/'+id);
  if(next.kind==='event'){
    // Site editors can hold no admission assignment. The permissions
    // endpoint requires guests.read, so consult the scoped directory first.
    const events=activeRoute?(await api('/api/admin/admission/events')).events:admissionEvents;
    next.permissions=events.find(event=>event.id===id)?.permissions||[];
    if(next.admission_only&&!next.permissions.includes('guests.read'))throw new Error('انتهى تكليفك لهذه الفعالية. حدّث الصفحة لمراجعة المساحات المتاحة.');
  }
  // Commit the workspace only after its permissions have loaded successfully.
  if(generation!==siteSelectionRevision)return false;
  current=next;
  if(!visibleTab(tab)){
    const requestedTool=tab;
    tab=current.organization_only?'organizations':(current.permissions||[]).includes('guests.read')?'guests':current.can_manage===false?'settings':'overview';
    if(requestedTool!=='overview')toast('لم يعد التبويب السابق متاحًا ضمن صلاحيات مساحة العمل الحالية.');
  }
  return true;
  }catch(error){if(generation!==siteSelectionRevision)return false;requestedSiteId=current?.id||null;throw error;}
}
function studioURL(site, tool) {
  const url=new URL(location.href);
  url.searchParams.set('site',site);
  url.searchParams.set('tab',tool);
  return url;
}

let activeRoute;
function trackStudioRoute(){
  const route=studioURL(current.id,tab);
  const label=tabs.find(([key])=>key===tab)?.[1];
  document.title=[label,current.draft.title,'إيفنتنا'].filter(Boolean).join(' | ');
  if(!['https:','http:'].includes(location.protocol))return;
  if(!activeRoute){
    // Keep the plain login URL until the user navigates within the studio.
    const params=new URLSearchParams(location.search);
    history.replaceState({studio:true},'',params.has('site')||params.has('tab')?route:location.href);
    window.addEventListener('popstate',event=>{
      // Re-open through the authorized loader, including when permissions changed.
      if(event.state?.studio && location.search!==activeRoute.search){
        if(!canLeaveEditor()){
          history.pushState({studio:true},'',activeRoute);
          return;
        }
        activeEditor?.detach();
        location.reload();
      }
    });
  }else if(activeRoute.search!==route.search){
    history.replaceState({studio:true},'',activeRoute);
    history.pushState({studio:true},'',route);
  }
  activeRoute=route;
}

function savedSite(){
  try{return sessionStorage.getItem('px-admin-site');}catch{return null;}
}
function rememberSite(id){
  try{sessionStorage.setItem('px-admin-site',id);}catch{/* Navigation also works without session storage. */}
}

let admissionEvents=[];
async function loadSites(preferredSite){
  const [result,admission]=await Promise.all([api('/api/admin/sites'),api('/api/admin/admission/events')]);
  allSites=result.sites;
  admissionEvents=admission.events||[];
  for(const e of admission.events||[])if(!allSites.some(x=>x.id===e.id))allSites.push({...e,kind:'event',admission_only:true});
  if(!allSites.length){
    const orgs=await api('/api/admin/organizations');
    allSites=(orgs.organizations||[]).map(o=>({id:'organization:'+o.id,kind:'organization',organization_only:true,title:o.name}));
  }
  if(!allSites.length){
    if(user.self_certificates){location.href='/certificates';return;}
    root.replaceChildren(h('main',{class:'error-page'},
      h('h1',{},'لا توجد مساحة إدارة متاحة حاليًا'),
      h('p',{},'تحقق من وقت المناوبة أو راجع المنظّم لتأكيد تكليفك.'),
      h('a',{class:'btn',href:'/account'},'حسابي'),h('a',{class:'text-btn',href:'/'},'تصفّح الفعاليات')));
    return;
  }
  const params=new URLSearchParams(location.search);
  const requested=preferredSite??params.get('site');
  const chosen=allSites.find(x=>x.id===(requested??savedSite()));
  if(!chosen && requested!==null){
    root.replaceChildren(h('main',{class:'error-page'},h('h1',{},'مساحة العمل غير متاحة'),
      h('p',{},'تحقق من الرابط أو من صلاحيات الحساب الحالي.'),
      h('a',{class:'btn',href:'/admin'},'فتح مساحاتي المتاحة'),h('a',{href:'/account',class:'text-btn'},'حسابي')));
    return;
  }
  const tool=params.get('tab');
  if(!activeRoute && tool){
    if(tabs.some(([key])=>key===tool))tab=tool;
    else toast('هذا التبويب غير متاح. تم فتح مساحة العمل.',true);
  }
  if(!await selectSite((chosen||allSites.find(x=>x.id===user.scope_id)||allSites[0]).id))return;
  rememberSite(current.id);
  shell();
  await renderTab();
}
function studioMenu(){
  const toggle=h('button',{type:'button',class:'studio-menu-toggle','aria-expanded':'false','aria-controls':'admin-nav'},
    icon('grid',18),h('span',{},'كل الأدوات'));
  const menu=h('nav',{id:'admin-nav','aria-label':'أدوات الإدارة'},navButtons());
  const search=h('input',{type:'search',placeholder:'ابحث في الأدوات','aria-label':'ابحث في أدوات الإدارة','aria-controls':menu.id});
  const status=h('span',{role:'status',class:'studio-search-status'});
  const wrapper=h('div',{class:'studio-menu'},toggle,h('div',{class:'studio-search'},search,status),menu);
  function normalize(text){
    return text.normalize('NFKD').replace(/[\u0640\u064b-\u065f]/g,'').toLowerCase();
  }
  function filterTools(){
    const words=normalize(search.value.trim()).split(/\s+/);
    let count=0;
    for(const item of menu.querySelectorAll('.nav-item')){
      const section=item.closest('.nav-group')?.getAttribute('aria-label')||'';
      const text=normalize(section+' '+item.textContent);
      item.hidden=!words.every(word=>text.includes(word));
      if(!item.hidden)count++;
    }
    for(const group of menu.querySelectorAll('.nav-group')){
      group.hidden=!group.querySelector('.nav-item:not([hidden])');
    }
    status.textContent=!search.value.trim()?'':count?'نتائج البحث: '+count:'لا توجد أداة مطابقة';
    menu.scrollTop=0;
  }
  search.addEventListener('input',filterTools);
  search.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&search.value){
      event.preventDefault();event.stopPropagation();search.value='';filterTools();
    }
  });
  function expand(open){
    toggle.setAttribute('aria-expanded',String(open));
    toggle.lastElementChild.textContent=open?'طي القائمة':'كل الأدوات';
    wrapper.classList.toggle('expanded',open);
    if(!open){search.value='';filterTools();alignStudioMenu();}
  }
  toggle.addEventListener('click',()=>expand(!wrapper.classList.contains('expanded')));
  menu.addEventListener('click',event=>{if(event.target.closest('.nav-item'))expand(false);},true);
  wrapper.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&wrapper.classList.contains('expanded')){
      expand(false);toggle.focus();
    }
  });
  return wrapper;
}
function alignStudioMenu(){
  const menu=document.getElementById('admin-nav');
  if(!menu||!matchMedia('(max-width:960px)').matches)return;
  const item=menu.querySelector('[aria-current=page]');
  if(!item)return;
  const active=item.getBoundingClientRect(),bounds=menu.getBoundingClientRect();
  menu.scrollLeft+=active.left+active.width/2-bounds.left-bounds.width/2;
}
function shell(){document.documentElement.style.setProperty('--accent','#176B73');root.replaceChildren();const selector=selectField('مساحة العمل',allSites.map(x=>[x.id,siteLabel(x)]),current.id);selector.input.addEventListener('change',async()=>{try{
    if(!canLeaveEditor()){selector.input.value=current.id;return;}
    if(await selectSite(selector.input.value)){rememberSite(current.id);await renderTab();}
  }catch(e){selector.input.value=current.id;toast(msg(e),true);}});const sidebar=h('aside',{class:'sidebar'},brand('إيفنتنا Studio'),h('a',{class:'studio-profile',href:'/account',title:'حسابي'},icon('profile',17),user.name),h('span',{class:'role-badge'},({platform:'المدير العام',organizer:'إدارة المنظم',agency:'إدارة الجهة',member:'فريق الفعالية',attendee:'حساب شخصي · وصول معتمد'})[user.role]),selector.node,reportButton(()=>({host,site:current,section:tab})),user.self_certificates?h('a',{href:'/certificates',class:'nav-item'},'خدمة الشهادات'):null,studioMenu(),h('a',{class:'studio-account',href:'/account/tenants'},icon('grid',18),'مساحات العمل'),button('تسجيل الخروج',async()=>{if(!canLeaveEditor())return;await api('/api/auth/logout',{});activeEditor?.detach();setCSRF('');location.href='/admin';},'text-btn'));host=h('main',{class:'admin-main',tabindex:'-1'});root.append(h('div',{class:'admin-layout'},sidebar,host));}
async function renderTab(){
  const expected=adminViewRevision+1;
  try{await showTab();}
  catch(error){
    if(expected!==adminViewRevision)return;
    const denied=[401,403,404].includes(error.status);
    host.replaceChildren(h('section',{class:'card form-card'},
      h('h2',{},denied?'تعذّر الوصول إلى القسم':'تعذّر تحميل القسم'),
      h('p',{role:'alert'},denied?'راجع صلاحية حسابك أو وقت المناوبة.':msg(error)),
      denied?h('a',{class:'btn',href:'/admin'},'تحديث صلاحيات الحساب'):button('إعادة المحاولة',renderTab),
      h('a',{class:'text-btn',href:'/account'},'حسابي')));
  }
}
async function showTab(){
  activeEditor?.detach();
  activeEditor=null;
  host.dataset.tool=tab;
  trackStudioRoute();
  const viewRevision=++adminViewRevision,pageSite=current;stopMetrics();stopCampaigns();stopCampaigns=()=>{};stopOwnerRecovery();stopOwnerRecovery=()=>{};const navigation=document.getElementById('admin-nav');
  if(navigation){
    navigation.replaceChildren(...navButtons());
    const search=navigation.parentElement.querySelector('.studio-search input');
    if(search?.value){search.value='';search.dispatchEvent(new Event('input'));}
  }
  alignStudioMenu();if(tab==='faq')return platformFaqPage(host);if(tab==='owner_recovery'){stopOwnerRecovery=ownerRecoveryAdminPage(host,{isActive:()=>tab==='owner_recovery'&&adminViewRevision===viewRevision});return;}if(tab==='tenant_ownership_setup'){const panel=h('section',{});host.replaceChildren(h('div',{class:'admin-heading'},h('h1',{},'إعداد ملكية الموارد')),panel);return tenantOwnershipSetup(panel);}if(tab==='access_policy')return renderAccessPolicies({host,user,isActive:()=>tab==='access_policy'&&adminViewRevision===viewRevision});if(tab==='plan_catalog'){const panel=h('section',{});host.replaceChildren(panel);return planCatalog(panel);}host.replaceChildren(h('div',{class:'admin-heading'},h('div',{},h('span',{class:'eyebrow'},'إيفنتنا  /  إدارة المساحة'),h('h1',{},tabs.find(x=>x[0]===tab)?.[1]||''),h('p',{class:'muted'},current.draft.title)),current.can_manage!==false?h('div',{class:'actions'},h('span',{class:'tag'},`مسودة ${current.draft_rev} · منشور ${current.published_version}`),button('نشر التغييرات',async()=>{
  if(current?.id!==pageSite.id||adminViewRevision!==viewRevision||requestedSiteId!==pageSite.id)return;
  const selectionRevision=siteSelectionRevision;
  await api('/api/admin/sites/'+pageSite.id+'/publish',{draft_rev:pageSite.draft_rev});toast('نُشرت نسخة جديدة.');if(current?.id===pageSite.id&&adminViewRevision===viewRevision&&siteSelectionRevision===selectionRevision)await reload();},'btn studio-publish'),publicPath()?h('a',{class:'btn secondary',href:publicPath(),target:'_blank',rel:'noopener'},'الصفحة العامة'):null,h('a',{class:'btn secondary',href:'/live/'+encodeURIComponent(current.slug),target:'_blank',rel:'noopener'},'شاشة العرض الحية')):null));host.append(h('div',{class:'notice small'},'تجربة خاضعة للمراجعة · تغييرات المسودة لا تظهر تلقائيًا للجمهور · المحتوى النموذجي ليس معلومات حقيقية.'));
if(tab==='setup'){
  const publish=host.querySelector('.studio-publish');
  publish.closest('.actions').hidden=true;
  return setupPanel({host,site:pageSite,can:visibleTab,draftEditor,sessionTime,canLeave:canLeaveEditor,publish,
    detach:()=>{activeEditor?.detach();activeEditor=null;},
    open:async key=>{
      if(current!==pageSite||!visibleTab(key)||!canLeaveEditor())return;
      tab=key;
      await renderTab();
      host.focus();
    }});
}
if(visibleTab('setup')&&['overview','committee','devices','invitations','guests','identity','content','legal','preview','users'].includes(tab)){
  host.append(button(tab==='overview'?'إعداد الفعالية خطوة بخطوة':'العودة إلى إعداد الفعالية',async()=>{
    if(!canLeaveEditor())return;
    tab='setup';await renderTab();host.focus();
  },tab==='overview'?'btn setup-entry':'text-btn setup-entry'));
}
if(tab==='certificates'){if(user.self_certificates&&new URLSearchParams(location.search).get('certificates')!=='legacy'){location.href='/certificates';return;}return renderCertificates({host,current,user});}if(tab==='invitations')return renderInvitations({host,current,user});if(tab==='committee')return renderCommittee({host,current,user});if(tab==='guests'&&(!current.can_manage||!current.permissions.includes('policy.manage'))){
  const desk=h('section',{class:'role-desk'});
  host.append(desk);
  return admissionDesk({host:desk,current,user});
}
if(tab==='runtime')return runtimePanel(host);if(tab==='overview')return overview();if(tab==='identity')return identity();if(tab==='legal')return renderLegal({host,site:pageSite,save,isActive:()=>current===pageSite&&tab==='legal'&&adminViewRevision===viewRevision});if(tab==='sections')return sections();if(tab==='organizations')return organizationsTab();if(tab==='guests')return guestsTab(pageSite);if(tab==='storyboard')return storyboard({host,current,saveDraft:save});if(tab==='questions')return questionsManager();if(tab==='polls')return pollsManager();if(tab==='ratings')return ratingsManager();if(['content','ads','facts'].includes(tab))return content();if(tab==='import')return imports();if(tab==='metrics')return metrics();if(tab==='campaigns'){stopCampaigns=renderCampaigns({host,current:pageSite,user,isActive:()=>current===pageSite&&tab==='campaigns'&&adminViewRevision===viewRevision,onOpenAds:async()=>{tab='ads';await renderTab();}});return;}if(tab==='preview')return preview();if(tab==='devices')return devicesTab(pageSite);if(tab==='account_requests')return accountRequestsPanel();if(tab==='users')return users();if(tab==='audit')return auditTab();if(tab==='messaging')return messagingTab();if(tab==='settings')return settings();}
function publicPath(){
  if(current.kind==='platform')return '/';
  if(!current.slug)return null;
  const slug=encodeURIComponent(current.slug);
  if(current.kind==='event')return '/e/'+slug;
  const parent=current.event_slug||allSites.find(site=>site.id===current.event_id)?.slug;
  return parent?'/e/'+encodeURIComponent(parent)+'/p/'+slug:null;
}

function studioShortcuts(title,descriptions){
  const items=[];
  for(const [key,description] of descriptions){
    if(!visibleTab(key))continue;
    const label=tabs.find(([id])=>id===key)[1];
    const symbols={content:'calendar',guests:'ticket',invitations:'message',committee:'profile',devices:'grid',
      metrics:'chart',identity:'spark',sections:'layers',legal:'shield',messaging:'message'};
    const link=h('a',{class:'studio-shortcut',href:studioURL(current.id,key).href},
      h('span',{class:'shortcut-icon'},icon(symbols[key],21)),h('span',{class:'shortcut-copy'},h('strong',{},label),h('small',{},description)),icon('arrow',18));
    link.addEventListener('click',async event=>{
      if(event.button!==0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
      event.preventDefault();
      tab=key;
      try{await renderTab();host.focus();host.scrollIntoView({block:'start'});}
      catch(error){toast(msg(error),true);}
    });
    items.push(link);
  }
  if(items.length)host.append(h('section',{class:'studio-shortcuts','aria-label':title},
    h('h2',{},title),h('div',{},items)));
}

function eventChecklist(){
  if(current.permissions.includes('guests.read')){
    host.append(h('h2',{},'الحضور ومتابعة البوابات'));
    void attendanceDashboard(host,current.id).refresh();
  }
  const records=current.draft.records;
  const sessions=records.filter(item=>item.kind==='session'&&item.enabled);
  const missing=sessions.filter(item=>!item.start||!item.end).length;
  studioShortcuts('متابعة الفعالية',[
    ['content',sessions.length?'جلسات مفعّلة: '+sessions.length+' · دون وقت بداية أو نهاية: '+missing:'أضف الجلسات والأماكن والمتحدثين'],
    ['guests','راجع التسجيل والسعة وسياسة الدخول'],
    ['invitations','تابع الردود وحالات الحضور'],
    ['committee','راجع أعضاء الفريق وصلاحياتهم'],
    ['devices','تحقق من الاتصال وآخر مزامنة'],
    ['metrics','راجع الزيارات ونتائج التفاعل']
  ]);
}

function settingsDirectory(){
  if(current.kind==='event'){
    const capabilities=[['guests.read','عرض الزوار'],['guests.register','تسجيل الزوار'],['guests.checkin','تأكيد الدخول'],
      ['guests.export','تصدير الزوار'],['invitations.manage','إدارة الدعوات'],['invitations.review','مراجعة الردود'],
      ['committee.manage','إدارة اللجنة'],['policy.manage','سياسة الدخول'],['certificates.manage','إدارة الشهادات']];
    const grants=capabilities.filter(([key])=>current.permissions.includes(key));
    host.append(h('section',{class:'card role-summary'},h('h2',{},'صلاحياتك في هذه الفعالية'),
      h('p',{class:'muted'},current.draft.title),h('div',{class:'actions'},
        current.can_manage?h('span',{class:'tag'},'تحرير الموقع ونشره'):null,
        !current.admission_only?h('span',{class:'tag'},'تقارير الفعالية'):null,
        grants.map(([,label])=>h('span',{class:'tag'},label)))));
  }
  const search=field('بحث في الإعدادات','search','',{placeholder:'مثل البوابات أو الأدوار أو الشعار'});
  const feedback=h('p',{role:'status',class:'muted small'});
  const searchBox=h('div',{class:'settings-search'},search.node,button('مسح البحث',()=>{
    search.input.value='';filter();search.input.focus();
  },'text-btn'),feedback);
  host.append(searchBox);
  studioShortcuts('إعدادات مساحة العمل',[
    ['setup','خطوات إنشاء الفعالية وتجهيزها للنشر'],['identity','الشعار والألوان والمكان والمواعيد'],
    ['sections','ترتيب المحتوى وإظهار الأقسام'],['legal','الموافقة والخصوصية وسجل الإصدارات'],
    ['organizations','المؤسسات والمشاركات'],['metrics','التقارير والإحصائيات']]);
  studioShortcuts('الحضور والتشغيل',[
    ['guests','دليل الزوار والبوابات وسياسة الدخول'],['invitations','السعة والدعوات والردود'],
    ['devices','ربط الأجهزة والطرفيات وفترات العمل'],['committee','أدوار الفريق والصلاحيات والمناوبات']]);
  studioShortcuts('الحسابات وإدارة المنصة',[
    ['users','الحسابات المرتبطة بالمساحة'],['account_requests','طلبات الحسابات والتفعيل'],
    ['access_policy','الوصول قبل منح الاشتراك'],['audit','تتبّع التغييرات والمسؤول عنها'],
    ['runtime','الخادم والروابط وقاعدة البيانات وإعدادات التشغيل'],['messaging','المزوّد ومعاينة التهيئة']]);
  const groups=[...host.querySelectorAll('.studio-shortcuts')];
  searchBox.hidden=!groups.length;
  function filter(){
    const normalize=value=>value.toLowerCase().replace(/[أإآ]/g,'ا').replace(/[ًٌٍَُِّْـ]/g,'').trim();
    const words=normalize(search.input.value).split(/\s+/);
    let count=0;
    for(const group of groups){
      for(const item of group.querySelectorAll('.studio-shortcut')){
        const text=normalize([group.querySelector('h2'),...item.querySelectorAll('strong,small')].map(node=>node.textContent).join(' '));
        item.hidden=!words.every(word=>text.includes(word));
        if(!item.hidden)count++;
      }
      group.hidden=!group.querySelector('.studio-shortcut:not([hidden])');
    }
    feedback.textContent=count?'الأدوات المتاحة '+count:'لا توجد إعدادات مطابقة ضمن صلاحياتك.';
  }
  search.input.addEventListener('input',filter);
  filter();
}
async function overview(){host.append(h('div',{class:'kpi-grid'},[['مواد المحتوى',current.draft.records.length],['أقسام مفعّلة',current.draft.sections.filter(s=>s.enabled).length],['مساحات متاحة لحسابك',allSites.length],['نسخة منشورة',current.published_version]].map(([label,v],index)=>h('div',{class:'kpi'},icon(['file','layers','building','check'][index],22),h('span',{},label),h('strong',{},v)))));if(current.kind==='event')eventChecklist();
const cards=h('div',{class:'grid studio-tools'});for(const[key,title,desc]of[['questions','أدخل أسئلتك','يدويًا أو من Excel / CSV، مع خيارات وتقييم ومصفوفة وترتيب.'],['import','استيراد Excel / CSV','قالب موحد، تحقق، معاينة ثم اعتماد إلى المسودة.'],['content','الفعالية والخدمات','المشاركون والرعاة والجلسات والأماكن والخدمات والوسائط.'],['storyboard','ترتيب التجربة','رتّب مواد التجربة الحالية في المسودة بالسحب أو بأزرار التحريك.'],['polls','التصويت والمشاركة','أنشئ الأسئلة والخيارات وافتح التصويت أو أغلقه.'],['ratings','التقييم والملاحظات','حدد معايير تقييم واضحة واجمع الملاحظات دون نشرها تلقائيًا.'],['ads','الإعلانات والعروض','المحتوى والصور والفيديو ومواعيد العرض والمواضع.'],['campaigns','الحملات ومراجعة العرض','مسودة ومراجعة مستقلة ومادة معتمدة وجدولة وإيقاف وقياس محلي.'],['facts','الحقائق والأرقام','إحصاءات خارجية بمصادرها، دون خلطها بنتائج الجمهور.'],['identity','هوية صفحتك','الشعار والألوان والتعريف والترحيب الاختياري.'],['sections','أقسام الموقع','أقسام مفتوحة، ملخصات واضحة وصفحات تفاصيل مترابطة.'],['preview','المعاينة قبل النشر','نفس واجهة الجمهور، بأحجام هاتف وتاب وحاسوب.'],['metrics','النتائج والتقارير','الإجابات والأصوات والتقييمات المستلمة والتصدير.']])if(visibleTab(key)&&!(current.kind==='event'&&['content','metrics'].includes(key)))cards.append(h('article',{class:'card mini'},h('span',{class:'surface-icon'},icon(({questions:'message',import:'layers',content:'building',storyboard:'layers',polls:'chart',ratings:'star',ads:'gift',campaigns:'gift',facts:'chart',identity:'spark',sections:'layers',preview:'play',metrics:'chart'})[key])),h('h3',{},title),h('p',{class:'muted'},desc),button('فتح ←',async()=>{tab=key;await renderTab();},'text-btn')));host.append(h('h2',{class:'studio-title'},'أدوات الفعالية'),cards);if(['platform','organizer'].includes(user.role))host.append(button(user.role==='platform'?'إنشاء فعالية أو صفحة جهة':'إضافة جهة مشاركة وصفحتها',createSite,'btn secondary'));
if(!publicPath()){
  host.append(h('p',{class:'notice',role:'status'},'رابط المشاركة غير متاح. راجع ارتباط الصفحة بالفعالية.'));
  return;
}
host.append(h('div',{class:'card mini'},h('h3',{},'رابط المشاركة ورمز QR'),h('p',{class:'muted'},'الرمز يستخدم عنوان PUBLIC_ORIGIN. رابط localhost لا يفتح على هواتف الجمهور.'),h('code',{},current.share_url||'حدّث الصفحة لاسترجاع الرابط المعتمد'),h('img',{class:'qr',src:'/api/admin/sites/'+current.id+'/qr',alt:'QR لرابط الجهة'}),h('a',{class:'text-btn',href:'/api/admin/sites/'+current.id+'/qr',download:'eventna-qr.png'},'تنزيل QR')));}
// Keep unsaved values out of the shared workspace until the revision is accepted.
let activeEditor;
function canLeaveEditor(){
  if(!activeEditor?.dirty)return true;
  if(activeEditor.busy){toast('انتظر حتى يكتمل حفظ المسودة.');return false;}
  return confirm('لديك تعديلات غير محفوظة. هل تريد مغادرة المحرر وتجاهلها؟');
}

function draftEditor(form,site,saveButton,readDraft,afterSave){
  const state={dirty:false,busy:false};
  const status=h('span',{class:'draft-status',role:'status'},'المسودة رقم '+site.draft_rev);
  const bar=h('div',{class:'theme-savebar editor-savebar'},status,saveButton);
  const publish=host.querySelector('.studio-publish');
  function unload(event){
    if(state.dirty){event.preventDefault();event.returnValue='';}
  }
  function changed(){
    if(state.dirty)return;
    state.dirty=true;
    if(publish)publish.disabled=true;
    bar.dataset.state='unsaved';
    status.textContent='تعديلات غير محفوظة';
    window.addEventListener('beforeunload',unload);
  }
  let checking=false;
  async function syncDraft(){
    if(document.hidden||checking||state.busy||activeEditor!==state||requestedSiteId!==site.id)return;
    checking=true;
    try{
      const latest=await api('/api/admin/sites/'+encodeURIComponent(site.id));
      if(activeEditor!==state||state.busy||current!==site||requestedSiteId!==site.id)return;
      if(latest.draft_rev>site.draft_rev){
        if(state.dirty){
          status.textContent='تغيّرت المسودة في جلسة أخرى. احتفظ بتعديلاتك المحلية قبل إعادة التحميل.';
          bar.dataset.state='error';
          return;
        }
        Object.assign(site,{draft:latest.draft,draft_rev:latest.draft_rev,published_version:latest.published_version});
        const position=window.scrollY;
        await renderTab();
        window.scrollTo({top:position,behavior:'instant'});
        toast('تمت مزامنة المسودة رقم '+site.draft_rev);
      }else if(!state.dirty){
        status.textContent='المسودة رقم '+site.draft_rev+' · متزامنة';
      }
    }catch(error){
      if(activeEditor===state&&!state.dirty)status.textContent='تعذرت المزامنة. '+msg(error);
    }finally{checking=false;}
  }
  bar.insertBefore(button('مزامنة المسودة',syncDraft,'text-btn'),saveButton);
  window.addEventListener('focus',syncDraft);
  document.addEventListener('visibilitychange',syncDraft);
  state.detach=()=>{
    window.removeEventListener('beforeunload',unload);
    window.removeEventListener('focus',syncDraft);
    document.removeEventListener('visibilitychange',syncDraft);
  };
  activeEditor=state;
  form.append(bar);
  form.addEventListener('submit',async event=>{
    event.preventDefault();
    if(state.busy||activeEditor!==state||current!==site||site.id!==requestedSiteId)return;
    changed();
    state.busy=true;
    form.inert=true;
    status.textContent='جارٍ حفظ المسودة…';
    try{
      const draft=readDraft();
      const saved=await save({...site,draft},{notify:false});
      site.draft=draft;
      site.draft_rev=saved.draft_rev;
      state.dirty=false;
      window.removeEventListener('beforeunload',unload);
      if(publish)publish.disabled=false;
      bar.dataset.state='saved';
      status.textContent='حُفظت المسودة رقم '+site.draft_rev+' · لم تُنشر بعد';
      if(activeEditor!==state)return;
      const revision=host.querySelector('.admin-heading .tag');
      if(revision)revision.textContent='مسودة '+site.draft_rev+' · منشور '+site.published_version;
      const title=host.querySelector('.admin-heading .muted');
      if(title)title.textContent=site.draft.title;
      const option=document.querySelector('.sidebar select')?.selectedOptions[0];
      if(option?.value===site.id)option.textContent=siteLabel(site);
      const item=allSites.find(s=>s.id===site.id);
      if(item)item.title=site.draft.title;
      trackStudioRoute();
      afterSave?.();
    }catch(error){
      bar.dataset.state='error';
      status.textContent=error.status===409?
        'تغيّرت المسودة في جلسة أخرى. احتفظ بنصوصك ثم حدّث الصفحة لمراجعة النسخة الأحدث.':
        'لم نتمكن من تأكيد الحفظ. '+msg(error);
    }finally{
      state.busy=false;
      form.inert=false;
    }
  });
  return changed;
}

function siteLabel(site){
  const type={event:'المنظم',platform:'المنصة',agency:'الجهة',organization:'المؤسسة'};
  return (type[site.kind]||'الجهة')+' · '+(site.draft?.title||site.title);
}

function identity(){const source=current,site={...source,draft:structuredClone(source.draft)};
const presets={fintech:{primary:'#176B73',secondary:'#0F3D46',accent:'#29B8A8',background:'#F5F8FA',surface:'#FFFFFF',text_color:'#17313B',card_style:'soft',hero_style:'split',font:'modern',button_style:'rounded',nav_style:'clean',density:'comfortable',content_width:'wide',heading_scale:'balanced'},technology:{primary:'#2356A8',secondary:'#102A43',accent:'#4CC9F0',background:'#F4F7FB',surface:'#FFFFFF',text_color:'#132A3A',card_style:'bordered',hero_style:'cover',font:'geometric',button_style:'rounded',nav_style:'floating',density:'comfortable',content_width:'wide',heading_scale:'display'},corporate:{primary:'#23395D',secondary:'#152238',accent:'#B88A44',background:'#F6F7F9',surface:'#FFFFFF',text_color:'#182433',card_style:'flat',hero_style:'centered',font:'classic',button_style:'square',nav_style:'clean',density:'comfortable',content_width:'narrow',heading_scale:'balanced'},exhibition:{primary:'#6C43A5',secondary:'#2A1747',accent:'#F59E5B',background:'#F8F6FB',surface:'#FFFFFF',text_color:'#251A32',card_style:'glass',hero_style:'split',font:'modern',button_style:'pill',nav_style:'tabs',density:'spacious',content_width:'full',heading_scale:'display'},minimal:{primary:'#263238',secondary:'#111827',accent:'#64748B',background:'#FAFAFA',surface:'#FFFFFF',text_color:'#111827',card_style:'flat',hero_style:'minimal',font:'system',button_style:'square',nav_style:'clean',density:'comfortable',content_width:'narrow',heading_scale:'compact'},dynamic:{primary:'#0E7490',secondary:'#164E63',accent:'#F97316',background:'#F0F9FF',surface:'#FFFFFF',text_color:'#12313D',card_style:'soft',hero_style:'cover',font:'geometric',button_style:'pill',nav_style:'floating',density:'spacious',content_width:'wide',heading_scale:'display'},sponsor:{primary:'#8B5E17',secondary:'#44300E',accent:'#D6A84B',background:'#FFF9EE',surface:'#FFFFFF',text_color:'#302313',card_style:'bordered',hero_style:'centered',font:'classic',button_style:'rounded',nav_style:'tabs',density:'comfortable',content_width:'wide',heading_scale:'balanced'},startup:{primary:'#7C3AED',secondary:'#3B1D75',accent:'#22C55E',background:'#F8F5FF',surface:'#FFFFFF',text_color:'#24143E',card_style:'soft',hero_style:'split',font:'geometric',button_style:'pill',nav_style:'floating',density:'spacious',content_width:'wide',heading_scale:'display'},rts_tech:{primary:'#0B5CFF',secondary:'#071D49',accent:'#00C2FF',background:'#F4F8FF',surface:'#FFFFFF',text_color:'#10233F',card_style:'bordered',hero_style:'cover',font:'geometric',button_style:'rounded',nav_style:'floating',density:'comfortable',content_width:'wide',heading_scale:'display'},easy_finance:{primary:'#12A594',secondary:'#073F45',accent:'#E8B74A',background:'#F4FBF9',surface:'#FFFFFF',text_color:'#14353A',card_style:'soft',hero_style:'split',font:'modern',button_style:'pill',nav_style:'clean',density:'comfortable',content_width:'wide',heading_scale:'balanced'},tharawat_finance:{primary:'#7A5B19',secondary:'#1E1A12',accent:'#C9A552',background:'#FBF8F0',surface:'#FFFFFF',text_color:'#2D281E',card_style:'glass',hero_style:'cover',font:'classic',button_style:'rounded',nav_style:'floating',density:'spacious',content_width:'wide',heading_scale:'display'}};
const labelsPreset={fintech:'FinTech',technology:'Technology',corporate:'Corporate',exhibition:'Exhibition',minimal:'Minimal',dynamic:'Dynamic',sponsor:'Sponsor',startup:'Startup',rts_tech:'RTS Tech',easy_finance:'Easy Finance & Payments',tharawat_finance:'Tharawat Finance'};
const fields={};
const preview=h('div',{class:'theme-preview'},h('div',{class:'theme-preview-hero'},h('span',{class:'tag'},'واجهة الزائر'),h('h3',{},site.draft.title||'اسم الجهة'),h('p',{},site.draft.subtitle||'النص الترحيبي يظهر هنا'),h('span',{class:'btn small theme-preview-btn'},'استكشف التجربة')),h('div',{class:'theme-preview-cards'},h('div',{class:'theme-mini-card'},'خدمة'),h('div',{class:'theme-mini-card'},'حقيقة'),h('div',{class:'theme-mini-card'},'استبيان')));
function syncPreview(){const cfg=site.draft;preview.style.setProperty('--p',cfg.primary||'#176B73');preview.style.setProperty('--s',cfg.secondary||'#0F3D46');preview.style.setProperty('--a',cfg.accent||'#29B8A8');preview.style.setProperty('--bg',cfg.background||'#F5F8FA');preview.style.setProperty('--sf',cfg.surface||'#fff');preview.style.setProperty('--tx',cfg.text_color||'#17313B');preview.dataset.cards=cfg.card_style||'soft';preview.dataset.hero=cfg.hero_style||'split';preview.dataset.buttons=cfg.button_style||'rounded';preview.dataset.density=cfg.density||'comfortable';preview.querySelector('h3').textContent=fields.title?.input.value||cfg.title||'اسم الجهة';preview.querySelector('p').textContent=fields.subtitle?.input.value||cfg.subtitle||'النص الترحيبي يظهر هنا';}
const form=h('form',{class:'theme-studio'});
const templates=h('section',{class:'theme-panel'},h('div',{class:'panel-title'},h('span',{class:'eyebrow'},'١  /  القالب'),h('h3',{},'ابدأ من قالب بصري متكامل'),h('p',{class:'muted'},'القالب يضبط الألوان والخط والواجهة والبطاقات والأزرار دفعة واحدة، ثم يمكنك التخصيص.')));
const templateGrid=h('div',{class:'template-grid'});for(const [key,preset] of Object.entries(presets)){const b=h('button',{type:'button',class:'template-card'+((site.draft.template||'fintech')===key?' selected':''),onclick:()=>{site.draft.template=key;Object.assign(site.draft,preset);site.draft.sections=structuredClone(source.draft.sections);if(key==='rts_tech'){const map={event:['featured',4],about:['split',3],services:['featured',6],facts:['cards',4],questions:['cards',3],polls:['featured',3],ratings:['cards',2],contact:['split',2],offers:['cards',4],media:['masonry',6]};site.draft.sections=site.draft.sections.map(x=>({...x,layout:map[x.key]?.[0]||x.layout,preview_count:map[x.key]?.[1]||x.preview_count}));}if(key==='easy_finance'){const map={event:['cards',3],about:['split',3],services:['featured',6],facts:['featured',4],questions:['cards',3],polls:['featured',3],ratings:['featured',2],contact:['split',2],offers:['featured',4],media:['cards',4]};site.draft.sections=site.draft.sections.map(x=>({...x,layout:map[x.key]?.[0]||x.layout,preview_count:map[x.key]?.[1]||x.preview_count}));}if(key==='tharawat_finance'){const map={event:['featured',3],about:['split',3],services:['cards',4],facts:['featured',4],questions:['cards',3],polls:['featured',2],ratings:['cards',2],contact:['split',2],offers:['masonry',4],media:['masonry',5]};site.draft.sections=site.draft.sections.map(x=>({...x,layout:map[x.key]?.[0]||x.layout,preview_count:map[x.key]?.[1]||x.preview_count}));}for(const [k,f] of Object.entries(fields))if(k in preset)f.input.value=preset[k]??'';font.input.value=site.draft.font;cardStyle.input.value=site.draft.card_style;heroStyle.input.value=site.draft.hero_style;buttons.input.value=site.draft.button_style;nav.input.value=site.draft.nav_style;density.input.value=site.draft.density;width.input.value=site.draft.content_width;heading.input.value=site.draft.heading_scale;templateGrid.querySelectorAll('.template-card').forEach(x=>{x.classList.toggle('selected',x===b);x.setAttribute('aria-pressed',String(x===b));});mark();syncPreview();toast('معاينة قالب '+labelsPreset[key]+' · احفظ المسودة لتطبيقه.');}},h('span',{class:'template-swatch',style:`--c1:${preset.primary};--c2:${preset.accent};--c3:${preset.background}`}),h('strong',{},labelsPreset[key]),h('small',{},({fintech:'موثوق ومالي',technology:'تقني واضح',corporate:'رسمي مؤسسي',exhibition:'حيوي للمعارض',minimal:'نظيف وبسيط',dynamic:'جريء وحركي',sponsor:'فاخر للرعاة',startup:'حديث ومرن',rts_tech:'تقنية ومنصات وتحول رقمي — مناسب لهوية RTS',easy_finance:'خدمات مالية ومدفوعات ومحافظ — مناسب لهوية Easy',tharawat_finance:'هوية مالية راقية ورؤى ومؤشرات حيّة — مناسب لثروات'})[key]));b.setAttribute('aria-pressed',String(b.classList.contains('selected')));templateGrid.append(b);}templates.append(templateGrid);
const identityPanel=h('section',{class:'theme-panel'},h('div',{class:'panel-title'},h('span',{class:'eyebrow'},'٢  /  الهوية'),h('h3',{},'الهوية والمحتوى الرئيسي')));
for(const[key,label,type]of[['title','اسم المنصة / الفعالية / الجهة','text'],['subtitle','رسالة قصيرة للواجهة','text'],['description','نبذة وتعريف','textarea'],['logo','الشعار','text'],['logo_dark','شعار للخلفية الداكنة','text'],['favicon','أيقونة الموقع','text'],['cover','صورة أو فيديو الواجهة','text']]){fields[key]=field(label,type,site.draft[key]||'');identityPanel.append(fields[key].node);fields[key].input.addEventListener('input',syncPreview);}
fields.cover_type=selectField('نوع غلاف الواجهة',[['image','صورة'],['video','فيديو بعناصر تحكم']],site.draft.cover_type||'image');identityPanel.append(fields.cover_type.node,h('p',{class:'muted small'},'الفيديو يظهر بعناصر تشغيل وإيقاف ولا يعمل تلقائيًا. اختيار النوع لا يرفع الملف.'),button('رفع صورة أو فيديو والحصول على المسار',upload,'btn secondary'));
const colorsPanel=h('section',{class:'theme-panel'},h('div',{class:'panel-title'},h('span',{class:'eyebrow'},'٣  /  الألوان'),h('h3',{},'نظام الألوان')));for(const[key,label]of[['primary','الرئيسي'],['secondary','الثانوي'],['accent','التمييز'],['background','الخلفية'],['surface','البطاقات'],['text_color','النص']]){fields[key]=field(label,'color',site.draft[key]);colorsPanel.append(fields[key].node);fields[key].input.addEventListener('input',()=>{site.draft[key]=fields[key].input.value;syncPreview();});}
const stylePanel=h('section',{class:'theme-panel'},h('div',{class:'panel-title'},h('span',{class:'eyebrow'},'٤  /  المكوّنات'),h('h3',{},'شكل الواجهة والمكونات')));
const font=selectField('أسلوب الخط',[['system','نظام الجهاز'],['modern','حديث عربي'],['classic','رسمي كلاسيكي'],['geometric','هندسي تقني']],site.draft.font||'system');const cardStyle=selectField('البطاقات',[['soft','ناعمة بظل خفيف'],['bordered','حدود واضحة'],['glass','زجاجية'],['flat','مسطحة']],site.draft.card_style||'soft');const heroStyle=selectField('الواجهة الرئيسية',[['split','محتوى + بصري'],['centered','متمركزة'],['cover','غلاف كامل'],['minimal','مختصرة']],site.draft.hero_style||'split');const buttons=selectField('الأزرار',[['rounded','مستديرة'],['pill','كبسولة'],['square','حادة'],['outline','حدود خفيفة']],site.draft.button_style||'rounded');const nav=selectField('التنقل',[['clean','بسيط'],['tabs','تبويبات أنيقة'],['floating','شريط عائم']],site.draft.nav_style||'clean');const density=selectField('كثافة المساحات',[['compact','مضغوطة'],['comfortable','مريحة'],['spacious','واسعة']],site.draft.density||'comfortable');const width=selectField('عرض المحتوى',[['narrow','مركّز'],['wide','واسع'],['full','ممتد']],site.draft.content_width||'wide');const heading=selectField('حجم العناوين',[['compact','هادئ'],['balanced','متوازن'],['display','بارز']],site.draft.heading_scale||'balanced');const radius=field('استدارة الحواف','range',site.draft.radius??22,{min:0,max:48});stylePanel.append(font.node,cardStyle.node,heroStyle.node,buttons.node,nav.node,density.node,width.node,heading.node,radius.node);for(const x of[font,cardStyle,heroStyle,buttons,nav,density,width,heading])x.input.addEventListener('change',()=>{site.draft.font=font.input.value;site.draft.card_style=cardStyle.input.value;site.draft.hero_style=heroStyle.input.value;site.draft.button_style=buttons.input.value;site.draft.nav_style=nav.input.value;site.draft.density=density.input.value;site.draft.content_width=width.input.value;site.draft.heading_scale=heading.input.value;syncPreview();});radius.input.addEventListener('input',()=>{site.draft.radius=Number(radius.input.value);syncPreview();});
const settingsPanel=h('section',{class:'theme-panel'},h('div',{class:'panel-title'},h('span',{class:'eyebrow'},'٥  /  التهيئة'),h('h3',{},'الإعدادات العامة')));for(const[key,label,type]of[['location','المكان','text'],['start','تاريخ ووقت البداية','datetime-local'],['end','تاريخ ووقت النهاية','datetime-local'],['expected_entities','عدد الجهات المستهدف — ليس الحضور الفعلي','number'],['website','رابط الموقع — HTTPS','url'],['phone','رقم التواصل','tel']]){fields[key]=field(label,type,type==='datetime-local'?isoToLocalInput(site.draft[key]):site.draft[key]||'');settingsPanel.append(fields[key].node);}
if(site.kind==='event'){fields.public_participation_policy=selectField('ظهور الجهات عند انتهاء أو إيقاف مشاركتها',[['archive-v1','إبقاء الصفحات المنشورة كأرشيف'],['active-v1','إظهار المشاركات النشطة داخل مدة صلاحيتها فقط']],site.draft.public_participation_policy||'archive-v1');settingsPanel.append(fields.public_participation_policy.node,h('p',{class:'notice small'},'الخيار الأول يحافظ على صفحات الجهات المنشورة، بما فيها أرشيف الفعالية. الخيار الثاني يسحب الصفحة والدليل خارج حالة المشاركة ومدتها. لا يحذف أي سجل، ويبدأ أثر التغيير بعد نشر إعدادات الفعالية.'))}const welcome=check('إظهار شاشة الترحيب الاختيارية للزائر',site.draft.welcome);settingsPanel.append(h('p',{class:'notice small'},'نصوص الخصوصية وشروط الاستخدام وإثبات الموافقة في قسم «السياسة وإثبات الموافقة».'),h('div',{class:'notice small'},'معايير التقييم أصبحت في قسم مستقل «التقييم والملاحظات» حتى لا تختلط بإعدادات الهوية.'),welcome.node);
const saveThemeBtn=h('button',{type:'submit',class:'btn'},'حفظ الهوية والتصميم كمسودة');
form.append(h('div',{class:'theme-studio-grid'},h('div',{class:'theme-controls'},templates,identityPanel,colorsPanel,stylePanel,settingsPanel),h('aside',{class:'theme-preview-sticky'},h('span',{class:'eyebrow'},'معاينة مباشرة'),h('h3',{},'معاينة سريعة'),preview,h('p',{class:'muted small'},'المعاينة النهائية من قسم «معاينة الصفحة» تستخدم واجهة الجمهور الكاملة.'))));
const anchors=h('nav',{class:'editor-jumps','aria-label':'أقسام محرر الهوية'});
for(const [label,panel] of [['القالب',templates],['الهوية',identityPanel],['الألوان',colorsPanel],['المكونات',stylePanel],['إعدادات عامة',settingsPanel],['المعاينة',form.querySelector('.theme-preview-sticky')]]){
  panel.tabIndex=-1;
  anchors.append(button(label,()=>{
    panel.focus({preventScroll:true});
    panel.scrollIntoView({block:'start'});
  },'text-btn'));
}
form.prepend(anchors);
const mark=draftEditor(form,source,saveThemeBtn,()=>{
  for(const[k,f]of Object.entries(fields)){if(['primary','secondary','accent','background','surface','text_color'].includes(k))continue;site.draft[k]=f.input.type==='datetime-local'?localInputToISO(f.input.value):f.input.value;}for(const k of ['primary','secondary','accent','background','surface','text_color'])site.draft[k]=fields[k].input.value;site.draft.font=font.input.value;site.draft.card_style=cardStyle.input.value;site.draft.hero_style=heroStyle.input.value;site.draft.button_style=buttons.input.value;site.draft.nav_style=nav.input.value;site.draft.density=density.input.value;site.draft.content_width=width.input.value;site.draft.heading_scale=heading.input.value;site.draft.radius=Number(radius.input.value??22);site.draft.expected_entities=Number(site.draft.expected_entities||0);site.draft.welcome=welcome.input.checked;
  return structuredClone(site.draft);
});
form.addEventListener('input',mark);
form.addEventListener('change',mark);
host.append(form);
syncPreview();
}
function sections(){
  const site=current;
  const form=h('form',{class:'section-editor'});
  const query=h('input',{type:'search','aria-label':'بحث في الأقسام',placeholder:'ابحث باسم القسم…'});
  const filter=selectField('حالة العرض',[['','كل الأقسام'],['shown','ظاهرة'],['hidden','مخفية']]);
  const count=h('span',{role:'status',class:'section-count'});
  const reset=button('مسح البحث',()=>{query.value='';filter.input.value='';draw();query.focus();},'text-btn');
  const list=h('div',{class:'section-list'});
  const empty=h('p',{class:'notice',hidden:true},'لا توجد أقسام مطابقة. جرّب اسمًا آخر أو امسح البحث.');
  const layouts=[['cards','بطاقات'],['featured','عنصر بارز + بطاقات'],['list','قائمة'],['masonry','شبكة مرنة'],['split','نص + وسائط']];
  const rows=site.draft.sections.map(section=>{
    const enabled=check('إظهار',section.enabled);
    const name=field('اسم القسم','text',section.title,{required:true});
    const order=field('الترتيب','number',section.order,{min:0,max:100,required:true});
    const layout=selectField('نموذج العرض',layouts,section.layout||'cards');
    const preview=field('عدد العناصر في الرئيسية','number',section.preview_count??3,{min:1,max:6,required:true});
    const row=h('div',{class:'section-edit'},name.node,order.node,layout.node,preview.node,enabled.node);
    list.append(row);
    return {row,section,enabled,name,order,layout,preview};
  });
  function draw(){
    const term=sessionResourceKey(query.value);
    let visible=0,enabledCount=0;
    for(const {row,name,enabled} of rows){
      const shown=enabled.input.checked;
      row.dataset.shown=String(shown);
      if(shown)enabledCount++;
      row.hidden=!sessionResourceKey(name.input.value).includes(term)||
        (!!filter.input.value&&shown!==(filter.input.value==='shown'));
      if(!row.hidden)visible++;
    }
    count.textContent='النتائج: '+visible+' من '+rows.length+' · المفعّلة: '+enabledCount;
    empty.hidden=visible>0;
    reset.hidden=!query.value&&!filter.input.value;
  }
  query.addEventListener('input',draw);
  query.addEventListener('keydown',event=>{if(event.key==='Enter')event.preventDefault();});
  filter.input.addEventListener('change',draw);
  // Keep the edited row in place while focus moves to the save button.
  list.addEventListener('change',event=>{if(event.target.type==='checkbox')draw();});
  // Native validation needs focusable fields even if the user filtered a row away.
  form.addEventListener('invalid',()=>{query.value='';filter.input.value='';draw();},true);
  form.append(h('p',{class:'muted'},'حدّد ما يظهر للزائر، ورتّب الأقسام واختر طريقة عرضها. يشمل الحفظ جميع الأقسام.'),
    h('div',{class:'section-filters'},query,filter.node,reset,count),list,empty);
  const mark=draftEditor(form,site,h('button',{type:'submit',class:'btn'},'حفظ إعدادات الأقسام'),()=>({
    ...site.draft,sections:rows.map(r=>({...r.section,title:r.name.input.value,order:Number(r.order.input.value),
      enabled:r.enabled.input.checked,layout:r.layout.input.value,preview_count:Number(r.preview.input.value)}))
  }));
  list.addEventListener('input',mark);
  list.addEventListener('change',mark);
  host.append(form);
  draw();
}
function filterKinds(){return tab==='questions'?['question']:tab==='polls'?['poll']:tab==='ads'?['ad','offer']:tab==='facts'?['fact']:['participant','sponsor','session','place','service','media','contact','news'];}
function questionsManager(){
  current.draft.surveys=current.draft.surveys?.length?current.draft.surveys:[{id:'main',title:'استبيان الزوار',description:'شاركنا رأيك في دقائق.',completion:'شكرًا لك، تم استلام إجاباتك.',presentation:'one_page',show_progress:true,submit_label:'إرسال الاستبيان'}];
  host.append(h('div',{class:'survey-intro'},h('div',{},h('span',{class:'eyebrow'},'SURVEY STUDIO'),h('h2',{},'استبيانات واضحة بدل قائمة أسئلة مبعثرة'),h('p',{class:'muted'},'أنشئ استبيانًا، اختر قالبًا أو أضف عدة أسئلة مرة واحدة، ثم رتّب كل سؤال واختر نوعه المناسب.')),h('div',{class:'survey-intro-actions'},button('+ استبيان جديد',newSurvey,'btn'),button('من قالب جاهز',surveyTemplates,'btn secondary'),button('استيراد Excel / CSV',async()=>{tab='import';await renderTab();},'text-btn'))));
  const qs=current.draft.records.filter(r=>r.kind==='question').sort((a,b)=>a.order-b.order);
  const wrap=h('div',{class:'stack survey-admin-list'});
  for(const sv of current.draft.surveys){
    const own=qs.filter(q=>q.form_id===sv.id).sort((a,b)=>a.order-b.order);const rows=h('div',{class:'question-admin-list'});
    own.forEach((q,i)=>rows.append(h('article',{class:'question-admin-row'},h('div',{class:'question-order'},String(i+1)),h('div',{class:'question-admin-main'},h('div',{class:'between'},h('span',{class:'tag'},types[q.qtype]||q.qtype),q.required?h('span',{class:'required-chip'},'مطلوب'):h('span',{class:'muted small'},'اختياري')),h('strong',{},q.title),q.body?h('small',{class:'muted'},q.body):null),h('div',{class:'question-admin-actions'},button('↑',async()=>moveQuestion(q,own,-1),'icon-btn'),button('↓',async()=>moveQuestion(q,own,1),'icon-btn'),button('نسخ',()=>duplicateQuestion(q),'text-btn'),button('تعديل',()=>editQuestion(q,sv.id),'text-btn'),button('حذف',async()=>{if(!confirm('حذف السؤال من المسودة؟'))return;current.draft.records=current.draft.records.filter(x=>x.code!==q.code);await save();await renderTab();},'text-btn danger')))));
    const presentation=sv.presentation==='stepper'?'سؤال بخطوة':'صفحة واحدة';
    wrap.append(h('section',{class:'card survey-admin-card'},h('div',{class:'survey-card-head'},h('div',{},h('span',{class:'eyebrow'},'استبيان'),h('h3',{},sv.title),h('p',{class:'muted'},sv.description||'بدون وصف'),h('div',{class:'survey-meta'},h('span',{class:'tag'},own.length+' أسئلة'),h('span',{class:'tag'},presentation),sv.show_progress?h('span',{class:'tag'},'شريط تقدم'):null)),h('div',{class:'actions'},button('+ سؤال واحد',()=>editQuestion(null,sv.id),'btn secondary'),button('+ عدة أسئلة',()=>bulkQuestions(sv.id),'btn secondary'),button('إعدادات',()=>editSurvey(sv),'text-btn'))),rows,own.length?null:h('div',{class:'empty compact'},'لا توجد أسئلة. ابدأ بسؤال واحد أو أضف مجموعة جاهزة.')));
  }
  host.append(wrap);
  async function moveQuestion(q,own,dir){const idx=own.findIndex(x=>x.code===q.code),next=idx+dir;if(next<0||next>=own.length)return;const a=own[idx],b=own[next],ao=a.order,bo=b.order;a.order=bo;b.order=ao;await save();await renderTab();}
  async function duplicateQuestion(q){const copy=structuredClone(q);copy.code=(q.code+'-copy-'+Math.random().toString(36).slice(2,5)).slice(0,63);copy.title=q.title+' — نسخة';copy.order=Math.max(...current.draft.records.filter(x=>x.kind==='question'&&x.form_id===q.form_id).map(x=>Number(x.order)||0),0)+1;current.draft.records.push(copy);await save();await renderTab();}
  function newSurvey(){editSurvey({id:'',title:'',description:'',completion:'شكرًا لك، تم استلام إجاباتك.',presentation:'one_page',show_progress:true,submit_label:'إرسال الاستبيان'},true);}
  function editSurvey(sv,isNew=false){
    const id=field('رمز الاستبيان بالإنجليزية','text',sv.id,{placeholder:'visitor-feedback'}),title=field('اسم الاستبيان','text',sv.title,{placeholder:'تقييم تجربة الزائر'}),description=field('وصف مختصر يظهر للزائر','textarea',sv.description||''),completion=field('رسالة بعد الإرسال','text',sv.completion||'شكرًا لك، تم استلام إجاباتك.'),presentation=selectField('طريقة العرض',[['one_page','كل الأسئلة في صفحة واحدة'],['stepper','سؤال بخطوة — أسهل على الهاتف']],sv.presentation||'one_page'),progress=check('إظهار التقدم للزائر',sv.show_progress!==false),submit=field('نص زر الإرسال','text',sv.submit_label||'إرسال الاستبيان');
    const body=h('form',{class:'editor survey-settings-form'},h('div',{class:'notice small'},'اختر «سؤال بخطوة» للاستبيانات الطويلة أو على الهاتف. استخدم صفحة واحدة للنماذج القصيرة.'),id.node,title.node,description.node,completion.node,presentation.node,submit.node,progress.node);if(!isNew)id.input.disabled=true;const d=modal(isNew?'استبيان جديد':'إعدادات الاستبيان',body,true);
    const saveSurveyBtn=h('button',{type:'submit',class:'btn'},'حفظ الاستبيان');
    body.append(saveSurveyBtn,...(!isNew&&sv.id!=='main'?[button('حذف الاستبيان',async()=>{const count=current.draft.records.filter(r=>r.kind==='question'&&r.form_id===sv.id).length;if(count&&!confirm(`سيتم حذف ${count} سؤالًا من المسودة أيضًا. متابعة؟`))return;const previous=structuredClone(current.draft);current.draft.records=current.draft.records.filter(r=>!(r.kind==='question'&&r.form_id===sv.id));current.draft.surveys=current.draft.surveys.filter(x=>x.id!==sv.id);try{await save();d.close();await renderTab();}catch(e){current.draft=previous;toast(msg(e),true);}},'btn danger')]:[]));
    let savingSurvey=false;
    body.addEventListener('submit',async ev=>{ev.preventDefault();if(savingSurvey)return;savingSurvey=true;saveSurveyBtn.disabled=true;const previous=structuredClone(current.draft);const x={id:id.input.value.trim(),title:title.input.value.trim(),description:description.input.value.trim(),completion:completion.input.value.trim(),presentation:presentation.input.value,show_progress:progress.input.checked,submit_label:submit.input.value.trim()||'إرسال الاستبيان'};if(isNew)current.draft.surveys.push(x);else Object.assign(current.draft.surveys.find(z=>z.id===sv.id),x);try{await save();d.close();await renderTab();}catch(e){current.draft=previous;toast(msg(e),true);}finally{savingSurvey=false;saveSurveyBtn.disabled=false;}});
  }
  function surveyTemplates(){const templates=[
    {key:'event-feedback',title:'تقييم الفعالية',desc:'انطباع عام + تنظيم + قيمة + ملاحظة',questions:[['rating','كيف تقيّم تجربتك العامة؟',true],['rating','كيف تقيّم التنظيم؟',true],['single_choice','هل حققت الفعالية توقعاتك؟',true,['نعم','إلى حد ما','لا']],['long_text','ما أهم شيء يمكن تحسينه؟',false]]},
    {key:'service-feedback',title:'تقييم خدمة',desc:'سهولة + فائدة + نية الاستخدام',questions:[['rating','كيف تقيّم جودة الخدمة؟',true],['nps','ما احتمال أن توصي بهذه الخدمة؟',true],['multiple_choice','ما أكثر ما أعجبك؟',false,['سهولة الاستخدام','السرعة','الفكرة','الدعم']],['long_text','ملاحظات إضافية',false]]},
    {key:'lead',title:'اهتمام وتواصل',desc:'يجمع الاهتمام بدون إطالة',questions:[['single_choice','ما الذي تهتم به أكثر؟',true,['منتج','خدمة','شراكة','معلومات إضافية']],['email','البريد الإلكتروني',false],['phone','رقم الهاتف',false],['consent','أوافق على التواصل معي بخصوص طلبي',true]]},
    {key:'quick-pulse',title:'نبض سريع',desc:'3 أسئلة مناسبة للكشك وQR',questions:[['emoji','كيف كانت تجربتك؟',true],['single_choice','هل وجدت ما تبحث عنه؟',true,['نعم','جزئيًا','لا']],['short_text','ما اقتراحك المختصر؟',false]]}
  ];const body=h('div',{class:'template-grid survey-template-grid'});for(const t of templates)body.append(h('button',{type:'button',class:'template-card',onclick:async()=>{const id=(t.key+'-'+Math.random().toString(36).slice(2,5)).slice(0,63);current.draft.surveys.push({id,title:t.title,description:t.desc,completion:'شكرًا لك، تم استلام إجاباتك.',presentation:t.questions.length>4?'stepper':'one_page',show_progress:true,submit_label:'إرسال الاستبيان'});let order=Math.max(0,...current.draft.records.filter(x=>x.kind==='question').map(x=>Number(x.order)||0));for(const spec of t.questions){const [qtype,title,required,opts]=spec;const code=(id+'-q'+(++order)).slice(0,63);current.draft.records.push({kind:'question',code,title,body:'',order,enabled:true,qtype,form_id:id,required,options:(opts||[]).map((label,i)=>({key:'o'+(i+1),label,media:''})),min:qtype==='nps'?0:1,max:qtype==='nps'?10:5,rows:[],show_if:null,placeholder:'',min_label:'',max_label:'',selection_min:0,selection_max:opts?.length||0,presentation:'default'});}await save();document.querySelector('dialog')?.close();await renderTab();}},h('strong',{},t.title),h('small',{},t.desc),h('span',{class:'tag'},t.questions.length+' أسئلة')));modal('قوالب استبيانات جاهزة',body,true);}
  function bulkQuestions(formId){const ta=field('سؤال في كل سطر — اكتب النوع ثم | ثم السؤال','textarea','single_choice | ما الخدمة التي تهمك؟\nrating | كيف تقيّم التجربة؟\nlong_text | ما اقتراحك؟');const help=h('div',{class:'notice small'},'الأنواع السريعة: single_choice, multiple_choice, rating, nps, short_text, long_text, date, time, email, phone. أسئلة الاختيار تُنشأ بخيارين مؤقتين لتعديلهما لاحقًا.');const body=h('div',{},help,ta.node);const d=modal('إضافة عدة أسئلة',body,true);body.append(button('إنشاء الأسئلة',async()=>{let order=Math.max(0,...current.draft.records.filter(x=>x.kind==='question'&&x.form_id===formId).map(x=>Number(x.order)||0));for(const line of ta.input.value.split('\n').map(x=>x.trim()).filter(Boolean)){const [rawType,...rest]=line.split('|');const qtype=(rawType||'short_text').trim();if(!types[qtype])throw new Error('QUESTION_TYPE_INVALID');const title=rest.join('|').trim();if(!title)throw new Error('TEXT_LENGTH');order++;const optionType=['single_choice','multiple_choice','dropdown','image_choice','ranking','allocation','quiz'].includes(qtype);current.draft.records.push({kind:'question',code:(formId+'-q-'+Date.now().toString(36)+'-'+order).slice(0,63),title,body:'',order,enabled:true,qtype,form_id:formId,required:false,options:optionType?[{key:'o1',label:'الخيار الأول',media:''},{key:'o2',label:'الخيار الثاني',media:''}]:[],min:qtype==='nps'?0:1,max:qtype==='nps'?10:5,rows:qtype==='matrix'?['البند الأول']:[],show_if:null,placeholder:'',min_label:'',max_label:'',selection_min:0,selection_max:optionType?2:0,presentation:'default'});}await save();d.close();await renderTab();}));}
}

function editQuestion(record,presetForm='main'){
 const r=record||{kind:'question',code:'',title:'',body:'',order:current.draft.records.filter(x=>x.kind==='question').length+1,enabled:true,qtype:'single_choice',form_id:presetForm,required:false,options:[],min:1,max:5,rows:[],placeholder:'',min_label:'',max_label:'',selection_min:0,selection_max:0,presentation:'default'};
 const form=h('form',{class:'question-editor'}),base=h('section',{class:'editor-section'},h('div',{class:'editor-section-head'},h('span',{class:'step-number'},'1'),h('div',{},h('h3',{},'السؤال'),h('p',{class:'muted'},'اكتب ما سيراه الزائر فقط. الرمز داخلي ولا يظهر للجمهور.')))),config=h('section',{class:'editor-section'},h('div',{class:'editor-section-head'},h('span',{class:'step-number'},'2'),h('div',{},h('h3',{},'نوع الإجابة'),h('p',{class:'muted'},'تظهر الإعدادات المناسبة لهذا النوع فقط.')))),logic=h('section',{class:'editor-section'},h('div',{class:'editor-section-head'},h('span',{class:'step-number'},'3'),h('div',{},h('h3',{},'السلوك والترتيب'),h('p',{class:'muted'},'اجعل السؤال مطلوبًا أو مشروطًا فقط عند الحاجة.'))));
 form.append(base,config,logic);
 const code=field('رمز داخلي','text',r.code,{placeholder:'q-service-interest'}),title=field('نص السؤال','text',r.title,{placeholder:'مثال: ما الخدمة التي تهمك أكثر؟'}),body=field('شرح مساعد — اختياري','textarea',r.body||'',{placeholder:'أضف توضيحًا قصيرًا إذا كان السؤال يحتاجه'}),survey=selectField('الاستبيان',current.draft.surveys.map(s=>[s.id,s.title]),r.form_id||presetForm),order=field('الترتيب','number',r.order||1,{min:0,max:10000}),required=check('إجابة هذا السؤال مطلوبة',r.required),enabled=check('السؤال مفعّل',r.enabled!==false);
 base.append(title.node,body.node,h('div',{class:'grid two compact-grid'},survey.node,code.node));
 const groups=[['الاختيارات',[['single_choice','اختيار واحد'],['multiple_choice','اختيارات متعددة'],['dropdown','قائمة منسدلة'],['image_choice','اختيار بالصور'],['yes_no','نعم / لا']]],['النص والبيانات',[['short_text','نص قصير'],['long_text','نص طويل'],['number','رقم'],['currency','مبلغ / قيمة مالية'],['email','بريد إلكتروني'],['phone','رقم هاتف'],['url','رابط']]],['التاريخ والوقت',[['date','تاريخ'],['time','وقت'],['datetime','تاريخ ووقت']]],['التقييم والقياس',[['rating','تقييم 1–5'],['nps','NPS 0–10'],['slider','شريط تدريجي'],['emoji','تقييم تعبيري'],['matrix','مصفوفة تقييم']]],['متقدم',[['ranking','ترتيب خيارات'],['allocation','توزيع 100 نقطة'],['consent','موافقة'],['quiz','اختبار / إجابة صحيحة']]]];
 const qtype=h('select',{'aria-label':'نوع الإجابة'});for(const[g,opts]of groups){const og=h('optgroup',{label:g});for(const[v,l]of opts)og.append(h('option',{value:v},l));qtype.append(og);}qtype.value=r.qtype||'single_choice';config.append(h('label',{class:'field'},h('span',{},'نوع الإجابة'),qtype));
 let dynamic={};function drawType(){config.querySelectorAll('[data-dynamic]').forEach(x=>x.remove());dynamic={};const t=qtype.value;const block=h('div',{'data-dynamic':'1',class:'question-type-config'});const optionTypes=['single_choice','multiple_choice','dropdown','image_choice','ranking','allocation','quiz'];
  const hints={single_choice:'اختيار واحد واضح — مناسب للسؤال الرئيسي.',multiple_choice:'يسمح بعدة اختيارات ويمكن تحديد حد أدنى/أقصى.',dropdown:'مناسب للقوائم الطويلة مثل المنطقة أو القطاع.',image_choice:'اختيارات مرئية، أضف رابط صورة لكل خيار.',yes_no:'يعرض نعم / لا تلقائيًا.',short_text:'سطر واحد لإجابة قصيرة.',long_text:'ملاحظة أو رأي مفصل.',number:'قيمة رقمية فقط.',currency:'مبلغ رقمي — اكتب العملة في الشرح أو السؤال.',rating:'تقييم بسيط من 1 إلى 5.',nps:'مؤشر التوصية من 0 إلى 10.',slider:'قيمة على شريط بين حدين.',ranking:'يرتب الزائر جميع الخيارات.',matrix:'عدة بنود على مقياس واحد.',emoji:'تقييم تعبيري بصري.',date:'منتقي تاريخ فعلي.',time:'منتقي وقت فعلي.',datetime:'تاريخ ووقت فعليان.',email:'بريد مع تحقق.',phone:'رقم هاتف.',url:'رابط HTTPS.',consent:'موافقة صريحة.',allocation:'توزيع 100 نقطة على الخيارات.',quiz:'اختيار مع إجابة صحيحة ودرجة.'};block.append(h('div',{class:'type-hint'},h('strong',{},types[t]||t),h('p',{},hints[t]||'')));
  if(optionTypes.includes(t)){dynamic.options=field(t==='image_choice'?'الخيارات — المفتاح | العنوان | رابط الصورة':'الخيارات — المفتاح | العنوان','textarea',(r.options||[]).map(o=>[o.key,o.label,o.media||''].filter(Boolean).join(' | ')).join('\n'),{placeholder:'o1 | الخيار الأول\no2 | الخيار الثاني'});block.append(dynamic.options.node);}
  if(t==='multiple_choice'){dynamic.selection_min=field('أقل عدد اختيارات','number',r.selection_min||0,{min:0,max:50});dynamic.selection_max=field('أقصى عدد اختيارات — 0 بلا حد','number',r.selection_max||0,{min:0,max:50});block.append(h('div',{class:'grid two compact-grid'},dynamic.selection_min.node,dynamic.selection_max.node));}
  if(['number','currency','rating','nps','slider','matrix','emoji'].includes(t)){dynamic.min=field('أقل قيمة','number',r.min??(t==='nps'?0:1));dynamic.max=field('أعلى قيمة','number',r.max??(t==='nps'?10:5));block.append(h('div',{class:'grid two compact-grid'},dynamic.min.node,dynamic.max.node));}
  if(['rating','nps','slider','matrix','emoji'].includes(t)){dynamic.min_label=field('وصف الطرف الأدنى — اختياري','text',r.min_label||'',{placeholder:'ضعيف / غير محتمل'});dynamic.max_label=field('وصف الطرف الأعلى — اختياري','text',r.max_label||'',{placeholder:'ممتاز / محتمل جدًا'});block.append(h('div',{class:'grid two compact-grid'},dynamic.min_label.node,dynamic.max_label.node));}
  if(['short_text','long_text','number','currency','email','phone','url'].includes(t)){dynamic.placeholder=field('نص داخل الحقل — اختياري','text',r.placeholder||'',{placeholder:'مثال أو توجيه قصير'});block.append(dynamic.placeholder.node);}
  if(t==='matrix'){dynamic.rows=field('بنود المصفوفة — بند في كل سطر','textarea',(r.rows||[]).join('\n'),{placeholder:'سهولة الاستخدام\nوضوح المعلومات\nالقيمة المقدمة'});block.append(dynamic.rows.node);}
  if(t==='quiz'){dynamic.correct=field('مفتاح الإجابة الصحيحة','text',r.correct||'');dynamic.score=field('درجة السؤال','number',r.score??1,{min:0,max:10000});block.append(h('div',{class:'grid two compact-grid'},dynamic.correct.node,dynamic.score.node));}
  config.append(block);
 }
 qtype.addEventListener('change',drawType);drawType();
 const previous=current.draft.records.filter(x=>x.kind==='question'&&x.form_id===survey.input.value&&x.code!==r.code).sort((a,b)=>a.order-b.order),branch=selectField('إظهار السؤال بشرط — اختياري',[['','دائمًا'],...previous.map(q=>[q.code,q.title])],r.show_if?.code||''),equals=field('الإجابة التي تُظهر السؤال','text',r.show_if?.equals||'',{placeholder:'مثال: yes أو o2'});logic.append(h('div',{class:'grid two compact-grid'},order.node,required.node),enabled.node,branch.node,equals.node,h('p',{class:'muted small'},'الشرط البسيط يعتمد على سؤال سابق في الاستبيان نفسه. استخدمه فقط عندما يكون المسار مفهومًا للزائر.'));
 const saveQuestionBtn=h('button',{type:'submit',class:'btn'},'حفظ السؤال');
 const d=modal(record?'تعديل سؤال':'إضافة سؤال',form,true);form.append(h('div',{class:'editor-savebar'},saveQuestionBtn,button('إلغاء',()=>d.discard(),'btn secondary')));
 let savingQuestion=false;
 form.addEventListener('submit',async ev=>{ev.preventDefault();if(savingQuestion)return;savingQuestion=true;saveQuestionBtn.disabled=true;const x={...r,kind:'question',code:code.input.value.trim(),title:title.input.value.trim(),body:body.input.value.trim(),order:Number(order.input.value||0),enabled:enabled.input.checked,required:required.input.checked,form_id:survey.input.value,qtype:qtype.value,options:[],rows:[],show_if:branch.input.value?{code:branch.input.value,equals:equals.input.value}:null,placeholder:dynamic.placeholder?.input.value.trim()||'',min_label:dynamic.min_label?.input.value.trim()||'',max_label:dynamic.max_label?.input.value.trim()||'',selection_min:Number(dynamic.selection_min?.input.value||0),selection_max:Number(dynamic.selection_max?.input.value||0),presentation:'default'};if(dynamic.options)x.options=dynamic.options.input.value.split('\n').filter(v=>v.trim()).map((line,i)=>{const a=line.split('|').map(v=>v.trim());return{key:a[0]||`o${i+1}`,label:a[1]||a[0],media:a[2]||''};});if(dynamic.min)x.min=Number(dynamic.min.input.value);if(dynamic.max)x.max=Number(dynamic.max.input.value);if(dynamic.rows)x.rows=dynamic.rows.input.value.split('\n').map(v=>v.trim()).filter(Boolean);if(dynamic.correct)x.correct=dynamic.correct.input.value.trim();if(dynamic.score)x.score=Number(dynamic.score.input.value||1);const previous=structuredClone(current.draft);const idx=record?current.draft.records.findIndex(z=>z.code===record.code):-1;if(idx>=0)current.draft.records[idx]=x;else current.draft.records.push(x);try{await save();d.close();await renderTab();}catch(e){current.draft=previous;toast(msg(e),true);}finally{savingQuestion=false;saveQuestionBtn.disabled=false;}});
}

function pollsManager(){
 host.append(h('p',{class:'lead'},'التصويت مستقل عن الاستبيان: أنشئ سؤالًا واحدًا واضحًا، اختر طريقة الإجابة، ثم حدد وقت الفتح والإغلاق وإظهار النتائج.'));
 host.append(h('div',{class:'toolbar'},button('+ تصويت جديد',()=>editPoll(null),'btn'),button('استيراد Excel / CSV',async()=>{tab='import';await renderTab();},'btn secondary')));
 const polls=current.draft.records.filter(r=>r.kind==='poll').sort((a,b)=>a.order-b.order),list=h('div',{class:'stack'});
 for(const q of polls){
  const meta=h('div',{},h('span',{class:'eyebrow'},q.poll_style==='secret'?'تصويت سري':'تصويت'),h('h3',{},q.title),h('p',{class:'muted'},`${types[q.qtype]||q.qtype} · ${q.status==='open'?'مفتوح':'مغلق'}${q.start?' · يبدأ '+new Date(q.start).toLocaleString('ar-YE'):''}${q.end?' · ينتهي '+new Date(q.end).toLocaleString('ar-YE'):''}`));
  const actions=h('div',{class:'actions'},button('تعديل',()=>editPoll(q),'text-btn'),button(q.status==='open'?'إغلاق':'فتح',async()=>{q.status=q.status==='open'?'closed':'open';await save();await renderTab();},'btn secondary'));
  list.append(h('article',{class:'card mini'},h('div',{class:'between'},meta,actions)));
 }
 if(!polls.length)list.append(h('div',{class:'empty'},'لا يوجد تصويت بعد. أنشئ تصويتًا واحدًا واضحًا وجرّبه في المعاينة قبل النشر.'));
 host.append(list);
}
function editPoll(record){
 const r=record||{kind:'poll',code:'',title:'',body:'',order:current.draft.records.length+1,enabled:true,qtype:'single_choice',options:[],min:1,max:5,poll_style:'quick',status:'open',show_results:true,start:'',end:''};
 const form=h('form',{class:'editor'}),code=field('رمز التصويت','text',r.code,{placeholder:'poll-priority'}),title=field('سؤال التصويت','text',r.title),body=field('شرح قصير — اختياري','textarea',r.body||''),style=selectField('نموذج التصويت',[['quick','تصويت سريع'],['image_battle','منافسة صور'],['live','تصويت حي'],['rating','تصويت تقييم'],['secret','تصويت سري']],r.poll_style||'quick'),qtype=selectField('طريقة الإجابة',[['single_choice','اختيار واحد'],['multiple_choice','اختيارات متعددة'],['image_choice','اختيار بالصور'],['rating','تقييم رقمي'],['ranking','ترتيب الخيارات'],['emoji','تقييم تعبيري']],r.qtype||'single_choice'),status=selectField('الحالة',[['open','مفتوح'],['closed','مغلق']],r.status||'open'),show=check('عرض النتائج للجمهور',r.show_results!==false),startF=field('موعد الفتح — اختياري','datetime-local',isoToLocalInput(r.start)),endF=field('موعد الإغلاق — اختياري','datetime-local',isoToLocalInput(r.end)),enabled=check('مفعّل',r.enabled!==false),dynamic=h('div',{class:'question-type-config'});
 form.append(code.node,title.node,body.node,style.node,qtype.node,dynamic,startF.node,endF.node,status.node,show.node,enabled.node);
 let optsF,minF,maxF;
 function draw(){dynamic.replaceChildren();const t=qtype.input.value;if(['single_choice','multiple_choice','image_choice','ranking'].includes(t)){optsF=field(t==='image_choice'?'الخيارات — المفتاح | العنوان | رابط الصورة':'الخيارات — كل خيار في سطر: المفتاح | العنوان','textarea',(r.options||[]).map(o=>[o.key,o.label,o.media||''].filter(Boolean).join(' | ')).join('\n'));dynamic.append(optsF.node);}else{optsF=null;}if(['rating','emoji'].includes(t)){minF=field('أقل قيمة','number',r.min??1);maxF=field('أعلى قيمة','number',r.max??5);dynamic.append(minF.node,maxF.node);}else{minF=maxF=null;} }
 qtype.input.addEventListener('change',draw);style.input.addEventListener('change',()=>{if(style.input.value==='secret'){show.input.checked=false;show.input.disabled=true;}else show.input.disabled=false;});draw();style.input.dispatchEvent(new Event('change'));
 const savePollBtn=h('button',{type:'submit',class:'btn'},'حفظ التصويت في المسودة');
 const d=modal(record?'تعديل التصويت':'تصويت جديد',form,true);form.append(savePollBtn);
 let savingPoll=false;
 form.addEventListener('submit',async ev=>{ev.preventDefault();if(savingPoll)return;savingPoll=true;savePollBtn.disabled=true;const x={...r,kind:'poll',code:code.input.value.trim(),title:title.input.value.trim(),body:body.input.value.trim(),order:r.order||current.draft.records.length+1,enabled:enabled.input.checked,qtype:qtype.input.value,poll_style:style.input.value,status:status.input.value,show_results:style.input.value==='secret'?false:show.input.checked,start:localInputToISO(startF.input.value),end:localInputToISO(endF.input.value),options:[],rows:[],required:true};if(optsF)x.options=optsF.input.value.split('\n').filter(Boolean).map((line,i)=>{const a=line.split('|').map(v=>v.trim());return{key:a[0]||`o${i+1}`,label:a[1]||a[0],media:a[2]||''};});if(minF)x.min=Number(minF.input.value);if(maxF)x.max=Number(maxF.input.value);const previous=structuredClone(current.draft);const idx=record?current.draft.records.findIndex(z=>z.code===record.code):-1;if(idx>=0)current.draft.records[idx]=x;else current.draft.records.push(x);try{await save();d.close();await renderTab();}catch(e){current.draft=previous;toast(msg(e),true);}finally{savingPoll=false;savePollBtn.disabled=false;}});
}

function ratingsManager(){const site=current;
  const presets={
    simple:[{key:'overall',label:'التقييم العام',weight:100}],
    event:[{key:'organization',label:'التنظيم',weight:25},{key:'content',label:'جودة المحتوى',weight:25},{key:'value',label:'القيمة والفائدة',weight:25},{key:'overall',label:'التجربة العامة',weight:25}],
    booth:[{key:'innovation',label:'الابتكار',weight:25},{key:'service',label:'وضوح الخدمات',weight:25},{key:'staff',label:'تعامل الفريق',weight:25},{key:'booth',label:'تجربة الجناح',weight:25}],
    service:[{key:'quality',label:'جودة الخدمة',weight:30},{key:'ease',label:'سهولة الاستخدام',weight:25},{key:'usefulness',label:'الفائدة',weight:25},{key:'overall',label:'الانطباع العام',weight:20}]
  };
  let criteria=structuredClone(site.draft.rating_criteria?.length?site.draft.rating_criteria:presets.simple);
  const scoring=selectField('طريقة احتساب النتيجة',[['arithmetic','متوسطات المعايير دون وزن مركب'],['weighted','متوسط موزون للمعايير المكتملة']],site.draft.rating_scoring||'arithmetic');
  const summary=h('div',{class:'notice small'}),list=h('div',{class:'rating-admin-list'}),actions=h('div',{class:'actions'});
  function redraw(){
    list.replaceChildren();
    criteria.forEach((c,i)=>{
      const key=field('رمز المعيار','text',c.key,{required:true,maxlength:40}),label=field('المعيار الذي يراه الزائر','text',c.label,{required:true,maxlength:120}),weight=field('الوزن النسبي','number',c.weight,{min:0,max:100,step:'any'});
      key.input.addEventListener('input',()=>c.key=key.input.value.trim());
      label.input.addEventListener('input',()=>c.label=label.input.value.trim());
      weight.input.addEventListener('input',()=>{c.weight=weight.input.value;updateSummary();});
      list.append(h('article',{class:'card rating-criterion-card'},h('div',{class:'question-order'},String(i+1)),h('div',{class:'rating-criterion-fields'},key.node,label.node,weight.node),h('div',{class:'question-admin-actions'},button('↑',()=>{if(i){[criteria[i-1],criteria[i]]=[criteria[i],criteria[i-1]];redraw();}},'icon-btn'),button('↓',()=>{if(i<criteria.length-1){[criteria[i+1],criteria[i]]=[criteria[i],criteria[i+1]];redraw();}},'icon-btn'),button('حذف',()=>{if(criteria.length===1){toast('يجب إبقاء معيار واحد على الأقل.',true);return;}criteria.splice(i,1);redraw();},'text-btn danger'))));
    });
    add.disabled=criteria.length>=10;updateSummary();
  }
  function updateSummary(){summary.textContent='مجموع الأوزان: '+criteria.reduce((n,c)=>n+Number(c.weight||0),0)+(scoring.input.value==='weighted'?' · تُحتسب النتيجة المركبة فقط عندما تكتمل المعايير.':' · الأوزان لا تغيّر المتوسطات في هذا النمط.');}
  scoring.input.addEventListener('change',updateSummary);
  const add=button('+ معيار جديد',()=>{if(criteria.length>=10)return;const used=new Set(criteria.map(c=>c.key));let n=1;while(used.has('criterion'+n))n++;criteria.push({key:'criterion'+n,label:'معيار جديد',weight:10});redraw();},'btn secondary');
  const form=h('form',{class:'rating-editor'});
  const saveBtn=h('button',{class:'btn',type:'submit'},'حفظ معايير التقييم');
  for(const[k,label]of Object.entries({simple:'تقييم عام',event:'فعالية',booth:'جناح/جهة',service:'خدمة'}))actions.append(button(label,()=>{criteria=structuredClone(presets[k]);redraw();toast('تم اختيار القالب. احفظ ثم انشر لتطبيقه على التقييمات الجديدة.');},'btn secondary'));
  form.append(h('div',{class:'survey-intro'},h('div',{},h('h2',{},'معايير التقييم وطريقة احتسابها'),h('p',{class:'muted'},'كل معيار من 1 إلى 5. تبقى التقييمات القديمة مرتبطة بنسختها؛ تغيير المعايير لا يعيد تفسيرها.')),actions),h('div',{class:'card form-card'},scoring.node,summary,list,h('div',{class:'actions'},add),h('p',{class:'muted small'},'الأوزان نسبية ولا يلزم أن تجمع إلى 100. اترك النمط الأول إذا كنت تريد عرض المتوسطات فقط. النمط الموزون يضيف نتيجة مركبة ولا يغيّر المتوسطات الأصلية.')));
  redraw();
  const mark=draftEditor(form,site,saveBtn,()=>({...site.draft,
    rating_criteria:criteria.map(c=>({key:String(c.key||'').trim(),label:String(c.label||'').trim(),weight:Number(c.weight||0)})),
    rating_scoring:scoring.input.value
  }));
  form.addEventListener('input',mark);
  form.addEventListener('change',mark);
  form.addEventListener('click',e=>{if(e.target.closest('button[type=button]')&&!e.target.closest('.editor-savebar'))mark();},true);
  host.append(form);
}

function factDataEditor(record,display){
  const series=structuredClone(record.series||[]),timeline=structuredClone(record.timeline||[]);
  const numeric=h('section',{class:'card mini fact-series-editor'}),dated=h('section',{class:'card mini fact-timeline-editor'});
  const numericRows=h('div',{class:'record-list'}),datedRows=h('div',{class:'record-list'});
  numeric.addEventListener('invalid',()=>{numeric.hidden=false;},true);dated.addEventListener('invalid',()=>{dated.hidden=false;},true);
  const addPoint=button('+ قيمة للمقارنة أو الاتجاه',()=>{if(series.length>=24)return;series.push({label:'',value:''});drawSeries();},'btn secondary');
  const addEvent=button('+ واقعة في الخط الزمني',()=>{if(timeline.length>=24)return;timeline.push({date:'',title:'',body:''});drawTimeline();},'btn secondary');
  function drawSeries(){
    numericRows.replaceChildren();
    series.forEach((point,i)=>{
      const label=field('عنوان القيمة '+(i+1),'text',point.label,{maxlength:120}),value=field('القيمة '+(i+1),'number',point.value,{step:'any',min:-1e12,max:1e12});
      label.input.addEventListener('input',()=>point.label=label.input.value);
      value.input.addEventListener('input',()=>point.value=value.input.value);
      numericRows.append(h('div',{class:'card form-card'},label.node,value.node,h('div',{class:'actions'},button('↑',()=>{if(i){[series[i-1],series[i]]=[series[i],series[i-1]];drawSeries();}},'text-btn'),button('↓',()=>{if(i<series.length-1){[series[i+1],series[i]]=[series[i],series[i+1]];drawSeries();}},'text-btn'),button('حذف القيمة',()=>{series.splice(i,1);drawSeries();},'text-btn danger'))));
    });addPoint.disabled=series.length>=24;
  }
  function drawTimeline(){
    datedRows.replaceChildren();
    timeline.forEach((point,i)=>{
      const original=point.date||'',day=String(original).slice(0,10),when=field('تاريخ الواقعة '+(i+1),'date',day),title=field('عنوان الواقعة '+(i+1),'text',point.title,{maxlength:200}),body=field('تفاصيل الواقعة '+(i+1),'textarea',point.body||'',{maxlength:1000});
      when.input.addEventListener('input',()=>point.date=when.input.value===day?original:when.input.value);
      title.input.addEventListener('input',()=>point.title=title.input.value);body.input.addEventListener('input',()=>point.body=body.input.value);
      datedRows.append(h('div',{class:'card form-card'},when.node,title.node,body.node,button('حذف الواقعة',()=>{timeline.splice(i,1);drawTimeline();},'text-btn danger')));
    });addEvent.disabled=timeline.length>=24;
  }
  function show(){numeric.hidden=!['trend','comparison'].includes(display.input.value);dated.hidden=display.input.value!=='timeline';}
  numeric.append(h('h4',{},'قيم منشورة للمقارنة أو الاتجاه'),h('p',{class:'muted small'},'أدخل قياسين على الأقل لرسم مقارنة أو اتجاه. جميع القيم تستخدم الوحدة والمصدر المحددين للبطاقة؛ ترتيبها يحدد تسلسل الاتجاه.'),numericRows,addPoint);
  dated.append(h('h4',{},'وقائع مؤرخة'),h('p',{class:'muted small'},'أدخل التواريخ والعناوين المعتمدة. هذه بيانات منشورة يدويًا، ولا تُنشئ حركات حضور أو إحصاءات تشغيل.'),datedRows,addEvent);
  display.input.addEventListener('change',show);drawSeries();drawTimeline();show();
  return{node:h('div',{},numeric,dated),values:()=>{
    const points=series.filter(p=>String(p.label||'').trim()||p.value!==''&&p.value!==null&&p.value!==undefined),events=timeline.filter(p=>p.date||String(p.title||'').trim()||String(p.body||'').trim());
    if(points.some(p=>!String(p.label||'').trim()||p.value===''||p.value===null||p.value===undefined||!Number.isFinite(Number(p.value)))){numeric.hidden=false;throw new Error('أكمل عنوان وقيمة كل نقطة في قائمة الرسم أو احذف الصف غير المكتمل.');}
    if(events.some(p=>!p.date||!String(p.title||'').trim())){dated.hidden=false;throw new Error('أكمل تاريخ وعنوان كل واقعة أو احذف الصف غير المكتمل.');}
    return{series:points.map(p=>({label:p.label,value:p.value})),timeline:events.map(p=>({...p}))};
  }};
}

function resourceChoices(records,key) {
  const names=new Map();
  for (const row of records) {
    if (row.kind!=='session') continue;
    const values=key==='room'?[row.room]:row.speakers||[];
    for (const name of values) if (name) names.set(sessionResourceKey(name),name);
  }
  return [...names.entries()].sort((a,b)=>a[1].localeCompare(b[1],'ar'));
}
function sessionFields(form,fields,record,site) {
  const room=field('القاعة','text',record.room||'',{maxlength:100,placeholder:'مثال · قاعة النور',autocomplete:'off'});
  const speakers=field('المتحدثون','textarea',(record.speakers||[]).join('\n'),{
    maxlength:1400,placeholder:'اسم عام في كل سطر',rows:3});
  fields.room=room;fields.speakers=speakers;
  fields.buffer_minutes=field('وقت التجهيز أو التنقّل بعد الجلسة بالدقائق','number',record.buffer_minutes||0,
    {min:0,max:240,step:1,inputmode:'numeric'});
  const extra=h('details',{class:'schedule-extra',open:!!(record.buffer_minutes||record.room_ref||record.speaker_refs)},
    h('summary',{},'فترة التجهيز وربط الموارد'),fields.buffer_minutes.node,
    h('small',{},'تحجز المدة القاعة والمتحدثين بعد نهاية الجلسة، دون تغيير الموعد الظاهر للزائر.'));
  const refs=new Map();
  if(site.workspace_schedule||record.room_ref||record.speaker_refs){
    const pattern='[A-Za-z0-9][A-Za-z0-9_\\-]{0,39}';
    const code=(label,value,placeholder)=>field(label,'text',value,{maxlength:40,pattern,placeholder,dir:'ltr',autocomplete:'off'});
    fields.room_ref=code('رمز القاعة في المساحة',record.room_ref||'','HALL-1');
    const rows=h('div',{class:'resource-fields'});
    extra.append(h('p',{},'اختياري · وحّد الرمز في فعاليات مساحة العمل لمنع الحجز المتزامن حتى عند اختلاف الاسم. استخدم أحرفًا إنجليزية وأرقامًا وشرطات.'),
      fields.room_ref.node,rows);
    const initial=new Map((record.speakers||[]).map((name,i)=>[sessionResourceKey(name),record.speaker_refs?.[i]||'']));
    function sync(){
      const visible=new Set(speakerValues(speakers.input.value).slice(0,12));
      for(const name of visible){
        const key=sessionResourceKey(name);
        if(!refs.has(key))refs.set(key,code('رمز المتحدث · '+name,initial.get(key)||'','SP-1'));
      }
      rows.replaceChildren(...Array.from(visible,name=>refs.get(sessionResourceKey(name)).node));
      for(const key of refs.keys())if(!rows.contains(refs.get(key).node))refs.delete(key);
    }
    speakers.input.addEventListener('input',sync);sync();
  }
  extra.addEventListener('invalid',()=>{extra.open=true;},true);
  const rooms=resourceChoices(site.draft.records,'room');
  const people=resourceChoices(site.draft.records,'speakers');
  const list=h('datalist',{id:'session-rooms-'+newRequestKey()},rooms.map(([,name])=>h('option',{value:name})));
  room.input.setAttribute('list',list.id);
  const picker=selectField('إضافة متحدث سابق',[['','اختر من المسودة'],...people.map(([,name])=>[name,name])],'');
  picker.input.addEventListener('change',()=>{
    const name=picker.input.value;
    if(!name)return;
    const names=speakerValues(speakers.input.value);
    if(!names.some(other=>sessionResourceKey(other)===sessionResourceKey(name))){
      speakers.input.value=[...names,name].join('\n');
      speakers.input.dispatchEvent(new Event('input',{bubbles:true}));
    }
    picker.input.value='';speakers.input.focus();
  });
  const box=h('fieldset',{class:'resource-editor'},
    h('legend',{},'القاعة والمتحدثون'),
    h('p',{},'استخدم الأسماء المصرّح بنشرها فقط. ميّز المتشابه منها باسم الجهة. اكتب حتى 12 اسمًا، كل اسم في سطر.'),
    h('div',{class:'resource-fields'},room.node,list,people.length?picker.node:null),speakers.node,extra);
  form.insertBefore(box,fields.start.node);
  return ()=>speakerValues(speakers.input.value).map(name=>refs.get(sessionResourceKey(name))?.input.value.trim().toUpperCase()||'');
}
function speakerValues(value) {
  return value.split(/\n|\|/u).map(name=>name.trim()).filter(Boolean);
}

// One chronological view of active assignments, independent of the general content order.
function resourcePlanner(records) {
  const sessions=records.filter(r=>r.kind==='session'&&r.enabled&&(r.room||r.speakers?.length))
    .sort((a,b)=>Date.parse(a.start)-Date.parse(b.start));
  if (!sessions.length) return;
  const rooms=resourceChoices(sessions,'room'),people=resourceChoices(sessions,'speakers');
  const chooseRoom=selectField('عرض القاعة',[['','كل القاعات'],...rooms],'');
  const chooseSpeaker=selectField('عرض المتحدث',[['','كل المتحدثين'],...people],'');
  const summary=h('p',{role:'status'}),list=h('div',{class:'resource-rows'});
  const time=new Intl.DateTimeFormat('ar-YE',{dateStyle:'medium',timeStyle:'short'});
  let limit=8;
  const more=button('عرض المزيد من الجلسات',()=>{limit+=8;render();},'text-btn');
  function render(){
    const matches=sessions.filter(item=>(!chooseRoom.input.value||sessionResourceKey(item.room)===chooseRoom.input.value)
      &&(!chooseSpeaker.input.value||item.speakers?.some(name=>sessionResourceKey(name)===chooseSpeaker.input.value)));
    summary.textContent=matches.length?'عدد الجلسات المطابقة '+matches.length+' من '+sessions.length:'لا توجد جلسات مطابقة في المسودة.';
    list.replaceChildren(...matches.slice(0,limit).map(item=>h('article',{},
      h('div',{},h('strong',{},item.title),h('small',{},time.format(Date.parse(item.start))+' حتى '+time.format(Date.parse(item.end)))),
      h('div',{},item.room||'دون قاعة',h('small',{},item.speakers?.join('، ')||'دون متحدث محدد')),
      button('تعديل الموعد',()=>editRecord(item),'btn secondary'))));
    more.hidden=matches.length<=limit;
  }
  for(const select of [chooseRoom,chooseSpeaker])select.input.addEventListener('change',()=>{limit=8;render();});
  render();
  host.append(h('section',{class:'resource-planner','aria-label':'توزيع القاعات والمتحدثين'},
    h('h3',{},'توزيع القاعات والمتحدثين'),
    h('p',{},'الجلسات المفعّلة في المسودة · '+rooms.length+' قاعة · '+people.length+' متحدث · '+time.resolvedOptions().timeZone),
    h('div',{class:'resource-fields'},chooseRoom.node,chooseSpeaker.node),summary,list,more));
}

function content(){const kinds=filterKinds(),toolbar=h('div',{class:'toolbar'},kinds.map(k=>button('+ '+labels[k],()=>editRecord(null,k),'btn secondary')),button('استيراد Excel / CSV',async()=>{tab='import';await renderTab();},'text-btn'));host.append(toolbar);if(kinds.includes('session'))resourcePlanner(current.draft.records);const list=current.draft.records.filter(r=>kinds.includes(r.kind)).sort((a,b)=>a.order-b.order);if(!list.length)host.append(h('div',{class:'empty'},'لا يوجد محتوى بعد. ابدأ بإضافة يدوية أو استيراد القالب.'));const table=h('div',{class:'record-list'});for(const r of list){table.append(h('article',{class:'record-line'},h('span',{class:'tag'},labels[r.kind]),h('div',{class:'record-title'},h('strong',{},r.title),h('small',{class:'muted'},r.code+(r.qtype?' · '+types[r.qtype]:''))),h('span',{class:'muted'},r.enabled?'ظاهر':'مخفي'),button('تعديل',()=>editRecord(r),'text-btn'),button('حذف من المسودة',async()=>{if(!confirm('حذف المادة من المسودة؟ النسخ المنشورة القديمة والإجابات تبقى محفوظة.'))return;const site=current,siteId=site.id,previous=structuredClone(site.draft),viewRevision=adminViewRevision,selectionRevision=siteSelectionRevision;site.draft.records=site.draft.records.filter(x=>x.code!==r.code);try{await save(site);if(current?.id===siteId&&adminViewRevision===viewRevision&&siteSelectionRevision===selectionRevision)await reload();}catch(e){site.draft=previous;toast(msg(e),true);}},'text-btn danger')));}const search=field('ابحث في هذا القسم','search','',{placeholder:'العنوان أو الرمز…'});search.input.addEventListener('input',()=>{const term=search.input.value.trim().toLowerCase();for(const row of table.children)row.hidden=!row.textContent.toLowerCase().includes(term);});host.append(search.node,table);}
// Preserve authored seconds and UTC offsets when only the title or description changes.
function sessionTime(field, original) {
  if (original && field.value===isoToLocalInput(original)) return original;
  return localInputToISO(field.value);
}

function reviewSessionTime(form,fields,enabled,record,site,readRefs){
  const start=fields.start.input,end=fields.end.input,room=fields.room.input,speakers=fields.speakers.input;
  const zone=Intl.DateTimeFormat().resolvedOptions().timeZone;
  const summary=h('section',{class:'session-review',role:'status','aria-live':'polite','aria-atomic':'true'});
  const date=new Intl.DateTimeFormat('ar-YE',{dateStyle:'long',timeStyle:'short'});
  function duration(ms){
    const seconds=Math.floor(ms/1000);
    const mins=Math.floor(seconds/60);
    const rest=seconds%60;
    return (mins?mins+' د':'')+(mins&&rest?' و':'')+(rest?rest+' ث':'')||'أقل من ثانية';
  }
  form.append(summary);
  function render(){
    for(const input of [start,end,room,speakers])input.setCustomValidity('');
    const header=h('h3',{},'مراجعة الموعد');
    summary.dataset.state='ready';
    summary.replaceChildren(header,h('p',{},'بتوقيت جهازك · ',h('bdi',{dir:'ltr'},zone)));
    function error(field,message){
      summary.dataset.state='error';
      field.setCustomValidity(message);
      summary.append(h('p',{},message));
    }
    for (const input of [start,end]){
      if (input.validity.badInput || (input.value && isoToLocalInput(input.value)!==input.value.slice(0,16))) {
        error(input,'راجع التاريخ والوقت. قد تكون الساعة غير متاحة في منطقتك الزمنية.');
        return;
      }
    }
    const roomKey=sessionResourceKey(room.value),names=speakerValues(speakers.value);
    const keys=new Set(names.map(sessionResourceKey));
    const roomRef=fields.room_ref?.input.value.trim().toUpperCase(),refs=readRefs().filter(Boolean);
    const buffer=Number(fields.buffer_minutes.input.value);
    if(roomRef&&!roomKey)return error(room,msg('SESSION_REF_INVALID'));
    if(refs.length!==new Set(refs).size)return error(speakers,msg('SESSION_SPEAKER_REFS_INVALID'));
    if(!Number.isInteger(buffer)||buffer<0||buffer>240||(buffer&&!roomKey&&!keys.size))return error(room,msg('SESSION_BUFFER_INVALID'));
    const invalid=value=>Array.from(value).length>100||/[|\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/u.test(value)||!/[\p{L}\p{N}]/u.test(sessionResourceKey(value));
    if(room.value.trim()&&invalid(room.value.trim()))return error(room,msg('SESSION_RESOURCE_INVALID'));
    if(names.some(invalid))return error(speakers,msg('SESSION_RESOURCE_INVALID'));
    if(names.length>12)return error(speakers,msg('SESSION_SPEAKERS_INVALID'));
    if(keys.size!==names.length)return error(speakers,msg('SESSION_SPEAKER_DUPLICATE'));
    if(enabled.input.checked&&(roomKey||keys.size)&&(!start.value||!end.value)){
      return error(!start.value?start:end,msg('SESSION_RESOURCE_TIMES_REQUIRED'));
    }
    if (!start.value){
      if (end.value) error(start,'أدخل وقت البداية أو احذف وقت النهاية لحفظ جلسة دون موعد.');
      else summary.append(h('p',{},'يمكن حفظ الجلسة دون موعد. لن تضاف إلى ملف التقويم حتى تحدد البداية.'));
      return;
    }
    const from=Date.parse(sessionTime(start,record.start));
    if (!end.value) {
      summary.append(h('p',{},'تبدأ الجلسة في '+date.format(from)+'. أضف النهاية لفحص تداخل المواعيد.'));
      return;
    }
    const until=Date.parse(sessionTime(end,record.end));
    if (until<=from) {
      error(end,'يجب أن تكون النهاية بعد البداية. راجع تاريخ النهاية إذا امتدت الجلسة إلى اليوم التالي.');
      return;
    }
    summary.append(h('p',{},date.format(from)+' حتى '+date.format(until)+' · المدة '+duration(until-from)));
    if (!enabled.input.checked) {
      summary.append(h('p',{},'الجلسة مخفية. فعّلها لمراجعة التداخل مع الجلسات الأخرى.'));
      return;
    }
    const free=until+buffer*60000;
    if(buffer)summary.append(h('p',{},'الموارد متاحة مجددًا في '+date.format(free)));
    const overlaps=site.draft.records.filter(other=>other.kind==='session'&&other.enabled&&other.code!==record.code
      && Date.parse(other.start)<free && Date.parse(other.end)+Number(other.buffer_minutes||0)*60000>from)
      .sort((a,b)=>Date.parse(a.start)-Date.parse(b.start));
    if (!overlaps.length) {
      summary.append(h('p',{},'لا يوجد تداخل مع الجلسات المفعّلة ذات المواعيد المكتملة في المسودة.'));
      return;
    }
    const clashes=[];
    for(const item of overlaps){
      if((roomKey&&sessionResourceKey(item.room)===roomKey)||(roomRef&&roomRef===item.room_ref?.toUpperCase()))clashes.push([room,'القاعة '+item.room,item.title]);
      for(const [i,person] of (item.speakers||[]).entries()){
        if(keys.has(sessionResourceKey(person))||refs.includes(item.speaker_refs?.[i]?.toUpperCase()))clashes.push([speakers,'المتحدث '+person,item.title]);
      }
    }
    if(clashes.length){
      error(clashes[0][0],'هذا الموعد محجوز. غيّر الوقت أو اختر قاعة أو متحدثًا آخر.');
      summary.append(h('ul',{},clashes.slice(0,6).map(([,label,title])=>h('li',{},label+' · '+title))));
      if(clashes.length>6)summary.append(h('p',{},'تعارضات أخرى · '+(clashes.length-6)));
      return;
    }
    summary.dataset.state='conflict';
    summary.append(h('p',{},'جلسات متزامنة في المسودة · '+overlaps.length+'. يمكنك الحفظ إذا كان التزامن مقصودًا.'),
      h('ul',{},overlaps.slice(0,5).map(item=>h('li',{},item.title+' · '+date.format(Date.parse(item.start))+' حتى '+date.format(Date.parse(item.end))))));
    if (overlaps.length>5) summary.append(h('p',{},'عدد الجلسات المتداخلة الأخرى '+(overlaps.length-5)));
  }
  form.addEventListener('input',render);
  render();
  return render;
}

function editRecord(record,kind){const site=current,siteId=site.id,viewRevision=adminViewRevision,selectionRevision=siteSelectionRevision;let factData=null;const r=record||{kind,code:'',title:'',body:'',order:site.draft.records.length+1,enabled:true};kind=r.kind;const form=h('form',{class:'editor'}),fields={};function add(key,label,type='text',val=r[key]??''){const f=field(label,type,type==='datetime-local'?isoToLocalInput(val):val);fields[key]=f;form.append(f.node);return f;}
add('code','رمز ثابت — أحرف وأرقام إنجليزية');add('title',kind==='question'||kind==='poll'?'نص السؤال':'العنوان');add('body','التفاصيل أو الوصف','textarea');add('order','ترتيب الظهور','number');const enabled=check('مفعّل وظاهر',r.enabled);form.append(enabled.node);
if(['question','poll'].includes(kind)){const opts=Object.entries(types).filter(([k])=>kind!=='poll'||['single_choice','multiple_choice','image_choice','rating','ranking','emoji'].includes(k));fields.qtype=selectField('نوع السؤال',opts,r.qtype||'single_choice');form.append(fields.qtype.node);add('options','الخيارات: كل سطر «المفتاح | العنوان | رابط الصورة الاختياري»','textarea',(r.options||[]).map(o=>[o.key,o.label,o.media||''].join(' | ')).join('\n'));add('min','أقل قيمة رقمية','number',r.min??1);add('max','أعلى قيمة رقمية','number',r.max??5);add('rows','صفوف المصفوفة — كل صف بسطر','textarea',(r.rows||[]).join('\n'));if(kind==='question'){add('form_id','مجموعة الاستبيان — الرموز المتطابقة تشكّل نموذجًا واحدًا','text',r.form_id||'main');add('show_if_code','أظهره فقط إذا أجاب عن سؤال سابق برمز — اختياري','text',r.show_if?.code||'');add('show_if_equals','الإجابة التي تُظهر السؤال','text',r.show_if?.equals||'');add('correct','الإجابة الصحيحة للاختبار — مفتاح الخيار مثل o1','text',r.correct||'');add('score','درجة السؤال / الاختبار','number',r.score??1);}else{fields.poll_style=selectField('نموذج التصويت',[['quick','تصويت سريع'],['image_battle','منافسة صور'],['live','تصويت حي'],['rating','تصويت تقييم'],['secret','تصويت سري']],r.poll_style||'quick');form.append(fields.poll_style.node);fields.status=selectField('حالة التصويت',[['open','مفتوح'],['closed','مغلق']],r.status||'open');form.append(fields.status.node);fields.show_results=check('عرض النتائج العامة',r.show_results??true);form.append(fields.show_results.node);add('start','موعد فتح التصويت','datetime-local');add('end','موعد إغلاق التصويت','datetime-local');form.append(h('p',{class:'notice small'},'لجولة جديدة أو تغيير الخيارات بعد بدء الأصوات استخدم رمز تصويت جديدًا.'));}fields.required=check('إجابة إلزامية داخل النموذج — لا تتعلق ببيانات الهوية',r.required);form.append(fields.required.node);}
else{add('media','صورة أو فيديو — رابط HTTPS أو مسار مرفوع');fields.media_type=selectField('نوع الوسيط',[['image','صورة'],['video','فيديو']],r.media_type||'image');form.append(fields.media_type.node);add('url','رابط المتابعة أو العرض — HTTPS / tel / mailto');add('tag','تصنيف / وسم');if(kind==='service'){fields.subtype=selectField('نوع ما يتم عرضه',[['service','خدمة'],['product','منتج'],['platform','منصة'],['app','تطبيق'],['solution','حل'],['feature','ميزة'],['package','باقة'],['offer','عرض']],r.subtype||'service');form.append(fields.subtype.node);}if(['session','ad','offer'].includes(kind)){add('start','تاريخ ووقت البداية','datetime-local');add('end','تاريخ ووقت النهاية','datetime-local');}if(kind==='ad'){fields.format=selectField('قالب الإعلان',[['spotlight','إبراز'],['banner','شريط عريض'],['visual','مرئي'],['compact','مختصر']],r.format||'spotlight');form.append(fields.format.node);fields.placement=selectField('موضع الإعلان',[['all','بين جميع الأقسام'],...site.draft.sections.map(s=>[s.key,'بعد '+s.title])],r.placement||'all');form.append(fields.placement.node);}if(kind==='fact'){add('value','القيمة','number',r.value??0).input.step='any';add('unit','الوحدة مثل % / خدمة');add('source','مصدر الرقم أو الحقيقة');fields.display=selectField('طريقة العرض',[['number','بطاقة رقمية'],['percentage','نسبة مئوية'],['bar','شريط مقارنة'],['trend','اتجاه / تغير'],['comparison','مقارنة'],['timeline','خط زمني'],['donut','حلقة'],['text','حقيقة نصية']],r.display||'number');form.append(fields.display.node);const maximum=add('maximum','المقام أو الحد الأعلى للنسبة','number',r.maximum??100);maximum.input.step='any';maximum.input.min='1';maximum.input.max='1000000000000';factData=factDataEditor(r,fields.display);form.append(factData.node);}}
const readRefs=kind==='session'?sessionFields(form,fields,r,site):null;
const validateTime=readRefs?reviewSessionTime(form,fields,enabled,r,site,readRefs):null;
const saveRecordBtn=h('button',{type:'submit',class:'btn'},'فحص وحفظ المادة');
const dialog=modal((record?'تعديل ':'إضافة ')+labels[kind],form,true);form.append(saveRecordBtn,button('رفع وسائط',upload,'btn secondary'));let savingRecord=false;form.addEventListener('submit',async ev=>{ev.preventDefault();if(savingRecord)return;if(validateTime){validateTime();if(!form.reportValidity())return;}savingRecord=true;saveRecordBtn.disabled=true;const previous=structuredClone(site.draft);try{const x={...r,kind};for(const[k,f]of Object.entries(fields))x[k]=f.input.type==='checkbox'?f.input.checked:f.input.type==='datetime-local'?(validateTime?sessionTime(f.input,r[k]):localInputToISO(f.input.value)):f.input.value;x.enabled=enabled.input.checked;if(kind==='session'){x.speakers=speakerValues(x.speakers);x.room=x.room.trim();x.speaker_refs=readRefs();x.buffer_minutes=Number(x.buffer_minutes||0);if(x.room_ref)x.room_ref=x.room_ref.trim().toUpperCase();}if(kind==='fact'&&factData)Object.assign(x,factData.values());if(['question','poll'].includes(kind)){x.options=(x.options||'').split('\n').filter(s=>s.trim()).map((line,i)=>{const vals=line.split('|').map(s=>s.trim());return vals.length===1?{key:'o'+(i+1),label:vals[0],media:''}:{key:vals[0],label:vals[1],media:vals[2]||''};});x.rows=(x.rows||'').split('\n').filter(s=>s.trim());x.show_if=x.show_if_code?{code:x.show_if_code,equals:x.show_if_equals}:null;}const idx=record?site.draft.records.findIndex(x=>x.code===record.code):-1;if(idx>=0)site.draft.records[idx]=x;else site.draft.records.push(x);await save(site);if(current?.id===siteId&&adminViewRevision===viewRevision&&siteSelectionRevision===selectionRevision)await reload();dialog.close();}catch(e){site.draft=previous;toast(msg(e),true);}finally{savingRecord=false;saveRecordBtn.disabled=false;}});}
async function upload(){return openRegisteredMediaUpload({siteId:current.id});}
function fileBase64(file){return new Promise((ok,no)=>{const r=new FileReader();r.onload=()=>ok(r.result.split(',')[1]);r.onerror=()=>no(r.error);r.readAsDataURL(file);});}
function imports(){
  const site=current,base='/api/admin/sites/'+site.id,viewRevision=adminViewRevision;
  const chosen=selectField('نوع CSV فقط — Excel يقرأ أسماء الأوراق',Object.entries(labels),'question');
  const input=h('input',{type:'file',accept:'.csv,.xlsx','aria-label':'ملف Excel أو CSV'});
  const paste=field('أو الصق CSV مع صف العناوين','textarea');
  const result=h('div',{class:'import-results','aria-live':'polite'});
  let sequence=0;
  const active=()=>current?.id===site.id&&viewRevision===adminViewRevision&&result.isConnected;
  function invalidate(){
    sequence++;result.replaceChildren();
  }
  chosen.input.addEventListener('change',invalidate);
  input.addEventListener('change',()=>{if(input.files.length)paste.input.value='';invalidate();});
  paste.input.addEventListener('input',()=>{if(paste.input.value)input.value='';invalidate();});
  const preview=button('فحص ومعاينة الاستيراد',async()=>{
    invalidate();
    const request=sequence;
    const file=input.files[0],kind=chosen.input.value;
    let payload;
    if(file){
      if(file.size>3*1024*1024)throw new Error('الملف أكبر من 3 MB.');
      payload=file.name.toLowerCase().endsWith('.xlsx')?{name:file.name,base64:await fileBase64(file)}:{kind,csv:await file.text()};
    }else{
      if(!paste.input.value.trim())throw new Error('اختر ملفًا أو الصق محتوى CSV قبل الفحص.');
      payload={kind,csv:paste.input.value};
    }
    if (!active()||request!==sequence)return;
    const x=await api(base+'/imports/preview',payload);
    if (!active()||request!==sequence)return;
    result.replaceChildren(h('div',{class:'notice'},x.records.length+' سجلات قابلة للعرض · '+x.errors.length+' أخطاء · نسخة المسودة '+x.base_rev));
    if(x.errors.length){
      const issues=x.errors.slice(0,50).map(item=>{
        const parts=[item.sheet,item.row?'الصف '+item.row:'',msg(item.error),item.sessions?.join(' / ')];
        return h('li',{},parts.filter(Boolean).join(' · '));
      });
      result.append(h('div',{class:'import-issues',role:'alert'},
        h('strong',{},'صحّح البيانات ثم أعد الفحص.'),h('ul',{},issues),
        x.errors.length>50?h('p',{},'تظهر أول 50 مشكلة.'):null));
    }
    if(x.ignored_sheets?.length)result.append(h('p',{},'أوراق لم تُستورد · '+x.ignored_sheets.join('، ')));
    result.append(h('div',{class:'record-list'},x.records.slice(0,25).map(r=>h('div',{class:'record-line'},
      h('code',{},r.code),h('span',{},labels[r.kind]),h('div',{},h('strong',{},r.title),
        r.kind==='session'?h('p',{class:'muted'},[r.room,...(r.speakers||[])].filter(Boolean).join(' · ')):null)))));
    if(x.records.length>25)result.append(h('p',{},'تظهر أول 25 مادة. يشمل الاعتماد جميع السجلات الصالحة.'));
    if(!x.valid)return;
    const commit=button('اعتماد الاستيراد وحفظ المسودة',async()=>{
      if(!active()||request!==sequence)return;
      const locked=[preview,chosen.input,input,paste.input];
      locked.forEach(node=>node.disabled=true);
      try{
        await api(base+'/imports/'+x.id+'/commit',{});
        if(!active())return;
        commit.remove();
        result.append(h('p',{class:'success'},'تم الحفظ في المسودة.'));
        toast('تم الاستيراد. راجع المحتوى ثم انشره.');
        const latest=await api(base);
        if(active())current=latest;
      }finally{locked.forEach(node=>node.disabled=false);}
    });
    result.append(commit);
  });
  host.append(h('div',{class:'card form-card'},
    h('h3',{},'إدخال جماعي، لكن القرار لك قبل الحفظ'),
    h('p',{class:'muted'},'الاستيراد يضيف إلى المسودة فقط. لا ينشر تلقائيًا ولا يستورد أصواتًا أو إحصاءات حضور مصطنعة.'),
    h('a',{href:'/templates/PulseX_Windows04_Import.xlsx',class:'btn secondary',download:true},'تنزيل قالب Excel لجميع مواد الصفحة'),
    h('div',{class:'import-sessions'},h('strong',{},'استيراد برنامج الجلسات'),
      h('p',{},'أدخل القاعة في room وأسماء المتحدثين في speakers وافصل الأسماء بعلامة |. أضف مدة التجهيز في buffer_minutes. في المساحات استخدم room_ref وspeaker_refs بالترتيب نفسه.'),
      h('div',{class:'actions'},h('a',{href:'/templates/Eventna_Sessions.xlsx',download:true},'قالب الجلسات Excel'),
        h('a',{href:'/templates/Sessions.csv',download:true},'قالب الجلسات CSV'))),
    chosen.node,input,paste.node,preview,result));
}
let stopMetrics=()=>{};
function metrics(){stopMetrics();const site=current;stopMetrics=renderMetricsDashboard({host,site,sites:allSites,isActive:()=>tab==='metrics'&&current.id===site.id});}
function preview(){const width=selectField('حجم المعاينة',[['390','هاتف · 390'],['820','تاب · 820'],['1100','حاسوب · 1100'],['1024','كشك · 1024']],'390');const frame=h('iframe',{title:'المعاينة الفعلية لمسودة الصفحة',src:'/?preview='+current.id,class:'preview-frame',width:'390',height:'760'});width.input.addEventListener('change',()=>frame.width=width.input.value);host.append(h('p',{class:'muted'},'يعرض نفس مكوّنات الجمهور ببيانات المسودة المحفوظة. الإجابات داخل المعاينة لا تدخل النتائج. هذه ليست محاكاة ضغط أو تعدد أجهزة متزامنة.'),width.node,h('div',{class:'preview-wrap'},frame));}
async function devicesTab(current){
  const revision=adminViewRevision;
  const base='/api/admin/sites/'+encodeURIComponent(current.id)+'/devices';
  const {devices}=await api(base);
  if(revision!==adminViewRevision)return;
  const types={operator:'بوابة / جهاز مشغل',kiosk:'كشك',tablet:'تابلت',display:'شاشة عرض'};
  const states={active:'نشط',disabled:'موقوف مؤقتًا',retired:'مسحوب نهائيًا'};
  const points=(current.draft.access_control?.checkpoints??[{key:'main',label:'البوابة الرئيسية'}]).filter(p=>p.enabled!==false);
  const format=value=>value?new Date(value).toLocaleString('ar-YE'):'—';
  const pending=devices.reduce((sum,d)=>sum+(d.pending_count||0),0);
  host.append(h('div',{class:'kpi-grid'},[
    ['طرفيات مسجّلة',devices.length],['نشطة',devices.filter(d=>d.status==='active').length],
    ['لم تتصل بعد',devices.filter(d=>!d.last_seen_at).length],['عمليات معلّقة مُبلّغ عنها',pending]
  ].map(([label,value])=>h('div',{class:'kpi'},h('span',{},label),h('strong',{},value)))),
    h('p',{class:'muted small'},'الأعداد من آخر اتصال لكل جهاز. تحقّق من الطابور على الطرفية نفسها قبل تغيير صلاحياتها، خصوصًا عند انقطاع الشبكة.'));

  if(current.kind==='event'&&current.can_manage&&current.permissions.includes('guests.checkin')){
    host.append(button('نسخ طابور البوابة واستعادته',async()=>{
      if(revision!==adminViewRevision)return;
      tab='settings';
      await renderTab();
      host.querySelector('.gate-archive')?.scrollIntoView({block:'start'});
    },'btn secondary'));
  }
  function policyFields(old={},creating=false){
    const scoped=Array.isArray(old.checkpoints);
    const scope=selectField('نطاق نقاط الوصول',[['all','جميع النقاط المفعّلة'],['selected','نقاط محددة فقط']],scoped?'selected':'all');
    const options=points.map(p=>check((p.label||p.key)+' · '+p.key,scoped&&old.checkpoints.includes(p.key)));
    const unknown=scoped?old.checkpoints.filter(key=>!points.some(p=>p.key===key)):[];
    const choices=h('div',{},options.map(o=>o.node));
    scope.input.onchange=()=>{choices.hidden=scope.input.value==='all';};
    scope.input.onchange();
    const gate=h('div',{},scope.node,choices,!points.length?h('p',{class:'notice'},'لا توجد نقاط مفعّلة. راجع إعدادات الدخول.'):null,
      unknown.length?h('p',{class:'notice'},'نقاط سابقة غير متاحة حاليًا · '+unknown.join('، ')+'. راجع النطاق قبل الحفظ.'):null);
    const start=field(creating?'بداية صلاحية الطرفية — اختياري':'بداية الصلاحية','datetime-local',isoToLocalInput(old.valid_from));
    const end=field(creating?'نهاية صلاحية الطرفية — اختياري':'نهاية الصلاحية','datetime-local',isoToLocalInput(old.valid_until));
    const node=h('div',{},gate,h('p',{class:'muted small'},'التوقيت المحلي · '+Intl.DateTimeFormat().resolvedOptions().timeZone+' · اترك الوقتين فارغين للعمل دون فترة محددة.'),
      h('div',{class:'grid'},start.node,end.node));
    function values(latest={}){
      const meta={...latest};
      if(!gate.hidden){
        if(!points.length)throw new Error('فعّل نقطة وصول واحدة على الأقل قبل ربط المشغل.');
        if(scope.input.value==='selected'){
          const selected=points.filter((_,i)=>options[i].input.checked).map(p=>p.key);
          if(!selected.length)throw new Error('اختر نقطة وصول مفعّلة واحدة على الأقل.');
          meta.checkpoints=selected;
        }else delete meta.checkpoints;
      }
      if(!start.input.validity.valid||!end.input.validity.valid)throw new Error('أكمل تاريخ ووقت الصلاحية.');
      meta.valid_from=sessionTime(start.input,old.valid_from)||null;
      meta.valid_until=sessionTime(end.input,old.valid_until)||null;
      if(meta.valid_from&&meta.valid_until&&Date.parse(meta.valid_from)>=Date.parse(meta.valid_until))
        throw new Error('يجب أن تنتهي صلاحية الطرفية بعد بدايتها.');
      return meta;
    }
    return {node,gate,values};
  }

  const name=field('اسم الجهاز','text','',{required:true,maxlength:160});
  const type=selectField('نوع الطرفية',Object.entries(types).filter(([key])=>key!=='operator'||current.kind==='event'),current.kind==='event'?'operator':'tablet');
  const policy=policyFields({},true),result=h('div');
  type.input.onchange=()=>{policy.gate.hidden=type.input.value!=='operator';};
  type.input.onchange();
  const create=button('إنشاء وربط الطرفية',async()=>{
    if(!name.input.value.trim())throw new Error('أدخل اسم الجهاز.');
    const deviceType=type.input.value;
    const r=await api(base,{name:name.input.value.trim(),device_type:deviceType,metadata:policy.values()});
    if(revision!==adminViewRevision)return;
    const note=h('p',{role:'status'});
    const pair=button('ربط هذا المتصفح بهذه الطرفية',async()=>{
      try{
        const gate=deviceType==='operator';
        note.textContent='جارٍ التحقق من الربط…';
        const linked=await saveDeviceToken(r.device_token,gate?current.id:'',current.id);
        if(!linked?.paired)throw new Error('تعذّر تأكيد ربط الجهاز. راجع الاتصال ثم أعد المحاولة.');
        if(gate&&!Number.isInteger(linked.prepared_guests))throw new Error('لم يتم تجهيز سجل الزوار. تحقّق من الاتصال وأعد الربط قبل استخدام البوابة.');
        pair.textContent=gate?'تم ربط بوابة المسح':'تم ربط الطرفية';
        note.textContent=gate?'تم ربط بوابة المشغل وتجهيزها للمسح. تم تجهيز '+linked.prepared_guests+' زائر محليًا.':'هذا النوع لا يحصل على دليل زوار البوابة.';
        if(gate&&!result.querySelector('.open-linked-scanner'))result.append(h('a',{class:'btn open-linked-scanner',href:'/e/'+current.slug+'/scan'},'فتح بوابة الدخول الآن'));
      }catch(error){note.textContent=msg(error);throw error;}
    },'btn secondary');
    result.replaceChildren(h('div',{class:'notice'},'احفظ رمز الجهاز الآن. لن يظهر مرة أخرى.',h('code',{},r.device_token),note,
      h('div',{class:'actions'},pair,button('تم الحفظ — حدّث القائمة',()=>renderTab(),'text-btn'))));
    create.replaceWith(h('strong',{},'تم إنشاء الطرفية · '+name.input.value.trim()));
    name.input.disabled=type.input.disabled=true;
    policy.node.inert=true;
  });
  host.append(h('div',{class:'card form-card'},h('h3',{},'إضافة طرفية'),name.node,type.node,policy.node,create,result));

  const list=h('div',{class:'record-list'});
  const filters=directoryFilters(list,'الطرفيات',['الجهاز','نوع الجهاز','الحالة','آخر ظهور','آخر مزامنة','معلّق']);
  const rows=[];
  for(const d of devices){
    const meta=d.metadata_json||{};
    const active=d.status==='active',retired=d.status==='retired';
    const label=states[d.status],kind=types[d.device_type]||d.device_type;
    const shift=Date.parse(meta.valid_from)>Date.now()?'لم تبدأ المناوبة':Date.parse(meta.valid_until)<=Date.now()?'انتهت المناوبة':'ضمن وقت الصلاحية';
    const card=h('div',{class:'card mini'},h('div',{class:'between'},h('strong',{},d.name),h('span',{class:'tag'},kind)),
      h('p',{},label,active?' · '+shift:'',d.app_version?' · إصدار '+d.app_version:''),
      h('p',{class:'muted small'},'آخر ظهور · '+(d.last_seen_at?format(d.last_seen_at):'لم يتصل')+' · آخر مزامنة · '+format(d.last_sync_at)),
      d.pending_count?h('p',{class:'notice'},'العمليات المعلّقة حسب آخر اتصال · '+d.pending_count):null);
    rows.push([d.name,kind,label,d.last_seen_at||'لم يتصل',d.last_sync_at||'—',d.pending_count??0]);
    list.append(card);
    if(retired)continue;
    const status=selectField('الحالة',Object.entries(states),d.status);
    const edit=policyFields(meta);
    edit.gate.hidden=d.device_type!=='operator'||current.kind!=='event';
    const warning=h('p',{class:'notice',role:'status',hidden:true});
    status.input.onchange=()=>{
      const stopping=status.input.value!==d.status&&status.input.value!=='active';
      warning.hidden=!stopping;
      warning.textContent=stopping?'سيُمنع الجهاز من المزامنة. راجع العمليات المعلّقة أولًا. لن تُحفظ تعديلات النقاط والمناوبة عند الإيقاف أو السحب.':'';
    };
    const save=button('حفظ الحالة',async()=>{
      const next=status.input.value;
      const stopping=next!==d.status&&next!=='active';
      const latest=(await api(base)).devices.find(item=>item.id===d.id);
      if(revision!==adminViewRevision)return;
      const scope=m=>JSON.stringify([m?.checkpoints,m?.valid_from,m?.valid_until]);
      if(!latest||latest.status!==d.status||scope(latest.metadata_json)!==scope(meta))
        throw new Error('تغيّرت إعدادات الطرفية. حدّث الصفحة قبل الحفظ.');
      if(stopping&&(next==='retired'||latest.pending_count||!latest.last_seen_at||Date.now()-Date.parse(latest.last_seen_at)>300000)){
        const action=next==='retired'?'السحب نهائي ويتطلب تسجيل جهاز جديد.':'سيُوقف الجهاز مؤقتًا.';
        if(!confirm(action+' العمليات المعلّقة حسب آخر اتصال · '+(latest.pending_count||0)+' وقد يتغيّر العدد دون اتصال. تحقّق من الطابور على الجهاز قبل قطع المزامنة. هل تريد المتابعة؟'))return;
      }
      await api(base+'/'+encodeURIComponent(d.id),stopping?{status:next}:{status:next,metadata:edit.values(latest.metadata_json)},'PATCH');
      if(revision===adminViewRevision){toast('تم تحديث الطرفية.');await renderTab();}
    },'btn secondary');
    card.append(status.node,warning,edit.node,save);
  }
  host.append(h('h3',{},'الطرفيات'),filters.node,list);
  filters.update(rows);
  const diagnostics=h('section',{});
  host.append(diagnostics);
  try{await renderDeviceOperations({host:diagnostics,current,devices});}
  catch(error){diagnostics.append(h('p',{role:'alert'},'تعذّر تحميل التشخيص. '+msg(error)));}
}

function accountRequestReceipt(r){
  if(r.invitation_token)return h('div',{class:'notice',role:'status'},h('strong',{},'دعوة لتقديم طلب مدير منصة'),h('p',{},'سلّم الرابط لصاحب الحساب ليقدم طلبه ويختار كلمة مروره. الدعوة وحدها لا تنشئ حسابًا أو جلسة. يبقى اعتمادك الصريح مطلوبًا بعد تقديمه.'),h('a',{class:'btn secondary',href:'/account/invite#'+encodeURIComponent(r.invitation_token),target:'_blank',rel:'noopener noreferrer'},'رابط تقديم طلب المدير المدعو'));
  return h('div',{class:'notice',role:'status'},h('strong',{},'بانتظار الموافقة'),h('p',{},'رقم الطلب: '+r.id+' · المشرف: '+(r.supervisor_name||r.supervisor_id)),h('p',{},'لم يُنشأ حساب أو وصول جديد. سلّم رابط المتابعة لصاحب الطلب عبر قناة آمنة؛ لا توجد رسالة آلية.'),r.tracking_token?h('a',{class:'btn secondary',href:'/account/request#'+encodeURIComponent(r.tracking_token),target:'_blank',rel:'noopener noreferrer'},'متابعة الطلب وتعيين كلمة المرور بعد الموافقة'):null);
}
async function signupRequestsPanel(){return h('div',{class:'notice'},'طلبات الحسابات والانضمام الجديدة تظهر في «طلبات الحسابات». الطلب القديم غير المرتبط يحتاج إعادة تقديم، ولا ينشئ حسابًا تلقائيًا.');}
async function accountRequestsPanel(){
  const target=h('section',{class:'card form-card'});host.append(target);
  const state=selectField('حالة طلب الحساب',[['','جميع الحالات'],['pending','بانتظار الموافقة'],['approved','معتمد'],['rejected','مرفوض'],['expired','منتهي'],['cancelled','ملغى']],'pending');
  const scope=field('النطاق — اختياري','search','',{placeholder:'اسم المؤسسة أو الفعالية'});
  const kind=selectField('نوع الطلب',[['','الكل'],['personal','حساب شخصي'],['signup','حساب جهة'],['site','حساب مساحة'],['organization','عضوية مؤسسة'],['committee','تكليف لجنة'],['access','وصول لمساحة']],'');
  const rows=h('div',{class:'record-list'}),error=h('p',{role:'status','aria-live':'polite'});
  target.append(h('h2',{},'مراجعة طلبات الحسابات'),h('p',{class:'muted'},'تظهر طلبات النطاق المخوّل لك والمُعيّن لك إشرافها. الموافقة تنشئ الحساب والارتباطات معًا؛ الحساب الموجود يحتفظ بكلمة مروره وصلاحياته السابقة.'),state.node,scope.node,kind.node,button('تحديث الطلبات',draw,'btn secondary'),error,rows);
  async function draw(){try{
    const x=await api('/api/admin/account-requests'+(state.input.value?'?status='+state.input.value:''));
    rows.replaceChildren();error.textContent='';
    const combined=[...x.requests,...(x.submitted_requests||[]).filter(r=>!x.requests.some(a=>a.id===r.id))];
    for(const r of combined.filter(r=>(!scope.input.value||(r.scope_name||r.scope_id).includes(scope.input.value.trim()))&&(!kind.input.value||r.purpose===kind.input.value))){
      const detail=({owner:'مالك المؤسسة',admin:'مدير المؤسسة',editor:'محرر',analyst:'محلل',auditor:'مدقق',event_manager:'مدير الفعالية',reception:'الاستقبال',scanner:'مسح الدخول',committee_supervisor:'مشرف اللجان والدعوات'})[r.assignment_role||r.membership_role]||'';
      const role=({organizer:'منظم',agency:'حساب جهة',member:r.purpose==='personal'?'حساب شخصي':'عضو',platform:'مدير منصة'})[r.requested_role]||r.requested_role;
      const row=h('article',{class:'card mini'},h('strong',{},r.name),h('p',{dir:'ltr'},r.phone||r.email||''),h('p',{},[role,detail,r.organization_name,r.scope_name||r.scope_id].filter(Boolean).join(' · ')),h('code',{},r.id),h('span',{class:'tag'},({pending:'بانتظار الموافقة',approved:'معتمد',rejected:'مرفوض',expired:'منتهي',cancelled:'ملغى'})[r.status]),h('p',{class:'muted'},'المشرف: '+r.supervisor_name+' · '+new Date(r.created_at).toLocaleString('ar-YE')));
      if(r.decision_reason)row.append(h('p',{},r.decision_reason));
      if(r.status==='pending'&&r.requested_by!==user.id&&r.supervisor_id===user.id)row.append(button('موافقة',()=>decision(r,'approved'),'btn secondary'),button('رفض مع السبب',()=>decision(r,'rejected'),'text-btn'));
      else if(r.status==='pending')row.append(h('p',{class:'muted'},'بانتظار مراجعة المشرف المعيّن؛ لا يمكنك اعتماد طلب قدمته بنفسك.'));
      if(r.status==='approved'&&r.setup_expired)row.append(button('تجديد صلاحية تعيين كلمة المرور',async()=>{await api('/api/admin/account-requests/'+r.id+'/setup-link',{});await draw();},'btn secondary'));
      if(r.user_id)row.append(h('p',{},'معرف الحساب: '+r.user_id+(r.setup_required?' · بانتظار تعيين كلمة المرور':' · تمت معالجة الطلب')));
      rows.append(row);
    }
    if(!rows.childNodes.length)rows.append(h('p',{class:'muted'},'لا توجد طلبات مطابقة ضمن نطاق مراجعتك.'));
  }catch(e){error.textContent=msg(e);}}
  function decision(r,status){
    const reason=field('سبب الرفض الموجّه لصاحب الطلب','textarea','',{required:status==='rejected',maxlength:500}),body=h('div',{class:'form-card'},h('p',{},status==='approved'?'ستُنشأ أو تُربط هوية دخول واحدة، وتُفعّل العضوية أو التكليف المحدد. لن تتغير كلمة مرور حساب موجود.':'اكتب سببًا واضحًا ومناسبًا لصاحب الطلب دون تفاصيل أمنية داخلية.'),status==='rejected'?reason.node:null),d=modal(status==='approved'?'اعتماد طلب الحساب':'رفض طلب الحساب',body);
    body.append(button('تأكيد القرار',async()=>{if(status==='rejected'&&!reason.input.reportValidity())return;await api('/api/admin/account-requests/'+r.id,{status,reason:reason.input.value},'PATCH');d.close();toast('تمت مراجعة الطلب.');await draw();}));
  }
  state.input.addEventListener('change',draw);await draw();
}
async function users(){
  if(user.role==='agency'){host.append(h('p',{},'إنشاء الحسابات يتم بواسطة المنظم.'));return;}
  const site=current,view=adminViewRevision,sid=site.id,endpoint='/api/admin/sites/'+sid+'/users';
  const active=()=>current===site&&view===adminViewRevision&&tab==='users'&&requestedSiteId===sid;
  if(!active())return;
  let data;
  try{data=await api(endpoint);}catch(e){if(active())host.append(h('p',{},msg(e)));return;}
  if(!active())return;
  const name=field('اسم المستخدم'),phone=field('رقم الهاتف','tel','',{required:true,maxlength:40,inputmode:'tel',dir:'ltr'});let requestKey=newRequestKey();for(const f of [name,phone])f.input.addEventListener('input',()=>{requestKey=newRequestKey();});
  const result=h('div',{'aria-live':'polite'}),list=h('div',{class:'record-list'});
  const pending=h('div',{class:'record-list'}),history=h('div',{class:'record-list'}),refreshStatus=h('div',{'aria-live':'polite'});
  const statusLabel=status=>({pending:'بانتظار الموافقة',approved:'معتمد',rejected:'مرفوض',expired:'منتهي الصلاحية',cancelled:'ملغى'})[status]||status;
  function requestRow(r){
    return h('div',{class:'record-line'},r.name,r.phone||r.email,h('span',{class:'tag'},statusLabel(r.status)),r.status==='pending'?h('span',{class:'actions'},
      h('span',{class:'muted'},'تتم المراجعة من تبويب طلبات الحسابات.'),
      null):null);
  }
  const canAdminister=u=>u.id!==user.id&&(user.role==='platform'||(user.role==='organizer'&&['agency','member'].includes(u.role)));
  const filters=directoryFilters(list,'الحسابات',['الاسم','الدور','الحالة']);
  function draw(x){
    list.replaceChildren(...x.users.map(u=>h('div',{class:'record-line'},u.name,u.phone||u.email,u.role,h('span',{class:'tag'},u.setup_required?'بانتظار تعيين كلمة المرور':u.active?'نشط':'موقوف'),
      u.active&&canAdminister(u)?button('إعادة تعيين كلمة المرور',()=>resetManagedPassword(u.id),'text-btn'):null,
      canAdminister(u)?button(u.active?'إيقاف':'تفعيل',async()=>{if(!active())return;await api(endpoint+'/'+u.id,{active:!u.active},'PATCH');toast(u.active?'تم إيقاف الحساب وإنهاء جلساته.':'تم تفعيل الحساب.');await refresh();},'text-btn'):null)));
    filters.update(x.users.map(u=>[u.name,({platform:'مدير المنصة',organizer:'منظّم',agency:'جهة',member:'عضو',attendee:'زائر'})[u.role]||u.role,
      u.setup_required?'بانتظار تعيين كلمة المرور':u.active?'نشط':'موقوف']));
    const requests=x.requests||[];
    pending.replaceChildren(...requests.filter(r=>r.status==='pending').map(requestRow));
    if(!pending.childNodes.length)pending.append(h('p',{class:'muted'},'لا توجد طلبات معلقة.'));
    history.replaceChildren(...requests.filter(r=>r.status!=='pending').map(requestRow));
  }
  async function refresh(){
    try{const x=await api(endpoint);draw(x);refreshStatus.replaceChildren();}
    catch(e){refreshStatus.replaceChildren(h('div',{class:'notice',role:'alert'},'تعذر تحديث القائمة: '+msg(e)+' لم تُعد عملية الحفظ. ',button('إعادة تحميل القائمة',refresh,'btn secondary')));}
  }
  host.append(['platform','organizer'].includes(user.role)?h('div',{class:'card form-card'},h('h3',{},'طلب حساب لهذه المساحة'),h('p',{class:'muted'},current.kind==='platform'?'أرسل رابطًا خاصًا للمرشح ليقدّم طلبه بنفسه، ثم راجعه. لا تنشئ الدعوة حسابًا ولا تمنح التسجيل العام دور المنصة.':'سيُرسل طلب اعتماد للمشرف. لا ينشأ حساب أو وصول قبل الموافقة. يمكن لصاحب الحساب تقديم طلبه إذا كنت المشرف الوحيد.'),name.node,phone.node,
    button('إرسال طلب حساب',async()=>{
      if(!active())return;
      const r=await api(site.kind==='platform'?'/api/admin/platform-account-invites':endpoint,{request_key:requestKey,name:name.input.value,phone:phone.input.value});
      requestKey=newRequestKey();
      result.replaceChildren(accountRequestReceipt(r));toast('تم إرسال الطلب للمراجعة.');
      name.input.value='';phone.input.value='';
      await refresh();
    }),result):h('p',{class:'notice'},visibleTab('committee')?'لإضافة طاقم الفعالية استخدم طلب تكليف من تبويب اللجان والصلاحيات.':'يمكنك عرض الحسابات. تواصل مع المنظّم لإدارة الوصول.'),button('تحديث قائمة الحسابات',refresh,'btn secondary'),refreshStatus,h('h3',{},'الحسابات'),filters.node,list,
    h('h3',{},'طلبات الوصول المعلقة'),h('p',{class:'muted'},'هذه طلبات وصول للموقع وليست حسابات دخول نشطة.'),pending,
    h('h3',{},'سجل طلبات الوصول'),history);
  draw(data);
  const signupPanel=await signupRequestsPanel();if(active()&&signupPanel)host.append(signupPanel);
}

async function organizationsTab(){const site=current,viewRevision=adminViewRevision,selectionRevision=siteSelectionRevision;
  const data=await api('/api/admin/organizations');
  const tenantData=await api('/api/account/tenants');if(viewRevision!==adminViewRevision||current!==site||tab!=='organizations')return;const tenantOwner=selectField('المستأجر المالك للمؤسسة',[['','وراثة من الفعالية'],...tenantData.tenants.filter(t=>t.state==='active').map(t=>[t.id,t.name])]);
  if(user.role==='agency')host.append(h('div',{class:'notice small'},'هذه المؤسسة دائمة عبر الفعاليات. يمكنك مراجعة بياناتها وأعضائها بحسب صلاحيتك، بينما إضافة مشاركة جديدة تعتمد على المنظم أو مدير المنصة.'));const wrap=h('div');host.append(h('p',{class:'lead'},'المؤسسة كيان دائم، والمشاركة في الفعالية علاقة مؤقتة. حساب المؤسسة لا يُعاد إنشاؤه في كل معرض.'),wrap);
  function inviteOrgUser(o,initialRole='admin'){const name=field('اسم المستخدم'),phone=field('رقم الهاتف','tel','',{required:true,maxlength:40,dir:'ltr'}),role=selectField('دوره داخل المؤسسة',[['owner','مالك'],['admin','مدير'],['editor','محرر'],['analyst','محلل']],initialRole),result=h('div');const body=h('div',{},h('p',{class:'muted'},'العضوية دائمة في المؤسسة. الوصول للفعاليات يعتمد على مشاركات المؤسسة النشطة.'),name.node,phone.node,role.node,result);let requestKey=newRequestKey();body.addEventListener('input',()=>{requestKey=newRequestKey();});const d=modal('إضافة مستخدم إلى '+o.name,body);body.append(button('طلب حساب / ربط عضوية',async()=>{const r=await api('/api/admin/organizations/'+o.id+'/users',{name:name.input.value,phone:phone.input.value,role:role.input.value,request_key:requestKey});requestKey=newRequestKey();result.replaceChildren(accountRequestReceipt(r));}));}
  async function editOrganization(o){
    const fresh=await api('/api/admin/organizations/'+o.id);
    if(!fresh.can_manage_profile)throw new Error('FORBIDDEN_ROLE');
    const name=field('اسم المؤسسة','text',fresh.name,{required:true,maxlength:200}),description=field('نبذة المؤسسة','textarea',fresh.profile?.description||'',{maxlength:3000}),logo=field('الشعار — رابط HTTPS أو ملف مرفوع','text',fresh.profile?.logo||''),primary=field('لون المؤسسة','color',fresh.profile?.primary||'#176B73'),website=field('الموقع الإلكتروني — HTTPS','url',fresh.profile?.website||''),status=selectField('حالة المؤسسة',[['active','نشطة'],['inactive','غير نشطة'],['archived','مؤرشفة']],fresh.status||'active');
    const form=h('form',{class:'form-card'},name.node,description.node,logo.node,primary.node,website.node,status.node,h('p',{class:'notice small'},'هذا ملف المؤسسة الدائم. لا يعيد كتابة محتوى صفحات المشاركات المنشورة. حالة المؤسسة تؤثر على ظهور فريقها العام، وتخضع صفحات الجهات أيضًا لسياسة كل فعالية.'),h('p',{class:'muted small'},'رمز المؤسسة ثابت: '+fresh.slug));
    const d=modal('تعديل ملف '+fresh.name,form,true);
    form.append(h('button',{type:'submit',class:'btn'},'حفظ ملف المؤسسة'),button('رفع شعار',upload,'btn secondary'));
    form.addEventListener('submit',async event=>{
      event.preventDefault();const saveButton=form.querySelector('[type="submit"]');saveButton.disabled=true;
      try{await api('/api/admin/organizations/'+o.id,{name:name.input.value,profile:{description:description.input.value,logo:logo.input.value,primary:primary.input.value,website:website.input.value},status:status.input.value,expected_profile_revision:fresh.profile_revision},'PATCH');toast('تم حفظ ملف المؤسسة.');d.close();if(current===site&&tab==='organizations'&&adminViewRevision===viewRevision&&siteSelectionRevision===selectionRevision)await renderTab();}
      catch(error){toast(msg(error),true);if(error.message==='ORGANIZATION_REVISION_CONFLICT'&&!form.querySelector('[data-profile-refresh]')){const refresh=button('فتح النسخة الحالية للمقارنة',()=>editOrganization(o),'btn secondary');refresh.dataset.profileRefresh='true';form.append(refresh);}}
      finally{saveButton.disabled=false;}
    });
  }
  async function showPeople(o){
    const list=h('div',{class:'record-list'}),body=h('div',{},h('p',{class:'notice small'},'الأشخاص مستقلون عن حسابات الدخول. يقتصر الظهور العام على الاسم والمسمى والصفة والجهة؛ الهاتف والبريد لا يُنشران ضمن دليل الأشخاص.'),list);
    const peopleDialog=modal('أعضاء وممثلو '+o.name,body,true);
    const roles=[['owner','مالك'],['manager','مدير'],['member','عضو'],['representative','ممثل'],['staff','طاقم'],['speaker','متحدث']];
    function personForm(person=null){
      const name=field('اسم العضو / الممثل','text',person?.name||'',{required:true,maxlength:160}),job=field('المسمى الوظيفي','text',person?.job_title||'',{maxlength:160}),email=field('البريد الخاص — اختياري','email',person?.email||'',{maxlength:200}),phone=field('الهاتف الخاص — اختياري','tel',person?.phone||'',{maxlength:60}),role=selectField('صفته',roles,person?.person_role||'member'),visible=check('إظهار الاسم والمسمى والصفة في دليل الجهة العام',!!person?.public_visible),status=selectField('حالة الشخص',[['active','نشط'],['inactive','غير نشط'],['archived','مؤرشف']],person?.status||'active');
      const form=h('form',{class:'form-card'},name.node,job.node,email.node,phone.node,role.node,person?status.node:null,visible.node,h('p',{class:'muted small'},'الظهور يتطلب أيضًا جهة ومشاركة مؤهلتين للنشر. إلغاء الخيار يسحب العرض العام عند تحديث الصفحة؛ لا يحذف سجل الشخص أو حسابه.'));
      const editor=modal(person?'تعديل بيانات '+person.name:'إضافة عضو بدون حساب',form,true);
      form.append(h('button',{type:'submit',class:'btn'},person?'حفظ بيانات الشخص':'إضافة العضو'));
      form.addEventListener('submit',async event=>{
        event.preventDefault();const saveButton=form.querySelector('[type="submit"]');saveButton.disabled=true;
        try{await api('/api/admin/organizations/'+o.id+'/people'+(person?'/'+person.id:''),{name:name.input.value,job_title:job.input.value,email:email.input.value,phone:phone.input.value,person_role:role.input.value,public_visible:visible.input.checked,...(person?{status:status.input.value}:{})},person?'PATCH':'POST');toast(person?'تم تحديث الشخص.':'تمت إضافة العضو بدون إنشاء حساب.');editor.close();await refreshPeople();}
        catch(error){toast(msg(error),true);}finally{saveButton.disabled=false;}
      });
    }
    async function refreshPeople(){
      const x=await api('/api/admin/organizations/'+o.id+'/people');if(!list.isConnected)return;
      list.replaceChildren();
      if(!x.people.length)list.append(h('div',{class:'empty'},'لا يوجد أشخاص مسجلون لهذه المؤسسة بعد.'));
      for(const person of x.people){
        const actions=h('div',{class:'actions'});
        if(o.can_manage_people)actions.append(button('تعديل الشخص',()=>personForm(person),'btn secondary'));
        if(o.can_request_account&&!person.user_id&&(person.phone||person.email))actions.append(button('طلب حساب إدارة لهذا الشخص',async()=>{const r=await api('/api/admin/organizations/'+o.id+'/people/'+person.id+'/account',{role:'editor',request_key:person.requestKey||(person.requestKey=newRequestKey())});person.requestKey=newRequestKey();modal('طلب حساب الشخص',accountRequestReceipt(r));await refreshPeople();},'btn secondary'));
        list.append(h('article',{class:'card mini'},h('div',{class:'between'},h('div',{},h('strong',{},person.name),h('p',{class:'muted'},[person.job_title,roles.find(([key])=>key===person.person_role)?.[1]].filter(Boolean).join(' · '))),h('span',{class:'tag'},person.user_id?'مرتبط بحساب':'بدون حساب')),h('p',{},[person.email,person.phone].filter(Boolean).join(' · ')||'لا توجد بيانات اتصال خاصة.'),h('p',{class:'small'},({active:'نشط',inactive:'غير نشط',archived:'مؤرشف'})[person.status]+' · '+(person.public_visible?'اختير للظهور العام':'مخفي عن الجمهور')),actions));
      }
    }
    if(o.can_manage_people)body.append(button('+ إضافة عضو بدون حساب',()=>personForm(),'btn'));
    await refreshPeople();
    return peopleDialog;
  }
  async function showMembers(o){const x=await api('/api/admin/organizations/'+o.id+'/members');const list=h('div',{class:'record-list'});for(const m of x.members){if(!o.can_request_account){list.append(h('div',{class:'record-line'},m.name,m.role,m.status));continue;}const status=selectField('حالة العضوية',[['active','نشطة'],['suspended','موقوفة'],['archived','مؤرشفة']],m.status),role=selectField('الدور',[['owner','مالك'],['admin','مدير'],['editor','محرر'],['analyst','محلل']],m.role);list.append(h('div',{class:'card mini'},h('strong',{},m.name+' · '+m.email),role.node,status.node,button('حفظ العضوية',async()=>{await api('/api/admin/organizations/'+o.id+'/members/'+m.user_id,{role:role.input.value,status:status.input.value},'PATCH');toast('تم حفظ النتيجة. تغيير الدور ينتظر اعتماد المشرف.');},'btn secondary')));}modal('أعضاء '+o.name,list,true);}
  function editParticipation(p){const status=selectField('الحالة',[['pending','قيد التجهيز'],['active','نشطة'],['suspended','موقوفة'],['expired','منتهية'],['archived','مؤرشفة']],p.status),ptype=selectField('نوع المشاركة',[['exhibitor','عارض'],['sponsor','راعٍ'],['partner','شريك'],['speaker','متحدث/جهة'],['media','إعلام'],['staff','طاقم'],['vendor','مزود']],p.participation_type),booth=field('الجناح','text',p.booth||''),vf=field('صالحة من','datetime-local',isoToLocalInput(p.valid_from||'')),vu=field('صالحة حتى','datetime-local',isoToLocalInput(p.valid_until||''));const body=h('div',{},ptype.node,status.node,booth.node,vf.node,vu.node);const d=modal('إدارة مشاركة الفعالية',body);body.append(button('حفظ التغييرات',async()=>{await api('/api/admin/participations/'+p.id,{status:status.input.value,participation_type:ptype.input.value,booth:booth.input.value,valid_from:localInputToISO(vf.input.value),valid_until:localInputToISO(vu.input.value)},'PATCH');toast('تم تحديث المشاركة.');d.close();await renderTab();}));}
  for(const o of data.organizations){wrap.append(h('article',{class:'card mini'},h('div',{class:'between'},h('div',{},h('h3',{},o.name),h('p',{class:'muted'},o.profile?.description||'لا توجد نبذة')),h('div',{class:'actions'},o.can_manage_profile?button('تعديل ملف المؤسسة',()=>editOrganization(o),'btn secondary'):null,button('الفريق / أعضاء بدون حساب',()=>showPeople(o),'text-btn'),button('عضويات الحسابات',()=>showMembers(o),'text-btn'),o.can_request_account?button('إضافة مستخدم',()=>inviteOrgUser(o),'btn secondary'):null)),h('span',{class:'tag'},o.participations.length+' مشاركات'),h('div',{class:'record-list'},o.participations.length?o.participations.map(p=>h('div',{class:'record-line'},h('span',{},p.participation_type),h('span',{},p.booth||'بدون جناح'),h('span',{class:'tag'},p.status),h('small',{class:'muted'},[p.valid_from,p.valid_until].filter(Boolean).join(' → ')),p.can_manage?button('إدارة',()=>editParticipation(p),'text-btn'):null)):[h('p',{class:'muted'},'لا توجد مشاركة فعالية مرتبطة بعد.')])));}
  if(site.kind==='event'&&['platform','organizer'].includes(user.role)){
    const available=data.organizations.filter(o=>o.can_link_participation&&!o.participations.some(p=>p.event_id===site.id));
    if(!available.length)host.append(h('p',{class:'muted'},'لا توجد مؤسسة متاحة للربط. ربط مؤسسة موجودة يتطلب صلاحية على الفعالية وعضوية مالك أو مدير نشطة في المؤسسة، أو إدارة المنصة.'));
    if(available.length){const org=selectField('مؤسسة موجودة',available.map(o=>[o.id,o.name]),available[0].id),ptype=selectField('نوع المشاركة',[['exhibitor','عارض'],['sponsor','راعٍ'],['partner','شريك'],['speaker','متحدث/جهة'],['media','إعلام']], 'exhibitor'),booth=field('الجناح — اختياري');host.append(h('div',{class:'card form-card'},h('h3',{},'ربط مؤسسة موجودة بهذه الفعالية'),h('p',{class:'muted'},'ينشئ مشاركة مؤقتة وصفحة للفعالية دون تكرار المؤسسة أو حساباتها.'),org.node,ptype.node,booth.node,button('إضافة المشاركة',async()=>{await api('/api/admin/events/'+site.id+'/participations',{organization_id:org.input.value,participation_type:ptype.input.value,booth:booth.input.value});toast('تم ربط المؤسسة بالفعالية.');await loadSites();})))}
  }
  if(['platform','organizer'].includes(user.role)){
    const name=field('اسم المؤسسة'),slug=field('رمز المؤسسة بالإنجليزية'),booth=field('رقم الجناح — اختياري');
    const desc=field('نبذة عن المؤسسة','textarea'),requestOwner=check('فتح طلب حساب مالك بعد إنشاء المؤسسة',false);
    host.append(h('div',{class:'card form-card'},h('h3',{},'إنشاء مؤسسة دائمة'),tenantOwner.node,name.node,slug.node,booth.node,desc.node,requestOwner.node,
      button('إنشاء المؤسسة'+(user.role==='organizer'?' وربطها بالفعالية الحالية':''),async()=>{
        const org=await api('/api/admin/organizations',{...(tenantOwner.input.value?{tenant_id:tenantOwner.input.value}:{}),name:name.input.value,slug:slug.input.value,booth:booth.input.value,description:desc.input.value,participation_type:'exhibitor'});
        toast('تم إنشاء المؤسسة.');
        if(requestOwner.input.checked)inviteOrgUser(org,'owner');
        await loadSites();
      })));
  }
}
async function guestsTab(current){
  const revision=adminViewRevision;
  if(current.kind!=='event'){host.append(h('div',{class:'notice'},'إدارة الزوار متاحة من مساحة الفعالية نفسها.'));return;}
  const [guestData,checkinData,policyData]=await Promise.all([
    api('/api/admin/events/'+current.id+'/guests'),
    api('/api/admin/events/'+current.id+'/guest-checkins'),
    api('/api/admin/events/'+current.id+'/admission-policy')
  ]);
  if(revision!==adminViewRevision)return;
  const guests=guestData.guests||[],checkins=checkinData.checkins||[];
  const presence=new Map((checkinData.presence||[]).map(x=>[x.guest_id,x]));
  const insideCount=Number.isFinite(checkinData.inside_count)?checkinData.inside_count:[...presence.values()].filter(x=>x.state==='inside').length;
  const access=JSON.parse(JSON.stringify(current.draft.access_control||{
    anti_passback:true,allow_reentry:true,manifest_max_age_minutes:7200,
    guest_types:[{key:'visitor',label:'زائر'},{key:'vip',label:'VIP'},{key:'staff',label:'طاقم'},{key:'speaker',label:'متحدث'},{key:'media',label:'إعلام'},{key:'exhibitor',label:'عارض'}],
    checkpoints:[{key:'main',label:'البوابة الرئيسية',enabled:true,allowed_guest_types:[],start:'',end:''}]
  }));
  const guestTypes=access.guest_types||[];
  host.append(
    h('div',{class:'guest-admin-hero card'},
      h('div',{},h('span',{class:'eyebrow'},'GUEST IDENTITY · OFFLINE READY'),h('h2',{},'تذكرة مستقلة لكل فعالية'),h('p',{class:'muted'},policyData.policy?.enabled?'الدعوات والمرافقون وأيام الحضور تُراجع عند البوابة. يحتاج الدخول إلى اتصال بالخادم لتأكيد السعة ومنع التكرار.':'توحيد صيغة الهاتف يمنع تكرار التسجيل داخل الفعالية. التسجيل المحفوظ دون اتصال يبقى مؤقتًا حتى المزامنة.')),
      h('div',{class:'actions'},h('a',{class:'btn',href:'/e/'+current.slug+'/scan',target:'_blank',rel:'noopener'},'فتح ماسح QR'),h('a',{class:'btn secondary',href:'/e/'+current.slug+(policyData.policy?.enabled?'/register':'/guest'),target:'_blank',rel:'noopener'},'فتح تسجيل الزائر'),current.permissions.includes('guests.export')?h('a',{class:'btn secondary',href:'/api/admin/events/'+current.id+'/guests/export'},'تصدير CSV'):null)
    )
  );

  attendanceDashboard(host,current.id,checkinData);
  const antiPassback=check('منع دخول/خروج متكرر دون انتقال حالة فعلي',access.anti_passback!==false);
  const allowReentry=check('السماح بإعادة الدخول بعد تسجيل خروج صحيح',access.allow_reentry!==false);
  const manifestAge=field('أقصى عمر مفضل للـManifest دون اتصال — دقيقة','number',String(access.manifest_max_age_minutes||7200),{min:5,max:10080,step:5});
  const typeLines=field('أنواع الزوار — key|الاسم، سطر لكل نوع','textarea',guestTypes.map(x=>x.key+'|'+x.label).join('\n'),{rows:5});
  const checkpointList=h('div',{class:'record-list'});
  function typeKeys(){return new Set((access.guest_types||[]).map(x=>x.key));}
  function editCheckpoint(cp=null,index=-1){
    const item=cp?{...cp,allowed_guest_types:[...(cp.allowed_guest_types||[])]}:{key:'',label:'',enabled:true,allowed_guest_types:[],start:'',end:''};
    const key=field('رمز نقطة الوصول','text',item.key,{maxlength:40,placeholder:'main / vip-gate'}),label=field('الاسم الظاهر','text',item.label,{maxlength:120}),allowed=field('الأنواع المسموحة — مفصولة بفواصل؛ فارغ = الجميع','text',(item.allowed_guest_types||[]).join(',')),enabled=check('نقطة الوصول فعالة',item.enabled!==false),start=field('تبدأ من — اختياري','datetime-local',isoToLocalInput(item.start||'')),end=field('تنتهي في — اختياري','datetime-local',isoToLocalInput(item.end||''));
    const body=h('div',{},key.node,label.node,allowed.node,enabled.node,start.node,end.node);const d=modal(cp?'تعديل نقطة الوصول':'إضافة نقطة وصول',body);
    body.append(button('حفظ',async()=>{const k=key.input.value.trim(),types=allowed.input.value.split(',').map(x=>x.trim()).filter(Boolean),valid=typeKeys();if(!/^[A-Za-z0-9_-]{1,40}$/.test(k))throw new Error('رمز نقطة الوصول غير صالح.');if((access.checkpoints||[]).some((x,i)=>x.key===k&&i!==index))throw new Error('رمز نقطة الوصول مستخدم.');if(types.some(x=>!valid.has(x)))throw new Error('نوع زائر غير معرف.');const next={key:k,label:label.input.value.trim()||k,enabled:enabled.input.checked,allowed_guest_types:[...new Set(types)],start:localInputToISO(start.input.value),end:localInputToISO(end.input.value)};if(next.start&&next.end&&new Date(next.start)>=new Date(next.end))throw new Error('وقت النهاية يجب أن يكون بعد البداية.');if(index>=0)access.checkpoints[index]=next;else access.checkpoints.push(next);current.draft.access_control=access;d.close();await save();await renderTab();},'btn'));
  }
  function drawCheckpoints(){checkpointList.replaceChildren();(access.checkpoints||[]).forEach((cp,index)=>checkpointList.append(h('div',{class:'record-line'},h('div',{class:'record-title'},h('strong',{},cp.label||cp.key),h('small',{class:'muted'},cp.key+' · '+((cp.allowed_guest_types||[]).length?'مسموح: '+cp.allowed_guest_types.join(', '):'كل الأنواع')+(cp.enabled===false?' · موقوفة':''))),button('تعديل',()=>editCheckpoint(cp,index),'text-btn'),(access.checkpoints||[]).length>1?button('حذف',async()=>{access.checkpoints.splice(index,1);current.draft.access_control=access;await save();await renderTab();},'text-btn danger'):null)));}
  drawCheckpoints();
  host.append(h('section',{class:'card form-card guest-access-policy'},h('h3',{},'سياسة الوصول والبوابات'),h('p',{class:'muted'},'تُنزل هذه السياسة مع سجل الزوار إلى أجهزة البوابات: anti-passback، إعادة الدخول، أنواع الزوار، نقاط الوصول، وأوقات السماح.'),antiPassback.node,allowReentry.node,manifestAge.node,typeLines.node,h('div',{class:'between'},h('h4',{},'نقاط الوصول'),button('إضافة نقطة',()=>editCheckpoint(),'btn secondary')),checkpointList,button('حفظ سياسة الوصول',async()=>{const parsed=typeLines.input.value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean).map(line=>{const [key,...label]=line.split('|');return{key:(key||'').trim(),label:(label.join('|')||key||'').trim()};});if(!parsed.length)throw new Error('أضف نوع زائر واحدًا على الأقل.');const keys=new Set();for(const t of parsed){if(!/^[A-Za-z0-9_-]{1,40}$/.test(t.key)||keys.has(t.key))throw new Error('رموز أنواع الزوار يجب أن تكون فريدة وبلا مسافات.');keys.add(t.key);}if((access.checkpoints||[]).some(cp=>(cp.allowed_guest_types||[]).some(x=>!keys.has(x))))throw new Error('بوابة تستخدم نوعًا تم حذفه.');access.guest_types=parsed;access.anti_passback=antiPassback.input.checked;access.allow_reentry=allowReentry.input.checked;access.manifest_max_age_minutes=Math.max(5,Math.min(10080,Number(manifestAge.input.value)||7200));current.draft.access_control=access;await save();await renderTab();},'btn')));

  if(policyData.policy?.enabled)await renderReception({host,current,user});
  else {
  const country=field('رمز الدولة','tel','+967',{maxlength:6,inputmode:'tel',dir:'ltr'}),phone=field('رقم الهاتف','tel','',{required:true,inputmode:'tel',autocomplete:'tel',dir:'ltr'}),name=field('اسم الزائر — اختياري'),org=field('الجهة — اختياري'),job=field('المسمى — اختياري'),guestType=selectField('نوع الزائر',guestTypes.map(x=>[x.key,x.label]),guestTypes.some(x=>x.key==='visitor')?'visitor':guestTypes[0]?.key||'visitor'),consent=check('تم أخذ موافقة الزائر على استخدام الهاتف لإنشاء هوية فريدة ومنع التكرار.',false);
  host.append(h('section',{class:'card form-card guest-admin-register'},h('h3',{},'تسجيل زائر من لوحة المنظم'),h('p',{class:'muted'},'إذا كان الهاتف مسجلًا في هذه الفعالية فسيُفتح رقمها نفسه. الاسم والمسمى والجهة تخص تسجيل هذه الفعالية؛ تعديلها لا يغيّر بيانات الفعاليات الأخرى.'),h('div',{class:'phone-grid'},country.node,phone.node),name.node,org.node,job.node,guestType.node,consent.node,button('تسجيل / استرجاع الزائر',async()=>{if(!consent.input.checked)throw new Error('GUEST_CONSENT_REQUIRED');const g=await api('/api/admin/events/'+current.id+'/guests',{country_code:country.input.value,phone:phone.input.value,name:name.input.value,organization:org.input.value,job_title:job.input.value,guest_type:guestType.input.value,consent:true});toast(g.event_registration_created?'تم إنشاء بطاقة لهذه الفعالية.':'تم العثور على بطاقة الزائر في هذه الفعالية دون تكرار.');await renderTab();})));

  }
  if(revision!==adminViewRevision)return;
  const search=field('بحث في الزوار','search','',{placeholder:'الاسم، الهاتف، الجهة أو رقم الزائر'}),list=h('div',{class:'guest-admin-grid'});
  function guestCard(g){
    const detail=()=>{const body=h('div',{class:'guest-admin-detail'},h('div',{class:'guest-number'},h('span',{},'رقم الزائر'),h('strong',{},g.guest_number)),h('img',{class:'guest-qr admin-guest-qr',src:'/api/public/events/'+encodeURIComponent(current.slug)+'/guests/'+encodeURIComponent(g.guest_number)+'/qr',alt:'QR '+g.guest_number}),h('p',{},g.name||'زائر'),h('p',{class:'muted'},[g.phone,g.organization,g.job_title].filter(Boolean).join(' · ')),h('div',{class:'actions'},h('a',{class:'btn secondary',href:'/e/'+current.slug+'/guest/'+encodeURIComponent(g.guest_number),target:'_blank',rel:'noopener'},'فتح البطاقة'),h('a',{class:'text-btn',href:'/api/public/events/'+encodeURIComponent(current.slug)+'/guests/'+encodeURIComponent(g.guest_number)+'/qr',download:'guest-'+g.guest_number+'.png'},'تنزيل QR')));modal('بطاقة '+(g.name||g.guest_number),body,true);};
    return h('article',{class:'card guest-admin-card'},h('div',{class:'card-body'},h('div',{class:'between'},h('span',{class:'tag'},presence.get(g.id)?.state==='inside'?'داخل الآن':'خارج الآن'),h('span',{class:'tag'},guestTypes.find(x=>x.key===g.guest_type)?.label||g.guest_type||'زائر'),h('code',{},g.guest_number)),h('h3',{},g.name||'زائر'),h('p',{class:'muted'},[g.organization,g.job_title].filter(Boolean).join(' · ')||'لا توجد بيانات إضافية'),h('p',{class:'small'},g.phone),button('عرض البطاقة وQR',detail,'btn secondary')));
  }
  function draw(){
    const q=search.input.value.trim().toLowerCase();list.replaceChildren();
    const filtered=guests.filter(g=>!q||[g.guest_number,g.name,g.phone,g.organization,g.job_title].some(v=>String(v||'').toLowerCase().includes(q)));
    if(!filtered.length){list.append(h('div',{class:'empty'},'لا يوجد زوار مطابقون.'));return;}
    list.append(...filtered.map(guestCard));
  }
  search.input.addEventListener('input',draw);draw();
  host.append(h('section',{class:'guest-directory'},h('div',{class:'between'},h('div',{},h('h2',{},'دليل الزوار'),h('p',{class:'muted'},'البيانات الكاملة ظاهرة للمنظم فقط؛ طرفية البوابة تحصل الحد الأدنى اللازم للمسح، وصفحة الزائر العامة لا تكشف الهاتف.')),h('span',{class:'tag'},guests.length+' زائر')),search.node,list));

  const history=h('div',{class:'record-list'});
  for(const x of checkins.slice(0,100)){const g=guests.find(v=>v.id===x.guest_id);history.append(h('div',{class:'record-line'},h('span',{class:'tag'},x.direction==='exit'?'خروج':'دخول'),h('strong',{},g?.name||x.guest_number),h('code',{},x.guest_number),h('span',{},x.checkpoint),h('small',{class:'muted'},x.scanned_at)));}
  host.append(h('section',{class:'guest-history'},h('h2',{},'آخر حركات المسح'),history.children.length?history:h('div',{class:'empty'},'لم تُسجل حركات مسح بعد.')));
}

async function auditTab(){
  const revision=adminViewRevision;
  const x=await api('/api/admin/audit?site_id='+encodeURIComponent(current.id)+'&limit=200');
  if(revision!==adminViewRevision)return;
  const list=h('div',{class:'record-list'});
  for(const e of x.entries){list.append(h('div',{class:'record-line'},h('small',{class:'muted'},new Date(e.at).toLocaleString('ar-YE')),h('strong',{},e.action),h('code',{},JSON.stringify(e.details||{}))));}
  host.append(h('p',{class:'lead'},'سجل للعمليات الإدارية المهمة: الدخول، الحفظ، النشر، الاستيراد، إنشاء الحسابات وغيرها.'),list);
}
async function messagingTab(){
  const path='/api/admin/integrations/messaging',view=adminViewRevision;
  let state=await api(path);
  if(view!==adminViewRevision)return;
  const provider=selectField('مزود رسائل التحقق',[['none','إيقاف الرسائل'],['channel_gateway','بوابة الرسائل']],state.setting.provider);
  const url=field('عنوان البوابة','url',state.setting.url||'',{dir:'ltr',placeholder:'https://gateway.example.com'});
  const ref=field('مرجع المفتاح','text',state.setting.key_ref||'',{dir:'ltr',placeholder:'env:PULSEX_CHANNELS_API_KEY',autocomplete:'off'});
  const status=h('p',{class:'muted'}),feedback=h('p',{role:'status','aria-live':'polite'});
  const draft=()=>provider.input.value==='none'?{provider:'none'}:
    {provider:'channel_gateway',url:url.input.value.trim(),key_ref:ref.input.value.trim()};
  const source={settings:'الإعدادات المحفوظة',environment:'متغيرات البيئة',none:'لا يوجد مزود'};
  let busy=false,dirty=false;
  function paint(){
    const gw=provider.input.value==='channel_gateway';
    url.node.hidden=!gw;ref.node.hidden=!gw;
    for(const item of [provider,url,ref])item.input.disabled=busy;
    save.disabled=preview.disabled=busy;
    test.disabled=busy||dirty||!state.active;
    status.textContent=state.setting.invalid?'تعذّرت قراءة الإعداد المحفوظ. توقفت الرسائل إلى أن تحفظ إعدادًا صالحًا.':
      source[state.source]+' · '+(state.active?'مفعّل':'غير مفعّل')+(state.key_ref_resolves===false?' · مرجع المفتاح غير متاح':'');
  }
  async function run(action){
    if(busy)return;
    busy=true;paint();feedback.textContent='جارٍ التحقق…';
    try{
      if(action==='probe'){
        const r=await api(path+'/test',{});
        feedback.textContent=r.reachable?'استجابت البوابة المحفوظة دون إرسال رسالة.':'تعذر الوصول إلى البوابة المحفوظة.';
      }else if(action==='save'){
        const body=draft();
        if(!confirm(body.provider==='none'?'إيقاف خدمة رسائل التحقق، بما في ذلك إعداد البيئة؟':'تطبيق إعداد البوابة على طلبات التحقق القادمة؟')){feedback.textContent='لم تُحفظ التغييرات.';return;}
        state=await api(path,body,'PUT');dirty=false;
        url.input.value=state.setting.url||'';ref.input.value=state.setting.key_ref||'';
        feedback.textContent='تم حفظ الإعداد.';
      }else{
        const result=await api(path+'/preview',draft());
        feedback.textContent=result.provider==='none'?'الحفظ سيوقف رسائل التحقق.':result.would_activate?
          'الصيغة صحيحة ومرجع المفتاح متاح. لم يتم الاتصال أو الحفظ.':'المفتاح غير متاح على الخادم. لن تعمل الرسائل بهذا الإعداد.';
      }
    }catch(error){feedback.textContent=msg(error);}
    finally{busy=false;paint();}
  }
  const preview=button('فحص دون اتصال',()=>run('preview'),'btn secondary');
  const save=button('حفظ الإعداد',()=>run('save'));
  const test=button('اختبار البوابة المحفوظة',()=>run('probe'),'text-btn');
  for(const item of [provider,url,ref])item.input.addEventListener('input',()=>{
    dirty=true;feedback.textContent='تغييرات غير محفوظة. يمكنك فحصها قبل التطبيق.';paint();
  });
  paint();
  host.append(h('section',{class:'card form-card'},h('h2',{},'رسائل التحقق من الهاتف'),status,
    h('p',{},'اكتب مرجع متغير البيئة فقط. لا تضع قيمة المفتاح هنا. يتصل اختبار البوابة بالإعداد المحفوظ دون إرسال رسالة.'),
    provider.node,url.node,ref.node,h('div',{class:'actions'},preview,save,test),feedback));
}
function settings(){
  settingsDirectory();
  if(current.kind==='event'&&current.can_manage&&current.permissions.includes('guests.checkin')){
    host.append(gateBackupPanel(current));
  }
  host.append(h('a',{href:'/account',class:'btn secondary'},'حسابي ورقم الهاتف'));
  if(user.role==='platform'){
    const phone=field('رقم هاتف صاحب الحساب','tel','',{required:true,inputmode:'tel',dir:'ltr'}),result=h('div',{role:'status','aria-live':'polite'});
    let searchRevision=0;
    phone.input.addEventListener('input',()=>{searchRevision++;result.replaceChildren();});
    const search=button('البحث عن الحساب',async()=>{
      if(!phone.input.reportValidity())return;
      const revision=++searchRevision;
      result.replaceChildren();
      const data=await api('/api/admin/users?phone='+encodeURIComponent(phone.input.value));
      if(revision!==searchRevision)return;
      for(const account of data.users){
        const changeStatus=button(account.active?'إيقاف الحساب':'تفعيل الحساب',async()=>{
          await api('/api/admin/users/'+encodeURIComponent(account.id),{active:!account.active},'PATCH');
          if(revision!==searchRevision)return;
          result.replaceChildren(h('p',{class:'notice'},account.active?'تم إيقاف الحساب وإنهاء جلساته. أعد البحث لتحديث القائمة.':'تم تفعيل الحساب. أعد البحث لتحديث القائمة.'));
        },'text-btn');
        result.append(h('div',{},h('strong',{},account.name),h('p',{dir:'ltr'},account.phone),
          button('إصدار رابط استعادة',()=>resetManagedPassword(account.id),'btn secondary'),changeStatus));
      }
      if(!data.users.length)result.textContent='لا يوجد حساب بهذا الرقم.';
    });
    host.append(h('section',{class:'card form-card'},h('h3',{},'مساعدة مستخدم في استعادة حسابه'),phone.node,search,result));
  }
  const preferenceHost=h('div',{});host.append(preferenceHost);preferencePanel(preferenceHost,{authenticated:true,user}).catch(e=>toast(msg(e),true));
  host.append(
    h('div',{class:'notice'},'بعد تجهيز التاب: اخرج من حساب الإدارة، وأغلق لوحة الإدارة. استخدم وضع الكشك في نظام التشغيل لمنع وصول الجمهور لإعدادات المتصفح.'),
    current.can_manage?h('div',{},button('نسخة احتياطية من الطابور المحلي — للمشغل',()=>backup(current),'btn secondary'),
      h('small',{class:'muted'},' جرد للمعرّفات والحالات في هذه المساحة فقط. لا يصلح للاستعادة.')):null
  );
  const old=field('كلمة المرور الحالية','password');
  const pair=passwordPair();
  host.append(h('div',{class:'card form-card'},old.node,pair.node,
    button('تغيير كلمة المرور وإنهاء الجلسات',async()=>{
      validatePasswords(pair,old.input.value);
      if(!pair.password.input.reportValidity()||!pair.confirmation.input.reportValidity())return;
      await api('/api/auth/password',{current:old.input.value,password:pair.password.input.value,confirmation:pair.confirmation.input.value});
      setCSRF('');
      location.href='/admin';
    })
  ));
}
async function createSite(){
  const revision=adminViewRevision;
  const platform=user.role==='platform';
  const tenantData=platform?await api('/api/account/tenants'):{tenants:[]};
  if(revision!==adminViewRevision)return;
  const tenant=selectField('المستأجر المالك — للفعالية الجديدة',[['','اختر المستأجر'],...tenantData.tenants.filter(t=>t.state==='active').map(t=>[t.id,t.name])]);
  const options=platform?[['event','فعالية جديدة'],['agency','جهة مشاركة']]:[['agency','جهة مشاركة']];
  const kind=selectField('نوع المساحة',options,platform&&current.kind==='platform'?'event':'agency');
  const parents=selectField('المساحة الأعلى',[]);
  const title=field('الاسم','text','',{required:true});
  const slug=field('رمز الرابط بالإنجليزية','text','',{required:true,dir:'ltr',maxlength:71,
    pattern:'[a-z0-9][a-z0-9\\-]{1,70}',title:'استخدم حرفين أو أكثر من الأحرف الإنجليزية الصغيرة والأرقام والشرطة'});
  const example=h('p',{class:'muted small'},'مثال لرمز الرابط · ',h('bdi',{},'event-2027'));
  const hint=h('p',{class:'muted',role:'status'});
  const form=h('form',{class:'form-card'},kind.node,parents.node,tenant.node,title.node,slug.node,example,hint);
  const submit=h('button',{type:'submit',class:'btn'},'إنشاء');
  form.append(submit);
  function updateParents(){
    const event=kind.input.value==='event';
    const choices=allSites.filter(s=>s.kind===(event?'platform':'event')&&!s.admission_only&&(platform||s.id===user.scope_id));
    parents.input.replaceChildren(...choices.map(s=>new Option(s.title,s.id)));
    const preferred=current.kind==='agency'?current.event_id:current.id;
    if(choices.some(s=>s.id===preferred))parents.input.value=preferred;
    tenant.node.hidden=tenant.input.disabled=!event;
    submit.disabled=!choices.length;
    hint.textContent=choices.length?'تبدأ الصفحة الجديدة كمسودة. راجعها قبل النشر.':'لا توجد مساحة أعلى متاحة لهذا النوع.';
  }
  kind.input.addEventListener('change',updateParents);
  updateParents();
  const d=modal('إنشاء مساحة وصفحة',form);
  form.addEventListener('submit',async e=>{
    e.preventDefault();
    if(submit.disabled||!parents.input.value)return;
    submit.disabled=true;
    form.inert=true;
    try{
      const x=await api('/api/admin/sites',{kind:kind.input.value,parent_id:parents.input.value,title:title.input.value.trim(),
        slug:slug.input.value.trim(),...(!tenant.input.disabled&&tenant.input.value?{tenant_id:tenant.input.value}:{})});
      d.close();
      tab=kind.input.value==='event'?'setup':'overview';
      await loadSites(x.id);
    }catch(error){if(d.open)hint.textContent=msg(error);else toast(msg(error),true);}
    finally{form.inert=false;submit.disabled=false;}
  });
}
function forcePasswordChange(){
  root.replaceChildren();
  const old=field('كلمة المرور المؤقتة الحالية','password','',{required:true,maxlength:256,autocomplete:'current-password'}),pair=passwordPair();
  const submit=h('button',{type:'submit',class:'btn'},'تغيير كلمة المرور والمتابعة'),status=h('p',{role:'status','aria-live':'polite'});
  const form=h('form',{class:'login-form force-password'},h('span',{class:'eyebrow'},'حماية الحساب'),h('h2',{},'غيّر كلمة المرور المؤقتة'),h('p',{class:'muted'},'لن تفتح لوحة الإدارة قبل تعيين كلمة مرور خاصة بك. بعد التغيير سجّل الدخول بالكلمة الجديدة.'),old.node,pair.node,status,submit,button('تسجيل الخروج',async()=>{if(!canLeaveEditor())return;await api('/api/auth/logout',{});activeEditor?.detach();setCSRF('');location.href='/admin';},'text-btn'),button('إنهاء جميع الجلسات الآن',async()=>{if(!confirm('إنهاء جميع الجلسات الحالية لكل الأجهزة؟'))return;await api('/api/auth/sessions/revoke-all',{});setCSRF('');location.href='/admin';},'btn secondary'));
  let busy=false;
  form.addEventListener('submit',async ev=>{
    ev.preventDefault();if(busy||!form.reportValidity())return;busy=true;submit.disabled=true;
    try{validatePasswords(pair,old.input.value);await api('/api/auth/password',{current:old.input.value,password:pair.password.input.value,confirmation:pair.confirmation.input.value});setCSRF('');toast('تم تغيير كلمة المرور. سجّل الدخول بالكلمة الجديدة.');location.href='/admin';}
    catch(e){status.textContent=msg(e);}finally{busy=false;submit.disabled=false;}
  });
  root.append(h('main',{class:'login-main password-change-screen'},form));
}
function loginPage(){
  root.replaceChildren(h('div',{class:'login-layout'},h('div',{class:'login-art'},brand(),h('div',{},h('h1',{},'مساحة إدارة الفعاليات'),h('p',{},'تابع الحضور، نظّم المحتوى واطّلع على نتائج تفاعل الجمهور.'))),h('main',{class:'login-main'})));
  const host=document.querySelector('.login-main'),email=field('رقم الهاتف','tel','',{autocomplete:'username',inputmode:'tel',required:true,maxlength:200,dir:'ltr',placeholder:'777 123 456'}),password=field('كلمة المرور','password','',{autocomplete:'current-password',required:true,maxlength:256});
  const submit=h('button',{type:'submit',class:'btn'},'تسجيل الدخول'),status=h('p',{role:'status','aria-live':'polite'});
  const legacy=button('استخدام البريد للحسابات القديمة',()=>{const emailMode=email.input.type!=='email';email.input.type=emailMode?'email':'tel';email.input.inputMode=emailMode?'email':'tel';email.input.placeholder=emailMode?'name@example.com':'777 123 456';const labelText=emailMode?'البريد الإلكتروني':'رقم الهاتف';email.node.querySelector('span').textContent=labelText;email.input.setAttribute('aria-label',labelText);legacy.textContent=emailMode?'استخدام رقم الهاتف':'استخدام البريد للحسابات القديمة';email.input.focus();},'text-btn');
  const reveal=button(icon('eye',20),()=>{
    const show=password.input.type==='password';
    password.input.type=show?'text':'password';
    reveal.setAttribute('aria-label',show?'إخفاء كلمة المرور':'إظهار كلمة المرور');
    reveal.title=reveal.getAttribute('aria-label');
  },'reveal-password');
  reveal.title='إظهار كلمة المرور';
  reveal.setAttribute('aria-label',reveal.title);
  const form=h('form',{class:'login-form'},
    h('h2',{},'تسجيل الدخول'),
    h('p',{class:'muted'},'مرحبًا بعودتك إلى إيفنتنا'),
    h('div',{class:'login-identifier'},email.node,legacy),
    h('div',{class:'login-password'},password.node,reveal),
    button('نسيت كلمة المرور',openRecovery,'text-btn'),status,submit,
    h('div',{class:'login-register'},'جديد في إيفنتنا؟ ',h('a',{href:'/account/signup'},'إنشاء حساب برقم الهاتف')),
    h('div',{class:'login-links'},h('a',{href:'/'},'الاستمرار كضيف'),h('a',{href:'/start#account'},'طلب صلاحيات جهة')));
  form.addEventListener('input',()=>{if(!busy)status.textContent='';});
  let busy=false;
  form.addEventListener('submit',async ev=>{
    ev.preventDefault();if(busy||!form.reportValidity())return;busy=true;submit.disabled=true;status.textContent='جارٍ تسجيل الدخول…';
    try{const x=await api('/api/auth/login',{...(email.input.value.includes('@')?{email:email.input.value.trim()}:{phone:email.input.value.trim()}),password:password.input.value});user=x.user;setCSRF(x.csrf,x.idle_timeout_seconds);password.input.value='';if(user.must_change_password)return forcePasswordChange();try{const certificates=await api("/api/self-certificates/access");user.self_certificates=certificates.can_manage||certificates.has_history;}catch{user.self_certificates=false;}if(user.role==='attendee'&&!user.management_access){location.href='/account';return;}try{await loadSites();}catch(e){if(user.self_certificates&&e.status===403){location.href='/certificates';return;}throw e;}}
    catch(e){status.textContent=msg(e);}finally{busy=false;submit.disabled=false;}
  });
  host.append(form);
}
