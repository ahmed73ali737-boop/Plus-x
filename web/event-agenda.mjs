/** A visitor's itinerary is a list of public record codes on this device, never a reservation. */
import {button, download, field, h, selectField} from './ui.mjs';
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
    const entry = {
      id: JSON.stringify([location.origin,event.id,record.code]),
      title: record.title, start: record.start, end: record.end,
      description: record.body, location: event.config.location,
      url: location.origin + '/e/' + encodeURIComponent(event.slug),
    };
    const timed = canAddToCalendar(entry);
    return {
      code: record.code, tag: record.tag, entry, timed,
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

export function renderAgenda(host, {event, records, shared, matchesSearch, isStale}) {
  const sessions = sessionsFor(event,records);
  const codes = new Set(sessions.map(item => item.code));
  const storageKey = 'eventna:agenda:v1:'+event.id;
  const days = new Map();
  for (const s of sessions) {
    if (!days.has(s.day)) days.set(s.day, s.timed ? dayLabel.format(s.start) : 'دون موعد محدد');
  }
  const view = (!shared && views.get(storageKey)) || {query:'',day:'',mine:false,saved:new Set(),temporary:false};
  if (!shared) views.set(storageKey,view);
  if (!days.has(view.day)) view.day='';
  function readSaved(){
    if (shared || view.temporary) return;
    try {
      const stored = JSON.parse(localStorage.getItem(storageKey) || '[]');
      view.saved = new Set(Array.isArray(stored) ? stored.filter(code => codes.has(code)) : []);
    } catch {view.temporary=true;}
  }
  readSaved();
  function reconcile(){
    if (!host.isConnected) return;
    readSaved();draw();
  }
  const all = button('كل الجلسات',()=>selectView(false),'agenda-choice');
  const mine = button('جدولي',()=>selectView(true),'agenda-choice');
  const status = h('p',{class:'agenda-status',role:'status','aria-live':'polite','aria-atomic':'true'});
  const notice = h('div',{class:'agenda-notice'},
    h('span',{},'راجع المواعيد المتداخلة قبل التنزيل.'),
    button('مراجعة التعارضات',()=>{
      view.query=search.input.value='';view.day=day.input.value='';
      selectView(true);
      list.querySelector('.agenda-alert')?.closest('article')?.querySelector('button')?.focus();
    },'text-btn'));
  const reminder = selectField('تذكير في ملف التقويم',[
    ['0','دون تذكير'],['10','قبل 10 دقائق'],['15','قبل 15 دقيقة'],['30','قبل 30 دقيقة'],['60','قبل ساعة']
  ],'0');
  const feedback = h('p',{role:'status',class:'agenda-feedback'});
  const list = h('div',{class:'agenda-list'});
  const search = field('البحث في الجلسات','search',view.query,{maxlength:120,placeholder:'عنوان الجلسة أو موضوعها',autocomplete:'off'});
  const day = selectField('يوم الجلسة',[['','كل الأيام'],...days],view.day);
  const reset = button('مسح الفلاتر',()=>{
    view.query=search.input.value='';view.day=day.input.value='';
    draw();search.input.focus();
  },'text-btn');
  const exportSaved = button('تنزيل جدولي للتقويم',()=>{
    readSaved();
    const entries = sessions.filter(s=>view.saved.has(s.code)&&s.timed).map(s=>s.entry);
    if (!entries.length) {draw();return;}
    saveFile(entries);
  });
  const details = h('p',{class:'muted agenda-details'});
  const timezone = new Intl.DateTimeFormat().resolvedOptions().timeZone;
  host.replaceChildren(
    h('div',{class:'agenda-head'},
      h('div',{},h('h2',{},event.config.title),h('p',{},icon('calendar',18),'بتوقيت جهازك ',h('bdi',{dir:'ltr'},timezone))),
      shared?null:h('div',{class:'agenda-views',role:'group','aria-label':'عرض البرنامج'},all,mine)),
    h('div',{class:'agenda-tools',role:'search','aria-label':'تصفية البرنامج'},search.node,day.node,shared?null:reminder.node,reset),
    h('div',{class:'agenda-summary'},status,shared?null:exportSaved),
    details,notice,feedback,list);
  function saveFile(entries){
    if (isStale()) {feedback.textContent='تغيّر البرنامج. أعد تحميل الصفحة قبل التصدير.';return;}
    download('eventna-agenda.ics',calendarText(entries,new Date(),Number(reminder.input.value)),'text/calendar;charset=utf-8');
    feedback.textContent='بدأ تنزيل ملف التقويم. افتحه لإضافة المواعيد. الملف لا يتحدّث تلقائيًا.'+
      (reminder.input.value!=='0'?' يعتمد ظهور التنبيه على إعدادات تطبيق التقويم.':'');
  }
  function selectView(mineOnly){
    view.mine=mineOnly;readSaved();draw();
  }
  function toggle(session,index){
    readSaved();
    const remove=view.saved.has(session.code);
    if (remove) view.saved.delete(session.code);
    else view.saved.add(session.code);
    if (!view.temporary) {
      try {
        if (view.saved.size) localStorage.setItem(storageKey,JSON.stringify([...view.saved]));
        else localStorage.removeItem(storageKey);
      } catch {view.temporary=true;}
    }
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
        entry.description?h('p',{class:'muted'},entry.description):null,
        conflict?h('strong',{class:'agenda-alert'},'يتداخل الموعد مع جلسة أخرى في جدولك'):null),
      shared?null:h('div',{class:'agenda-actions'},choose,session.timed?single:null));
  }
  function draw(){
    feedback.textContent='';
    const saved=sessions.filter(s=>view.saved.has(s.code));
    const collisions=overlaps(saved);
    const timed=saved.filter(s=>s.timed);
    const matches=sessions.filter(s=>(!view.mine||view.saved.has(s.code))&&(!view.day||view.day===s.day)
      &&matchesSearch([s.entry.title,s.entry.description,s.tag].join(' '),view.query));
    all.setAttribute('aria-pressed',String(!view.mine));
    mine.setAttribute('aria-pressed',String(view.mine));
    mine.textContent='جدولي ('+saved.length+')';
    reset.hidden=!view.query&&!view.day;
    exportSaved.hidden=!timed.length;
    status.textContent='عرض '+matches.length+' من '+(view.mine?saved.length:sessions.length)
      +(collisions.size?' · عدد الجلسات المتداخلة '+collisions.size:'');
    notice.hidden=!collisions.size;
    details.textContent=shared?'البرنامج للعرض فقط في هذا الوضع.':
      (view.temporary?'تعذّر الحفظ على الجهاز. التغييرات مؤقتة حتى إعادة تحميل الصفحة.':'جدولك محفوظ في هذا المتصفح فقط. اختيار الجلسة لا يحجز مقعدًا.')+
      (saved.length?' يشمل التنزيل كل اختياراتك المؤرخة ('+timed.length+') حتى المخفية بالفلاتر.':'');
    list.replaceChildren();
    if (!matches.length) {
      const empty=view.mine&&!saved.length;
      list.append(h('div',{class:'agenda-empty'},h('p',{},empty?'جدولك فارغ. اختر جلساتك من البرنامج.':'لا توجد جلسات مطابقة. غيّر اليوم أو البحث.'),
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
    const onChange = event=>{if (event.key===null||event.key===storageKey) reconcile();};
    window.addEventListener('storage',onChange);
    host.addEventListener('agenda-close',()=>window.removeEventListener('storage',onChange),{once:true});
  }
  draw();
}
