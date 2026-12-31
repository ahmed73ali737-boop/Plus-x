/** A visitor's itinerary contains public session codes and times on this device, never a reservation. */
import {button, download, field, h, modal, selectField, sessionResourceKey} from './ui.mjs';
import {readSchedule, scheduleChanges, updateSlot, writeSchedule, exportChoices, reviewChoices, transferLimit, linkChoices} from './agenda-state.mjs';
import {icon} from './icons.mjs';
import {protectAgenda, protectedCopy, protectedFileLimit, requirePassphrase} from './agenda-privacy.mjs';
import {itemLink} from './catalog.mjs';
import {calendarText, canAddToCalendar} from './event-calendar.mjs';

const dayLabel = new Intl.DateTimeFormat('ar-YE', {weekday:'long', day:'numeric', month:'long', year:'numeric'});
const hourLabel = new Intl.DateTimeFormat('ar-YE', {hour:'numeric',minute:'2-digit'});
const localDay = instant => {
  const date = new Date(instant);
  return [date.getFullYear(), date.getMonth()+1, date.getDate()].join('-');
};
const views = new Map();

function sessionsFor(event, records) {
  return records.map(record => {
    const room=record.room||'',speakers=record.speakers||[];
    const people=speakers.length?'المتحدثون · '+speakers.join('، '):'';
    const entry = {
      id: JSON.stringify([location.origin,event.id,record.code]), sequence:event.version,
      title: record.title, start: record.start, end: record.end,
      description: [people,record.body].filter(Boolean).join('\n'),
      location: [...new Set([room,event.config.location].filter(Boolean))].join(' · '),
      url: location.origin + '/e/' + encodeURIComponent(event.slug),
    };
    const timed = canAddToCalendar(entry);
    return {
      code: record.code, tag: record.tag, entry, timed, room, speakers, body:record.body,
      resourceRevision: record.resource_revision, roomKey:sessionResourceKey(room),
      speakerKeys:speakers.map(sessionResourceKey),
      start: timed ? Date.parse(entry.start) : Infinity,
      end: timed && entry.end ? Date.parse(entry.end) : null,
      day: timed ? localDay(entry.start) : 'pending',
    };
  }).sort((a,b) => a.start - b.start);
}

// Entries are sorted. The furthest ending interval detects nested overlaps as well.
function overlaps(entries) {
  const codes = new Set();
  let latest;
  for (const current of entries) {
    if (current.end===null) continue;
    if (latest && current.start < latest.end) {
      codes.add(latest.code);
      codes.add(current.code);
    }
    if (!latest || current.end > latest.end) latest = current;
  }
  return codes;
}

function clock(session) {
  if (!session.timed) return h('span',{class:'muted'},'الموعد غير متاح');
  const from = h('time',{datetime:session.entry.start},hourLabel.format(session.start));
  if (session.end===null) return from;
  const nextDay = session.day !== localDay(session.end);
  return [from,h('time',{datetime:session.entry.end},
    'حتى '+hourLabel.format(session.end)+(nextDay?' · '+dayLabel.format(session.end):''))];
}

