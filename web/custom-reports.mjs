import {api,button,check,download as saveFile,field,h,modal,msg,selectField} from './ui.mjs';

const endpoint='/api/account/preferences';
const visible=node=>!node.closest('.metrics-private,[aria-hidden=true],[hidden]')&&node.getClientRects().length>0&&getComputedStyle(node).visibility!=='hidden';
const text=node=>node?.innerText?.replace(/\s+/g,' ').trim()||'';
const nodes=(root,selector)=>[...root.querySelectorAll(selector)].filter(visible);

// Read the current view only. Never serialize forms, hidden fields, links or HTML.
function sources(host,site,section){
  const result=[];
  for(const list of nodes(host,'.report-list')){
    const view=filteredLists.get(list);
    if(view)add('directory',view.title,view.labels,view.rows);
  }
  function add(id,label,headers,rows){
    if(rows.length)result.push({id,label,headers,rows});
  }
  const metrics=nodes(host,'.kpi').filter(card=>{
    const live=card.closest('.admission-live');
    return !live||(site?.permissions?.includes('guests.read')&&live.dataset.state==='current');
  });
  const metricRows=cards=>cards.map(card=>[text(card.querySelector('span,dt')),
    text(card.querySelector('strong,dd'))]).filter(([name])=>name);
  add('metrics','المؤشرات',['المؤشر','القيمة'],metricRows(metrics));
  add('attendance','الحضور والبوابات',['المؤشر','القيمة'],
    metricRows(metrics.filter(card=>card.closest('.admission-live'))));
  if(site?.can_manage!==false&&site?.draft){
    const config=site.draft;
    if(site.kind==='event'&&['overview','content'].includes(section)){
      add('sessions','جدول الجلسات',['الجلسة','القاعة','البداية','النهاية'],
        config.records.filter(r=>r.kind==='session'&&r.enabled)
          .sort((a,b)=>(Date.parse(a.start)||Infinity)-(Date.parse(b.start)||Infinity))
          .map(r=>[r.title,r.room||'غير محددة',r.start||'غير محددة',r.end||'غير محددة']));
    }
    if(section==='ratings')add('ratings','معايير التقييم المحفوظة',['المعيار','الرمز','الوزن'],
      (config.rating_criteria||[]).map(r=>[r.label,r.key,r.weight]));
    if(section==='identity')add('theme','الهوية المحفوظة',['العنوان','القالب','الخط','اللون الأساسي'],
      [[config.title,config.template,config.font,config.primary]]);
    const edits=host.querySelectorAll('.section-edit');
    if(['overview','sections','storyboard','preview'].includes(section))
      add('sections','أقسام المسودة المحفوظة',['القسم','الظهور','الترتيب','التخطيط','عدد العناصر'],
        config.sections.filter((_,i)=>!edits[i]?.hidden).map(s=>[s.title,s.enabled?'ظاهر':'مخفي',s.order,s.layout,s.preview_count]));
    const kinds={content:['participant','sponsor','session','place','service','media','contact','news'],polls:['poll'],ads:['ad','offer'],facts:['fact'],questions:['question']};
    if(kinds[section])add('records','مواد القسم',['العنوان','النوع','الترتيب'],
      config.records.filter(r=>kinds[section].includes(r.kind)).map(r=>[r.title,r.kind,r.order]));
  }
  for(const [index,table] of nodes(host,'table').entries()){
    const headers=nodes(table,'thead th').map(text);
    if(!headers.length||headers.length>80)continue;
    const rows=nodes(table,'tbody tr').map(row=>nodes(row,':scope > td,:scope > th')
      .map(cell=>cell.querySelector('input,textarea,button,select,[hidden]')?'':text(cell))).filter(r=>r.length===headers.length);
    add('table-'+index,'جدول '+(index+1)+' · '+headers.slice(0,2).join(' / '),headers,rows);
  }
  add('answers','نتائج الاستبيانات والتقييمات',['السؤال أو القسم','البند','النتيجة'],
    nodes(host,'.metrics-summary .result-row').map(row=>[
      text(row.closest('section')?.querySelector('h3')),text(row.querySelector('span')),text(row.querySelector('strong,b'))]));
  const counts=new Map();
  for(const tag of nodes(host,'.record-line .tag,.card .tag')){
    const value=text(tag);
    if(value)counts.set(value,(counts.get(value)||0)+1);
  }
  add('states','توزيع الوسوم الظاهرة',['الوسم','عدد مرات الظهور'],[...counts]);
  if(site?.can_manage!==false&&site?.draft){
    add('overview','ملخص مساحة العمل',['المساحة','المسودة','النسخة المنشورة','الأقسام المفعّلة','مواد المحتوى'],
      [[site.draft.title,site.draft_rev,site.published_version,site.draft.sections.filter(s=>s.enabled).length,site.draft.records.length]]);
    add('content','توزيع مواد الفعالية',['نوع المادة','عدد المواد'],
      [...new Set(site.draft.records.map(r=>r.kind))].map(kind=>[kind,site.draft.records.filter(r=>r.kind===kind).length]));
  }
  if(!result.length)add('summary','ملخص القسم',['القسم','السجلات المعروضة'],
    [[text(host.querySelector('h1'))||document.title,nodes(host,'.record-line,tbody tr').length]]);
  return result;
}

