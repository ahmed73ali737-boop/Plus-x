/** A visitor's itinerary contains public session codes and times on this device, never a reservation. */
import {button, download, field, h, modal, selectField, sessionResourceKey} from './ui.mjs';
import {readSchedule, scheduleChanges, updateSlot, writeSchedule} from './agenda-state.mjs';
import {icon} from './icons.mjs';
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
      id: JSON.stringify([location.origin,event.id,record.code]),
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
  const feedback = h('p',{role:'status',class:'agenda-feedback'});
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
  const updates=h('section',{class:'agenda-updates','aria-label':'تغييرات جدولي'});
  const refresh=button('تحديث البرنامج',()=>location.reload(),'text-btn');
  const print=button('طباعة جدولي',printSchedule,'btn secondary');
  const clear=button('مسح جدولي',clearSchedule,'text-btn');
  const controls=h('div',{class:'agenda-outputs'},print,clear);
  const details = h('p',{class:'muted agenda-details'});
  const timezone = new Intl.DateTimeFormat().resolvedOptions().timeZone;
  host.replaceChildren(
    h('div',{class:'agenda-head'},
      h('div',{},h('h2',{},event.config.title),h('p',{},icon('calendar',18),'بتوقيت جهازك ',h('bdi',{dir:'ltr'},timezone)),refresh),
      shared?null:h('div',{class:'agenda-views',role:'group','aria-label':'عرض البرنامج'},all,mine)),
    h('div',{class:'agenda-tools',role:'search','aria-label':'تصفية البرنامج'},search.node,day.node,room.node,speaker.node,shared?null:reminder.node,reset),
    h('div',{class:'agenda-summary'},status,shared?null:exportSaved),
    shared?null:controls,details,updates,notice,feedback,list);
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
    download('eventna-agenda.ics',calendarText(entries,new Date(),Number(reminder.input.value)),'text/calendar;charset=utf-8');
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
    persist();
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
    exportSaved.hidden=!timed.length||outdated;
    print.hidden=!saved.length;
    controls.hidden=outdated||(!view.saved.size&&!view.temporary);
    showChanges();
    status.textContent='عرض '+matches.length+' من '+(view.mine?saved.length:sessions.length)
      +(collisions.size?' · عدد الجلسات المتداخلة '+collisions.size:'');
    notice.hidden=!collisions.size;
    details.textContent=shared?'البرنامج للعرض فقط في هذا الوضع.':
      (view.temporary?'تعذّر الحفظ على الجهاز. التغييرات مؤقتة حتى إعادة تحميل الصفحة.':'جدولك محفوظ في هذا المتصفح فقط. اختيار الجلسة لا يحجز مقعدًا.')+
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
    host.addEventListener('agenda-close',()=>window.removeEventListener('storage',onChange),{once:true});
  }
  draw();
}