export function renderAgenda(host, {event, records, shared, offline, matchesSearch, isStale}) {
  const sessions = sessionsFor(event,records);
  const byCode = new Map(sessions.map(s => [s.code,s]));
  const storageKey = 'eventna:agenda:v2:'+event.id;
  const legacyKey = 'eventna:agenda:v1:'+event.id;
  const revision = Number(event.version)||0;
  const days = new Map();
  for (const s of sessions) {
    if (!days.has(s.day)) days.set(s.day, s.timed ? dayLabel.format(s.start) : 'دون موعد محدد');
  }
  const view = (!shared && views.get(storageKey)) || {query:'',day:'',mine:false,saved:new Map(),temporary:false,newer:false};
  if (!shared) views.set(storageKey,view);
  if (!days.has(view.day)) view.day='';
  function persist(){
    if (shared || view.temporary || view.newer) return;
    try {
      // Remove the old key only after the new format has been stored successfully.
      if (view.saved.size) localStorage.setItem(storageKey,writeSchedule(revision,view.saved));
      localStorage.removeItem(legacyKey);
      if (!view.saved.size) localStorage.removeItem(storageKey);
    } catch {view.temporary=true;}
  }
  function readSaved(){
    if (shared || view.temporary) return;
    try {
      const stored = readSchedule(localStorage.getItem(storageKey)??localStorage.getItem(legacyKey),byCode);
      view.newer ||= stored.revision>revision;
      view.saved=stored.saved;
      // Do not let stale offline copies advance the baseline or drop missing records.
      if (!offline && !view.newer && !isStale() && (stored.legacy || (view.saved.size && revision>stored.revision))) persist();
    } catch {view.temporary=true;}
  }
  readSaved();
  function reconcile(){
    if (!host.isConnected) return;
    readSaved();draw();
  }
  function canEdit(){
    readSaved();
    if (view.newer || isStale()) {
      draw();
      feedback.textContent='تغيّر البرنامج. حدّث الصفحة قبل المتابعة.';
      return false;
    }
    return true;
  }
  function resourceFilter(label,any,key,values){
    const options=new Map();
    for(const value of values)if(value)options.set(sessionResourceKey(value),value);
    if(!options.has(view[key]))view[key]='';
    const control=selectField(label,[['',any],...[...options].sort((a,b)=>a[1].localeCompare(b[1],'ar'))],view[key]);
    control.input.addEventListener('change',()=>{view[key]=control.input.value;draw();});
    control.node.hidden=!options.size;
    return control;
  }
  const room=resourceFilter('القاعة','كل القاعات','room',sessions.map(s=>s.room));
  const speaker=resourceFilter('المتحدث','كل المتحدثين','speaker',sessions.flatMap(s=>s.speakers));
  function clearFilters(){
    view.query=search.input.value='';view.day=day.input.value='';
    view.room=room.input.value='';view.speaker=speaker.input.value='';
  }
  const all = button('كل الجلسات',()=>selectView(false),'agenda-choice');
  const mine = button('جدولي',()=>selectView(true),'agenda-choice');
  const status = h('p',{class:'agenda-status',role:'status','aria-live':'polite','aria-atomic':'true'});
  const notice = h('div',{class:'agenda-notice'},
    h('span',{},'راجع المواعيد المتداخلة قبل التنزيل.'),
    button('مراجعة التعارضات',()=>{
      clearFilters();
      selectView(true);
      list.querySelector('.agenda-alert')?.closest('article')?.querySelector('button')?.focus();
    },'text-btn'));
  const reminder = selectField('تذكير في ملف التقويم',[
    ['0','دون تذكير'],['10','قبل 10 دقائق'],['15','قبل 15 دقيقة'],['30','قبل 30 دقيقة'],['60','قبل ساعة']
  ],'0');
  const feedback = h('p',{role:'status','aria-atomic':'true',class:'agenda-feedback'});
  const list = h('div',{class:'agenda-list'});
  const search = field('البحث في الجلسات','search',view.query,{maxlength:120,placeholder:'عنوان أو قاعة أو متحدث',autocomplete:'off'});
  const day = selectField('يوم الجلسة',[['','كل الأيام'],...days],view.day);
  const reset = button('مسح الفلاتر',()=>{
    clearFilters();
    draw();search.input.focus();
  },'text-btn');
  const exportSaved = button('تنزيل جدولي للتقويم',()=>{
    readSaved();
    const entries = sessions.filter(s=>view.saved.has(s.code)&&s.timed).map(s=>s.entry);
    if (!entries.length) {draw();return;}
    saveFile(entries);
  });
  const transfer=button('نقل جدولي',openTransfer,'btn secondary');
  transfer.setAttribute('aria-haspopup','dialog');
  const updates=h('section',{class:'agenda-updates','aria-label':'تغييرات جدولي'});
  const subscribe=event.schedule_feed&&!shared&&!offline?button('اشتراك التقويم',()=>{
    if(isStale()){feedback.textContent='حدّث البرنامج قبل الاشتراك.';return;}
    const url=new URL('/api/public/site/'+encodeURIComponent(event.slug)+'/schedule.ics',location.origin).href;
    const link=field('رابط تقويم الفعالية','url',url,{dir:'ltr',readonly:true});
    const result=h('p',{role:'status'});
    const copy=button('نسخ رابط الاشتراك',async()=>{
      try{await navigator.clipboard.writeText(url);result.textContent='نُسخ رابط التقويم العام.';}
      catch{link.input.focus();link.input.select();result.textContent='الرابط محدّد. استخدم أمر النسخ في جهازك.';}
    });
    modal('الاشتراك في برنامج الفعالية',h('div',{class:'agenda-transfer'},
      h('p',{},'انسخ الرابط وأضفه في تطبيق التقويم عبر الاشتراك بعنوان URL. سيعرض جميع الجلسات العامة ذات المواعيد، بما فيها الجلسات خارج جدولك.'),
      h('p',{class:'muted'},'يتحقق تطبيق التقويم من التغييرات حسب إعداداته. لا تُرسل اختياراتك أو بيانات بطاقتك.'),
      link.node,copy,result));
  },'text-btn'):null;
  const refresh=button('تحديث البرنامج',()=>location.reload(),'text-btn');
  const print=button('طباعة جدولي',printSchedule,'btn secondary');
  const clear=button('مسح جدولي',clearSchedule,'text-btn');
  const controls=h('div',{class:'agenda-outputs'},print,clear);
  let channel=null, connection=0;
  const syncState=h('span',{role:'status'});
  const stopSync=button('إيقاف المزامنة',()=>disconnect(),'text-btn');
  const syncPanel=h('div',{class:'agenda-sync-panel',hidden:true},syncState,stopSync);
  function disconnect(message='توقفت المزامنة على هذا الجهاز. تبقى الملفات في المجلد.'){
    ++connection;
    channel?.stop();channel=null;
    syncPanel.hidden=true;
    feedback.textContent=message;
  }
  function syncOptions(dialog,info,security){
    if(offline||shared||!window.isSecureContext||typeof window.showDirectoryPicker!=='function'||!crypto.randomUUID)return null;
    if(channel)return h('p',{},'المزامنة نشطة. أوقفها من البرنامج قبل تغيير المجلد.');
    const enable=button('اختيار مجلد ومزامنة الجدول',async()=>{
      if(!canEdit()||view.temporary){info.textContent='يجب إتاحة حفظ الاختيارات على جهازك أولًا.';return;}
      if(!security.check())return;
      const id=++connection;
      const scope={origin:location.origin,event:event.id,revision};
      const valid=()=>id===connection&&host.isConnected&&!view.newer&&!view.temporary&&!isStale();
      try{
        const folder=await window.showDirectoryPicker({mode:'readwrite'});
        if(!valid()||!dialog.open||!security.check())return;
        const protection=await security.open();
        if(!valid()||!dialog.open)return;
        dialog.close();
        syncPanel.hidden=false;
        syncState.textContent='جارٍ ربط الجدول بالمجلد…';
        const live=await linkChoices(folder,scope,byCode,
          ()=>{readSaved();return new Set(view.saved.keys());},
          edits=>{
            if(!valid())return;
            for(const [code,added] of edits){
              if(added)updateSlot(view.saved,byCode.get(code));else view.saved.delete(code);
            }
            persist();draw();
          },valid,(error,count)=>{
            if(id!==connection)return;
            if(error){
              disconnect(error.message==='AGENDA_LOCKED'?'توقفت المزامنة. راجع عبارة الحماية وسلامة ملفات المجلد.':
                error.message==='AGENDA_LINK_EXPIRED'?'توقفت المزامنة. تحقّق من التخزين وحدّث البرنامج.':
                error.message==='AGENDA_NEWER_FILE'?'توقف الربط. حدّث البرنامج إلى أحدث نسخة.':
                'توقفت المزامنة. راجع أذونات المجلد وملفاته، أو اختر مجلدًا فارغًا خاصًا بك.');return;
            }
            if(count||!channel)syncState.textContent='المزامنة نشطة أثناء فتح البرنامج'+(protection?' · ملفات مشفّرة':' · ملفات غير مشفّرة')+(count?' · تغيّرت '+count+' من اختياراتك':'');
          },protection);
        if(valid()&&live)channel=live;
        else{live?.stop();if(id===connection)disconnect();}
      }catch(err){
        if(id!==connection)return;
        const note=err.name==='AbortError'?'أُلغي اختيار المجلد.':'تعذّر فتح المجلد. راجع إذن القراءة والكتابة.';
        info.textContent=note;if(!syncPanel.hidden)disconnect(note);
      }
    },'btn secondary');
    return h('details',{class:'schedule-extra agenda-link-folder'},h('summary',{},'مزامنة تلقائية عبر مجلد خاص'),
      h('p',{},'اختر مجلدًا خاصًا بالمزامنة يصل إليه جهازاك، ثم كرّر الخطوة على الجهاز الآخر. تُطبّق الإضافات والإزالات أثناء فتح البرنامج. عند الربط تسري اختيارات المجلد السابقة.'),
      h('p',{},'اختر طريقة الحماية نفسها على الجهازين. يستخدم التشفير مجلدًا منفصلًا. تبقى الملفات القديمة كما هي حتى بعد إيقاف المزامنة.'),enable);
  }
  const details = h('p',{class:'muted agenda-details'});
  const timezone = new Intl.DateTimeFormat().resolvedOptions().timeZone;
  host.replaceChildren(
    h('div',{class:'agenda-head'},
      h('div',{},h('h2',{},event.config.title),h('p',{},icon('calendar',18),'بتوقيت جهازك ',h('bdi',{dir:'ltr'},timezone)),h('div',{class:'agenda-link-actions'},refresh,subscribe)),
      shared?null:h('div',{class:'agenda-views',role:'group','aria-label':'عرض البرنامج'},all,mine)),
    h('div',{class:'agenda-tools',role:'search','aria-label':'تصفية البرنامج'},search.node,day.node,room.node,speaker.node,shared?null:reminder.node,reset),
    h('div',{class:'agenda-summary'},status,shared?null:[transfer,exportSaved]),
    shared?null:controls,shared?null:syncPanel,details,updates,notice,feedback,list);
  function period(start,end){
    if (start===null) return 'دون موعد محدد';
    const time = t => hourLabel.format(t).replace(/ /g,'\u00a0');
    const date = t => dayLabel.format(t)+'، '+time(t);
    return date(start)+(end===null?'':' حتى '+(localDay(start)===localDay(end)?time(end):date(end)));
  }
  function showChanges(){
    updates.replaceChildren();updates.hidden=true;
    if (shared) return;
    if (view.newer || isStale()){
      updates.hidden=false;
      updates.append(h('strong',{},'هناك نسخة أحدث من البرنامج. اتصل بالإنترنت وحدّث الصفحة قبل تعديل جدولك.'));
      return;
    }
    if (offline) return;
    const {changes,removed}=scheduleChanges(view.saved,byCode);
    if (!changes.length && !removed) return;
    updates.hidden=false;
    const snapshot=writeSchedule(revision,view.saved);
    const confirm=button('اطّلعت على التغييرات',()=>{
      if (!canEdit()) return;
      if (writeSchedule(revision,view.saved)!==snapshot) {draw();return;}
      for (const code of view.saved.keys()) {
        const session=byCode.get(code);
        if (session) updateSlot(view.saved,session);
        else view.saved.delete(code);
      }
      persist();draw();mine.focus();
      feedback.textContent='رُوجعت المواعيد الحالية. راجع أي نسخة مستوردة في تطبيق التقويم.';
    },'btn secondary');
    updates.append(h('h3',{},'تغييرات جدولي'),
      h('p',{},'يعرض جدولك المواعيد الحالية. راجع التقويم إذا سبق أن استوردت نسخة منه.'),
      ...changes.map(({session,start,end,resourcesChanged})=>h('article',{},
        h('strong',{},session.entry.title),
        resourcesChanged?h('p',{},'تغيّرت القاعة أو قائمة المتحدثين. '+([session.room,...session.speakers].filter(Boolean).join(' · ')||'لم يعد هناك تخصيص معلن.')):null,
        start!==(session.timed?session.start:null)||end!==session.end?h('p',{},'سابقًا · '+period(start,end)):null,
        h('p',{},'الآن · '+period(session.timed?session.start:null,session.end)))),
      ...(removed?[h('p',{},'جلسات لم تعد متاحة في البرنامج · '+removed+'. أُبعدت من الطباعة والتنزيل.')]:[]),confirm);
  }
  function openTransfer(){
    if (shared || !canEdit()) return;
    const scope={origin:location.origin,event:event.id,revision};
    const file=field('ملف الاختيارات من الجهاز الآخر','file','',{accept:'.json,application/json'});
    const info=h('p',{role:'status','aria-atomic':'true'});
    const error=h('p',{role:'alert',id:'agenda-file-error'});
    const review=h('div',{class:'agenda-review'});
    const cancel=button('رجوع',()=>dialog.close(),'btn secondary');
    const merge=button('إضافة الجلسات المحددة',apply,'btn');
    merge.hidden=true;
    const method=selectField('حماية النقل والمزامنة',[
      ['plain','ملف عادي · دون تشفير'],['protected','تشفير بعبارة حماية']
    ],view.protectedMode?'protected':'plain');
    const password=field('عبارة الحماية','password','',{maxlength:256,autocomplete:'off',spellcheck:'false',
      placeholder:'استخدم 12 حرفًا على الأقل', 'aria-describedby':'agenda-pass-help'});
    const passHelp=h('p',{id:'agenda-pass-help'},'استخدم عبارة فريدة على الجهازين. لا نحفظها ولا يمكننا استعادتها. يظل جدول المتصفح وملف التقويم خارج التشفير.');
    const retry=button('فتح الملف المشفّر',()=>readFile(),'btn');
    retry.hidden=true;
    const privacy=h('div',{class:'agenda-privacy'},method.node,password.node,passHelp,error,retry);
    const selectedFile=h('bdi',{class:'agenda-filename',dir:'auto'});
    file.node.classList.add('agenda-file-picker');
    file.node.append(h('span',{class:'agenda-file-action','aria-hidden':'true'},'اختيار ملف من الجهاز'),selectedFile);
    function passwordError(message){
      error.textContent=message;
      password.input.setAttribute('aria-invalid','true');
      password.input.setAttribute('aria-errormessage',error.id);
      password.input.focus();
    }
    const security={
      enabled:()=>method.input.value==='protected',
      check(){
        error.textContent='';
        if(!security.enabled())return true;
        try{requirePassphrase(password.input.value);return true;}
        catch(e){
          passwordError(e.message==='AGENDA_CRYPTO_UNAVAILABLE'?'يتطلب التشفير متصفحًا يدعم اتصالًا آمنًا.':'أدخل عبارة حماية من 12 حرفًا على الأقل دون احتساب الفراغات الطرفية.');
          return false;
        }
      },
      open:()=>security.enabled()?protectAgenda(scope,password.input.value):null
    };
    const save=button('تنزيل ملف الاختيارات',async()=>{
      if (!ready()||!security.check()) return;
      if (!sessions.some(s=>view.saved.has(s.code))) {
        error.textContent='جدولك فارغ. اختر جلسة قبل تنزيل الملف.';return;
      }
      const current=++generation;
      forgetFile();resetReview();save.disabled=true;
      const state=writeSchedule(revision,view.saved);
      try{
        const raw=exportChoices(scope,view.saved,byCode);
        const protection=await security.open();
        const content=protection?await protection.seal(raw,'transfer'):raw;
        if(current!==generation||!ready())return;
        if(state!==writeSchedule(revision,view.saved)){
          error.textContent='تغيّر الجدول أثناء التجهيز. نزّل نسخة جديدة.';return;
        }
        download(protection?'eventna-protected.json':'eventna-selections.json',content,'application/json;charset=utf-8');
        info.textContent=protection?'بدأ تنزيل الملف المشفّر. استخدم العبارة ذاتها على جهازك الآخر.':
          'بدأ التنزيل. افتح «نقل جدولي» في الفعالية نفسها على جهازك الآخر واختر الملف.';
      }catch{
        if(current===generation&&dialog.open)error.textContent='تعذّر تجهيز الملف. راجع إعدادات الحماية وحاول من جديد.';
      }finally{save.disabled=false;}
    },'btn secondary');
    save.hidden=!sessions.some(s=>view.saved.has(s.code));
    const hint=h('p',{});
    const help=h('div',{class:'agenda-file-help',id:'agenda-file-help'},h('strong',{},event.config.title),hint,save);
    function describePrivacy(){
      const enabled=security.enabled();
      view.protectedMode=enabled;
      password.node.hidden=passHelp.hidden=!enabled;
      if(!enabled)password.input.value='';
      hint.textContent=enabled?'تُشفّر رموز الجلسات قبل تنزيل الملف أو كتابته في المجلد.':
        'الملف العادي يكشف معرّفات الفعالية والجلسات لمن يقرأه. اختر التشفير عند النقل عبر مجلد مشترك.';
    }
    describePrivacy();
    file.input.setAttribute('aria-describedby',help.id);
    const dialog=modal('نقل جدولي',h('div',{class:'agenda-transfer'},privacy,help,file.node,
      h('p',{class:'muted'},'راجع الإضافات قبل الدمج. تبقى اختياراتك الحالية كما هي. تُعرض المواعيد بتوقيت جهازك.'),
      offline?h('p',{},'تستخدم نسخة دون اتصال. راجع المواعيد بعد عودة الاتصال.'):null,
      info,review,h('div',{class:'agenda-merge'},merge,cancel)));
    const sync=syncOptions(dialog,info,security);
    if(sync)help.after(sync);
    dialog.querySelector('header button').setAttribute('aria-label','إغلاق نافذة نقل جدولي');
    const close=()=>dialog.close();
    host.addEventListener('agenda-close',close,{once:true});
    dialog.addEventListener('close',()=>host.removeEventListener('agenda-close',close),{once:true});
    let snapshot, selected, generation=0;
    function forgetFile(){
      file.input.value='';selectedFile.textContent='';retry.hidden=true;
    }
    method.input.addEventListener('change',()=>{
      ++generation;forgetFile();resetReview();describePrivacy();
    });
    password.input.addEventListener('input',()=>{
      ++generation;resetReview();
      retry.hidden=!file.input.files.length;
    });
    password.input.addEventListener('keydown',event=>{
      if(event.key==='Enter'&&!retry.hidden){event.preventDefault();retry.click();}
    });
    dialog.addEventListener('close',()=>{++generation;forgetFile();password.input.value='';},{once:true});
    function ready(){
      if (!dialog.open || !host.isConnected) return false;
      if (canEdit()) return true;
      close();return false;
    }
    function resetReview(){
      password.input.removeAttribute('aria-invalid');
      password.input.removeAttribute('aria-errormessage');
      review.replaceChildren();merge.hidden=true;
      info.textContent=error.textContent='';
      snapshot=null;selected=null;
    }
    function show(raw){
      if (!ready()) return;
      const {additions,existing,missing,older}=reviewChoices(raw,scope,view.saved,byCode);
      snapshot=writeSchedule(revision,view.saved);
      const summary='محفوظة مسبقًا '+existing+' · غير متاحة '+missing+'.';
      const version=older?' الملف من إصدار سابق. نعتمد البرنامج الحالي.':'';
      if (!additions.length) {
        info.textContent='لا توجد جلسات جديدة لإضافتها. '+summary+version;return;
      }
      selected=new Set(additions.map(s=>s.code));
      const choices=additions.map(s=>{
        const input=h('input',{type:'checkbox',checked:true});
        input.addEventListener('change',()=>{
          if (input.checked) selected.add(s.code);else selected.delete(s.code);
          updateCount();
        });
        return h('label',{class:'agenda-select-row'},input,
          h('span',{},s.entry.title,h('small',{},period(s.timed?s.start:null,s.end),s.room?' · '+s.room:'')));
      });
      function updateCount(){
        const combined=sessions.filter(s=>view.saved.has(s.code)||selected.has(s.code));
        const conflict=overlaps(combined);
        const clashes=[...selected].filter(code=>conflict.has(code)).length;
        info.textContent='لإضافتها '+selected.size+' من '+additions.length+' · '+summary+version+
          (clashes?' انتبه إلى تداخل المواعيد في '+clashes+' من الجلسات المحددة.':'');
        merge.disabled=!selected.size;
      }
      review.append(h('fieldset',{class:'agenda-choices'},h('legend',{},'اختر الجلسات لإضافتها'),
        h('div',{class:'agenda-reader'},choices)));
      merge.hidden=false;
      updateCount();
    }
    file.input.addEventListener('change',readFile);
    async function readFile(){
      const current=++generation;
      retry.hidden=true;
      resetReview();
      const source=file.input.files[0];
      selectedFile.textContent=source?.name||'';
      if (!source) return;
      try {
        if (source.size>protectedFileLimit) throw new Error('AGENDA_FILE_SIZE');
        info.textContent='جارٍ التحقق من الملف…';
        const bytes=await source.arrayBuffer();
        if (current!==generation || !dialog.open) return;
        const raw=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
        if (source.size>transferLimit && !raw.trimStart().startsWith('{'))throw new Error('AGENDA_FILE_SIZE');
        if(protectedCopy(raw)){
          if(!security.enabled()){
            method.input.value='protected';describePrivacy();
            info.textContent='ملف مشفّر. أدخل عبارة الحماية لفتح الاختيارات.';
            retry.hidden=false;password.input.focus();return;
          }
          if(!security.check()){info.textContent='';retry.hidden=false;return;}
          const protection=await security.open();
          const clear=await protection.open(raw,'transfer');
          if(current===generation&&dialog.open)show(clear);
        }else{
          if(security.enabled())throw new Error('AGENDA_PLAIN');
          show(raw);
        }
      } catch (e) {
        if (current!==generation || !dialog.open) return;
        resetReview();
        if(e.message==='AGENDA_LOCKED'){
          retry.hidden=false;
          passwordError('تعذّر فتح الملف. راجع عبارة الحماية والفعالية وسلامة الملف.');
          return;
        }
        forgetFile();
        const messages=new Map([
          ['AGENDA_WRONG_EVENT','ينتمي الملف إلى موقع أو فعالية أخرى. اختر ملف هذه الفعالية.'],
          ['AGENDA_NEWER_FILE','الملف من إصدار أحدث. حدّث البرنامج قبل استيراده.'],
          ['AGENDA_PLAIN','هذا ملف عادي. اختر النقل دون تشفير لقراءته.'],
          ['AGENDA_FILE_SIZE','حجم الملف يتجاوز الحد المسموح. الحد 160 كيلوبايت للملف العادي و224 للمشفّر.']
        ]);
        error.textContent=messages.get(e.message)||'تعذّرت قراءة ملف الاختيارات. اختر ملف JSON صادرًا من «نقل جدولي».';
      }
    }
    function apply(){
      if (!selected?.size || !ready()) return;
      if (writeSchedule(revision,view.saved)!==snapshot) {
        resetReview();forgetFile();
        error.textContent='تغيّر جدولك في تبويب آخر. اختر الملف مرة أخرى لمراجعة الإضافات.';
        file.input.focus();return;
      }
      for (const code of selected) updateSlot(view.saved,byCode.get(code));
      persist();channel?.sync();clearFilters();view.mine=true;
      close();draw();
      feedback.textContent='أُضيف إلى جدولك '+selected.size+' من الجلسات.'+
        (view.temporary?' تعذّر الحفظ على الجهاز. التغييرات مؤقتة.':'');
    }
  }
  function clearSchedule(){
    if (!canEdit()) return;
    const snapshot=writeSchedule(revision,view.saved);
    const cancel=button('رجوع',()=>dialog.close(),'btn secondary');
    const erase=button('تأكيد المسح',()=>{
      dialog.close();
      if (!canEdit()) return;
      if (snapshot!==writeSchedule(revision,view.saved)) {
        draw();feedback.textContent='تغيّر جدولك في تبويب آخر. راجعه قبل المسح.';return;
      }
      if(!syncPanel.hidden)disconnect();
      view.saved.clear();
      try {
        localStorage.removeItem(legacyKey);localStorage.removeItem(storageKey);
        view.temporary=false;
      } catch {view.temporary=true;}
      clearFilters();
      view.mine=false;draw();all.focus();
      feedback.textContent=view.temporary?'تعذّر تأكيد المسح من تخزين المتصفح.':'مُسح جدول هذه الفعالية من المتصفح.';
    },'btn');
    const dialog=modal('مسح جدولي؟',h('div',{class:'agenda-confirm'},
      h('p',{},'ستُحذف جميع اختيارات هذه الفعالية من المتصفح، بما فيها ما تخفيه الفلاتر. لن تتغير الدعوة أو المواعيد في تقويمك.'),
      !syncPanel.hidden?h('p',{},'سيوقف المسح المزامنة هنا دون حذف ملفات المجلد أو اختيارات الأجهزة الأخرى.'):null,
      h('div',{class:'actions'},cancel,erase)));
    cancel.focus();
  }
  function printSchedule(){
    if (!canEdit()) return;
    const chosen=sessions.filter(s=>view.saved.has(s.code));
    if (!chosen.length) {draw();return;}
    const collisions=overlaps(chosen);
    const paper=h('section',{class:'agenda-paper',dir:'rtl',lang:'ar'},
      h('header',{},h('div',{},'إيفنتنا · برنامج الزائر'),h('h1',{},event.config.title),
        h('h2',{},'جدولي · '+chosen.length)),
      h('p',{},'توقيت الجهاز · ',h('bdi',{dir:'ltr'},timezone),event.config.location?' · '+event.config.location:''),
      h('p',{},'للاطّلاع فقط. يتطلب الدخول بطاقة صالحة عند اشتراطها.'),
      offline?h('p',{},'نسخة محفوظة دون اتصال. تحقق من المواعيد عند عودة الاتصال.'):null,
      chosen.map(s=>h('article',{},h('h3',{},s.entry.title),
        h('p',{},period(s.timed?s.start:null,s.end)),
        s.room||s.speakers.length?h('p',{},[s.room,...s.speakers].filter(Boolean).join(' · ')):null,
        collisions.has(s.code)?h('strong',{},'موعد متداخل'):null)));
    // Some mobile browsers return from print() while the preview is still open.
    const cleanup=()=>{
      paper.remove();
      window.removeEventListener('afterprint',cleanup);
      host.removeEventListener('agenda-close',cleanup);
      host.removeEventListener('agenda-print',cleanup);
    };
    host.dispatchEvent(new Event('agenda-print'));
    window.addEventListener('afterprint',cleanup);
    host.addEventListener('agenda-close',cleanup);
    host.addEventListener('agenda-print',cleanup);
    document.body.append(paper);
    try {window.print();} catch (error) {cleanup();throw error;}
  }
  function saveFile(entries){
    if (!canEdit()) return;
    download('eventna-agenda.ics',calendarText(entries,new Date(),Number(reminder.input.value),event.config.title),'text/calendar;charset=utf-8');
    feedback.textContent='بدأ تنزيل ملف التقويم. افتحه لإضافة المواعيد. الملف لا يتحدّث تلقائيًا.'+
      (reminder.input.value!=='0'?' يعتمد ظهور التنبيه على إعدادات تطبيق التقويم.':'');
  }
  function selectView(mineOnly){
    view.mine=mineOnly;readSaved();draw();
  }
  function toggle(session,index){
    if (!canEdit()) return;
    const remove=view.saved.has(session.code);
    if (remove) view.saved.delete(session.code);
    else updateSlot(view.saved,session);
    persist();channel?.sync();
    draw();
    const toggles=list.querySelectorAll('.agenda-toggle');
    const next=toggles[Math.min(index,toggles.length-1)] || all;
    next.focus({preventScroll:true});
    feedback.textContent=(remove?'حُذفت من جدولي · ':'أُضيفت إلى جدولي · ')+session.entry.title;
  }
  function row(session,index,conflict){
    const {entry}=session;
    const saved=view.saved.has(session.code);
    const choose=button(saved?'إزالة من جدولي':'أضف إلى جدولي',()=>toggle(session,index),'btn secondary agenda-toggle');
    choose.prepend(icon(saved?'check':'plus',17));
    choose.setAttribute('aria-label',choose.textContent+' · '+entry.title);
    choose.setAttribute('aria-pressed',String(saved));
    const single=button('إضافة للتقويم',()=>saveFile([entry]),'text-btn agenda-calendar');
    single.setAttribute('aria-label','إضافة للتقويم · '+entry.title);
    return h('article',{class:'agenda-session'+(saved?' saved':'')},
      h('div',{class:'agenda-time'},clock(session)),
      h('div',{class:'agenda-copy'},h('h4',{},h('a',{href:itemLink(event.id,session.code)},entry.title)),
        session.tag?h('span',{class:'tag'},session.tag):null,
        session.room||session.speakers.length?h('div',{class:'agenda-people'},
          session.room?h('strong',{},session.room):null,
          session.speakers.length?h('span',{},session.speakers.join('، ')):null):null,
        session.body?h('p',{class:'muted'},session.body):null,
        conflict?h('strong',{class:'agenda-alert'},'يتداخل الموعد مع جلسة أخرى في جدولك'):null),
      shared||view.newer||isStale()?null:h('div',{class:'agenda-actions'},choose,session.timed?single:null));
  }
  function draw(){
    host.dispatchEvent(new Event('agenda-print'));
    feedback.textContent='';
    const saved=sessions.filter(s=>view.saved.has(s.code));
    const collisions=overlaps(saved);
    const timed=saved.filter(s=>s.timed);
    const matches=sessions.filter(s=>(!view.mine||view.saved.has(s.code))&&(!view.day||view.day===s.day)
      &&(!view.room||s.roomKey===view.room)&&(!view.speaker||s.speakerKeys.includes(view.speaker))
      &&matchesSearch([s.entry.title,s.body,s.tag,s.room,...s.speakers].join(' '),view.query));
    all.setAttribute('aria-pressed',String(!view.mine));
    mine.setAttribute('aria-pressed',String(view.mine));
    mine.textContent='جدولي ('+saved.length+')';
    reset.hidden=!view.query&&!view.day&&!view.room&&!view.speaker;
    const outdated=view.newer||isStale();
    transfer.hidden=outdated;
    exportSaved.hidden=!timed.length||outdated;
    print.hidden=!saved.length;
    controls.hidden=outdated||(!view.saved.size&&!view.temporary);
    showChanges();
    status.textContent='عرض '+matches.length+' من '+(view.mine?saved.length:sessions.length)
      +(collisions.size?' · عدد الجلسات المتداخلة '+collisions.size:'');
    notice.hidden=!collisions.size;
    details.textContent=shared?'البرنامج للعرض فقط في هذا الوضع.':
      (view.temporary?'تعذّر الحفظ على الجهاز. التغييرات مؤقتة حتى إعادة تحميل الصفحة.':'يحفظ المتصفح اختياراتك. اختيار الجلسة لا يحجز مقعدًا.')+
      (offline?' تستخدم نسخة محفوظة. حدّث البرنامج عند عودة الاتصال.':'')+
      (saved.length?' يشمل التنزيل كل اختياراتك المؤرخة ('+timed.length+') حتى المخفية بالفلاتر.':'');
    list.replaceChildren();
    if (!matches.length) {
      const empty=view.mine&&!saved.length;
      list.append(h('div',{class:'agenda-empty'},h('p',{},!sessions.length?'لا توجد جلسات متاحة حاليًا.':empty?'جدولك فارغ. اختر جلساتك من البرنامج.':'لا توجد جلسات مطابقة. غيّر اليوم أو البحث.'),
        empty?button('عرض كل الجلسات',()=>{selectView(false);all.focus();},'btn secondary'):null));
    }
    let current;
    matches.forEach((s,index)=>{
      if(current!==s.day){
        current=s.day;
        list.append(h('h3',{},days.get(current)));
      }
      list.append(row(s,index,collisions.has(s.code)));
    });
  }
  search.input.addEventListener('input',()=>{view.query=search.input.value;draw();});
  day.input.addEventListener('change',()=>{view.day=day.input.value;draw();});
  // Keep a second tab in sync, with cleanup delegated to the route owner.
  if (!shared) {
    const onChange = event=>{if (event.key===null||event.key===storageKey||event.key===legacyKey) reconcile();};
    window.addEventListener('storage',onChange);
    const leave=()=>{if(!syncPanel.hidden)disconnect();else ++connection;};
    window.addEventListener('pagehide',leave);
    host.addEventListener('agenda-close',()=>{
      window.removeEventListener('storage',onChange);
      window.removeEventListener('pagehide',leave);
      leave();
    },{once:true});
  }
  draw();
}