function sourceScope(id){
  if(id.startsWith('table-'))return 'صفوف الجدول الظاهرة عند الفتح فقط. قد يستبعد الجدول صفحات أخرى أو سجلات أقدم.';
  if(id==='attendance')return 'عدادات الحركات المتزامنة فقط. قد تبقى حركات معلّقة على أجهزة البوابات.';
  if(id==='directory')return 'السجلات المحمّلة المطابقة لتصفية الدليل عند الفتح.';
  if(id==='metrics')return 'المؤشرات الظاهرة عند الفتح وفق الفترة والتصفية الحالية.';
  if(id==='sessions')return 'جميع الجلسات المفعّلة في المسودة المحفوظة.';
  if(id==='sections')return 'أقسام المسودة المحفوظة المطابقة لتصفية الشاشة.';
  if(id==='answers')return 'النتائج المجمّعة الظاهرة وفق التصفية الحالية.';
  if(id==='states'||id==='summary')return 'ملخّص العناصر الظاهرة في الشاشة فقط.';
  return 'من المسودة المحفوظة عند فتح التقرير.';
}

// Keep identifiable data out of the report, template library and offline cache.
// The server checks the live assignment and report entitlement on every request.
function attendanceFile(site,section){
  if(site?.kind!=='event'||!site.id||!site.permissions?.includes('guests.export')||
      !['overview','guests','invitations','metrics'].includes(section))return null;
  const feedback=h('p',{class:'small','aria-live':'polite'});
  const action=button('تنزيل سجل الحضور الكامل',async()=>{
    feedback.textContent='جارٍ التحقق من الصلاحية وتجهيز الملف…';
    const controller=new AbortController();
    const timer=setTimeout(()=>controller.abort(),60000);
    const dialog=action.closest('dialog');
    const stop=()=>controller.abort();
    dialog.addEventListener('close',stop,{once:true});
    try{
      const response=await fetch('/api/admin/events/'+encodeURIComponent(site.id)+'/guests/export',{
        credentials:'same-origin',cache:'no-store',redirect:'error',signal:controller.signal
      });
      if([401,403].includes(response.status)){
        feedback.textContent='تعذّر اعتماد التصدير. راجع الجلسة وصلاحية تصدير الزوار وإتاحة التقارير.';
        return;
      }
      if(!response.ok||response.headers.get('content-type')?.split(';')[0].trim()!=='text/csv')
        throw new Error('GUEST_EXPORT_FAILED');
      const file=await response.blob();
      if(!file.size)throw new Error('GUEST_EXPORT_EMPTY');
      if(!dialog.open||controller.signal.aborted)return;
      saveFile('eventna-attendance-'+site.id+'.csv',file,'text/csv;charset=utf-8');
      feedback.textContent='بدأ تنزيل ملف الحضور. احتفظ به في مكان آمن.';
    }catch{
      feedback.textContent='تعذّر تجهيز سجل الحضور. تحقّق من الاتصال وأعد المحاولة.';
    }finally{
      clearTimeout(timer);
      dialog.removeEventListener('close',stop);
    }
  },'btn secondary');
  return h('details',{class:'card report-attendance',style:'padding:14px 18px'},
    h('summary',{class:'text-btn'},'ملف جميع زوار الفعالية · CSV'),
    h('p',{class:'small'},'صف لكل زائر مسجّل، مع الاسم والهاتف وعدد مرات الدخول والخروج من كل الحركات المتزامنة. يشمل الملف جميع الزوار بغضّ النظر عن بحث المعاينة وأعمدتها.'),
    action,feedback);
}

function download(rows){
  function cell(value){
    let s=String(value??'');
    if(/^[\s\u200b-\u200f\ufeff]*[=+@-]/u.test(s))s="'"+s;
    return '"'+s.replaceAll('"','""')+'"';
  }
  const url=URL.createObjectURL(new Blob(['\ufeff'+rows.map(row=>row.map(cell).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));
  h('a',{href:url,download:'eventna-report.csv'}).click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}

export function reportButton(context){
  return button('تقرير مخصّص',()=>openReport(context()),'btn secondary small report-open');
}

function openReport({host,section,site}){
  const data=sources(host,site,section);
  const source=selectField('مصدر التقرير',data.map(d=>[d.id,d.label]),data[0].id);
  const search=field('تصفية النتائج','search');
  const sortKey=selectField('عمود الترتيب',[]);
  const sort=selectField('اتجاه الترتيب',[['','ترتيب المصدر'],['asc','تصاعدي'],['desc','تنازلي']]);
  const name=field('اسم القالب','text','',{maxlength:60});
  const saved=selectField('قوالب هذا القسم',[['','قالب جديد']]);
  const columns=h('div',{class:'report-columns'}),preview=h('div',{class:'table-wrap'});
  const status=h('p',{role:'status'},'جارٍ تحميل قوالب الحساب…'),count=h('p',{class:'muted'});
  let library,checks=[],rows=[],keys=[],current;
  const exportButton=button('تنزيل CSV',()=>download(rows));
  const save=button('حفظ القالب',()=>persist(false),'btn secondary');
  const remove=button('حذف القالب',()=>persist(true),'text-btn');
  const refresh=button('مزامنة القوالب',load,'text-btn');
  const pager=h('div',{class:'actions',role:'group','aria-label':'صفحات المعاينة'});
  const pageSize=50;
  const reset=button('مسح البحث والترتيب',()=>{
    search.input.value=sort.input.value='';
    sortKey.input.selectedIndex=0;
    draw();
  },'text-btn');
  const toggleColumns=button('تحديد الكل',()=>{
    const select=!checks.every(c=>c.input.checked);
    checks.forEach(c=>c.input.checked=select);
    draw();
  },'text-btn');
  const advanced=h('details',{open:true},
    h('summary',{class:'text-btn'},'تخصيص الأعمدة والبحث والقوالب'),
    h('div',{class:'grid'},source.node,search.node,sortKey.node,sort.node),
    h('div',{class:'actions'},toggleColumns,reset),columns,
    h('p',{class:'muted small'},'يتزامن اسم القالب ومصدره وأعمدته مع حسابك دون حفظ الصفوف أو نص البحث.'),
    h('div',{class:'grid'},saved.node,name.node),h('div',{class:'actions'},save,remove,refresh),status);
  const presets=h('div',{class:'actions',role:'group','aria-label':'تقارير جاهزة'});
  const snapshot=h('p',{class:'muted small','aria-live':'polite'});
  const opened=new Date().toLocaleTimeString('ar-YE');
  const choices=new Set([data[0].id,'attendance','sessions','overview','content','answers']);
  for(const item of data.filter(d=>choices.has(d.id))){
    const select=button(item.label,()=>{
      // Presets are fresh selections, never overwrite a previously selected template.
      saved.input.value=name.input.value='';
      remove.disabled=true;
      source.input.value=item.id;
      choose();
      advanced.open=false;
    },'btn secondary small');
    select.dataset.source=item.id;
    presets.append(select);
  }
  const body=h('div',{class:'report-builder'},
    h('strong',{},'تقارير جاهزة'),presets,snapshot,advanced,
    h('div',{class:'actions'},count,exportButton),pager,preview,attendanceFile(site,section));
  const dialog=modal('تقرير مخصّص · '+(text(host.querySelector('h1'))||document.title),body,true);
  function draw(){
    const selected=checks.flatMap((c,i)=>c.input.checked?[i]:[]);
    const previous=sortKey.input.value;
    sortKey.input.replaceChildren(...selected.map(i=>new Option(current.headers[i]||'عمود '+(i+1),String(i))));
    if(selected.some(i=>String(i)===previous))sortKey.input.value=previous;
    sortKey.input.disabled=sort.input.disabled=!selected.length;
    toggleColumns.textContent=selected.length===checks.length?'إلغاء تحديد الكل':'تحديد الكل';
    const q=search.input.value.trim().toLocaleLowerCase();
    const pick=row=>selected.map(i=>row[i]??'');
    const matches=selected.length?current.rows.map(pick).filter(r=>r.join(' ').toLocaleLowerCase().includes(q)):[];
    if(sort.input.value){
      const order=sort.input.value==='asc'?1:-1;
      const compare=new Intl.Collator('ar',{numeric:true});
      const index=sortKey.input.selectedIndex;
      matches.sort((a,b)=>order*compare.compare(a[index],b[index]));
    }
    rows=[pick(current.headers),...matches];
    exportButton.disabled=!matches.length;
    function showPage(page){
      const start=page*pageSize,end=Math.min(start+pageSize,matches.length);
      count.textContent='النتائج '+matches.length+' من '+current.rows.length+
        (matches.length>pageSize?' · التنزيل يشمل كل الصفحات المطابقة في هذا المصدر':'');
      pager.hidden=matches.length<=pageSize;
      pager.replaceChildren();
      if(!pager.hidden){
        const move=delta=>{
          showPage(page+delta);
          pager.querySelector('output').focus();
        };
        if(page)pager.append(button('السابق',()=>move(-1),'btn secondary'));
        pager.append(h('output',{tabindex:'-1'},'عرض '+(start+1)+' إلى '+end+' من '+matches.length));
        if(end<matches.length)pager.append(button('التالي',()=>move(1),'btn secondary'));
      }
      preview.replaceChildren(matches.length?h('table',{'aria-label':current.label,style:'width:100%;border-collapse:collapse'},h('thead',{},h('tr',{},rows[0].map(c=>h('th',{scope:'col'},c)))),
        h('tbody',{},matches.slice(start,end).map(row=>h('tr',{},row.map(c=>h('td',{},c)))))):
        h('p',{class:'notice'},selected.length?'لا توجد نتائج مطابقة.':'اختر عمودًا واحدًا على الأقل.'));
      preview.scrollTop=0;
    }
    showPage(0);
  }
  function choose(template){
    search.input.value=sort.input.value='';
    sortKey.input.replaceChildren();
    current=data.find(d=>d.id===source.input.value);
    for(const preset of presets.children){
      const active=preset.dataset.source===current.id;
      preset.setAttribute('aria-pressed',String(active));
      preset.classList.toggle('secondary',!active);
    }
    snapshot.textContent=current.label+' · لقطة '+opened+' · '+sourceScope(current.id);
    // Stable labels prevent silently exporting different columns after a schema change.
    keys=current.headers.map((label,i)=>i+'-'+label.slice(0,90));
    checks=current.headers.map((label,i)=>check(label||'عمود '+(i+1),!template||template.columns.includes(keys[i])));
    columns.replaceChildren(...checks.map(c=>c.node));
    if(template&&template.columns.some(c=>!keys.includes(c)))status.textContent='تغيّرت بعض الأعمدة. راجع اختيارك قبل الحفظ.';
    draw();
  }
  function options(value=''){
    const items=library.items.filter(i=>i.section===section);
    saved.input.replaceChildren(new Option('قالب جديد',''),...items.map(i=>new Option(i.name,i.name)));
    saved.input.value=items.some(i=>i.name===value)?value:'';
    remove.disabled=!saved.input.value;
  }
  async function load(){
    save.disabled=remove.disabled=saved.input.disabled=refresh.disabled=true;
    try{
      library=(await api(endpoint)).report_library||{revision:0,items:[]};
      options();
      status.textContent='تمت المزامنة · إصدار '+library.revision;
      save.disabled=false;
    }catch(e){status.textContent='تعذر تحميل القوالب. '+msg(e);}
    finally{saved.input.disabled=!library;refresh.disabled=false;}
  }
  async function persist(deleting){
    if(!library)return;
    const title=deleting?saved.input.value:name.input.value.trim();
    const selected=keys.filter((_,i)=>checks[i].input.checked);
    if(!title||(!deleting&&!selected.length)){status.textContent='أدخل اسم القالب وحدد الأعمدة.';return;}
    const items=library.items.filter(i=>i.section!==section||i.name!==title);
    if(deleting?!confirm('حذف القالب من جميع أجهزتك؟'):items.length<library.items.length&&!confirm('استبدال القالب المحفوظ بهذا الاسم؟'))return;
    if(!deleting)items.push({name:title,source:current.id,section,columns:selected});
    if(items.length>100){status.textContent='بلغت حد ١٠٠ قالب. احذف قالبًا ثم حاول مجددًا.';return;}
    body.inert=true;
    try{
      library=(await api(endpoint,{report_library:{revision:library.revision,items}},'PUT')).report_library;
      options(deleting?'':title);
      if(deleting)name.input.value='';
      status.textContent=deleting?'حُذف القالب من الحساب.':'حُفظ القالب في حسابك. افتحه من أي جهاز.';
    }catch(e){status.textContent=e.status===409?'تغيّرت القوالب على جهاز آخر. زامن القوالب ثم راجع اختياراتك.':msg(e);}
    finally{body.inert=false;}
  }
  saved.input.onchange=()=>{
    const item=library.items.find(i=>i.section===section&&i.name===saved.input.value);
    remove.disabled=!item;
    name.input.value=item?.name||'';
    search.input.value='';
    if(item&&!data.some(d=>d.id===item.source)){
      status.textContent='المصدر غير ظاهر. افتح الجدول المطلوب في القسم وأعد فتح التقرير.';
      checks.forEach(c=>c.input.checked=false);draw();return;
    }
    source.input.value=item?.source||data[0].id;
    choose(item);
  };
  columns.onchange=draw;
  source.input.onchange=()=>{
    saved.input.value=name.input.value='';
    remove.disabled=true;
    choose();
  };
  sortKey.input.onchange=sort.input.onchange=draw;
  search.input.oninput=draw;
  choose();
  load();
  dialog.addEventListener('close',()=>{rows=[];},{once:true});
}


// Explicit allowlist for operational lists. Exclude phone, email and credentials.
const filteredLists=new WeakMap();
export function directoryFilters(list,title,labels){
  const query=field('بحث بالاسم','search');
  const type=selectField(labels[1],[['','الكل']]);
  const state=selectField('تصفية حسب الحالة',[['','كل الحالات']]);
  const count=h('p',{role:'status',class:'muted'});
  const view={title,labels,rows:[]};
  list.classList.add('report-list');
  filteredLists.set(list,view);
  let rows=[];
  function filter(){
    const term=query.input.value.trim().toLocaleLowerCase();
    view.rows=rows.filter((r,index)=>{
      const show=String(r[0]).toLocaleLowerCase().includes(term)&&(!type.input.value||r[1]===type.input.value)&&(!state.input.value||r[2]===state.input.value);
      list.children[index].hidden=!show;
      return show;
    });
    count.textContent=view.rows.length?'النتائج '+view.rows.length+' من '+rows.length:
      rows.length?'لم نجد نتائج. غيّر البحث أو التصفية.':'لا توجد سجلات بعد.';
  }
  function update(values){
    rows=values;
    for(const [field,index] of [[type,1],[state,2]]){
      const previous=field.input.value;
      const options=[...new Set(rows.map(r=>r[index]))];
      field.input.replaceChildren(new Option('الكل',''),...options.map(v=>new Option(v,v)));
      if(options.includes(previous))field.input.value=previous;
    }
    filter();
  }
  const reset=button('مسح التصفية',()=>{query.input.value=type.input.value=state.input.value='';filter();},'text-btn');
  query.input.oninput=type.input.onchange=state.input.onchange=filter;
  return {update,node:h('div',{class:'section-filters'},query.node,type.node,state.node,reset,count)};
}
