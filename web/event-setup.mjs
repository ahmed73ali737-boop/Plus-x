import {api,button,field,h,isoToLocalInput} from './ui.mjs';

const stages=['الأساسيات','التسجيل','الفريق','البوابات','المراجعة'];
export function setupPanel({host,site,can,open,draftEditor,sessionTime,canLeave,detach,publish}){
  const key='eventna-setup-step:'+site.id;
  let step=0,revision=0;
  try{step=Math.max(0,Math.min(4,parseInt(sessionStorage.getItem(key),10)||0));}catch{}
  const nav=h('nav',{class:'setup-steps','aria-label':'خطوات إعداد الفعالية'});
  const panel=h('section',{class:'setup-panel card',tabindex:-1});
  const box=h('div',{class:'setup-flow'},nav,panel);
  nav.addEventListener('keydown',event=>{
    if(event.altKey||event.ctrlKey||event.metaKey||event.shiftKey)return;
    const buttons=[...nav.querySelectorAll('button')],index=buttons.indexOf(event.target);
    if(index<0)return;
    const last=buttons.length-1,forward=getComputedStyle(nav).direction==='rtl'?-1:1;
    const next={Home:0,End:last,ArrowLeft:index-forward,ArrowRight:index+forward}[event.key];
    if(!Number.isInteger(next))return;
    event.preventDefault();
    buttons[Math.max(0,Math.min(last,next))].focus();
  });
  host.append(box);
  const base='/api/admin/events/'+encodeURIComponent(site.id);
  function jump(next,focus=true){
    if((next===step&&focus)||!canLeave())return;
    detach();
    step=next;
    try{sessionStorage.setItem(key,String(step));}catch{}
    const serial=++revision;
    nav.replaceChildren(...stages.map((name,i)=>{
      const item=button(name,()=>jump(i),'setup-step');
      item.prepend(h('span',{},i+1));
      if(i===step)item.setAttribute('aria-current','step');
      return item;
    }));
    panel.replaceChildren(h('span',{class:'eyebrow'},'الخطوة '+(step+1)+' من 5'),h('h2',{},stages[step]));
    panel.setAttribute('aria-label','الخطوة '+(step+1)+' من 5 · '+stages[step]);
    const actions=h('div',{class:'actions setup-actions'});
    const add=(title,description,target,label)=>{
      if(!can(target))return;
      panel.append(h('article',{class:'setup-row'},h('div',{},h('strong',{},title),h('p',{},description)),
        button(label,()=>open(target),'btn secondary')));
    };
    const inspect=(index,url,format)=>{
      const status=h('p',{role:'status',class:'setup-state'});
      panel.append(status);
      async function load(){
        status.textContent='جارٍ قراءة البيانات المحفوظة…';
        try{
          const result=await api(url);
          if(revision!==serial||!box.isConnected)return;
          const {text,attention}=format(result);
          status.classList.toggle('needs-review',attention);
          status.replaceChildren(h('span',{},text));
          if(step===4)status.append(button('مراجعة '+stages[index],()=>jump(index),'text-btn'));
        }catch{
          status.classList.add('needs-review');
          status.replaceChildren('تعذّر التحقق من الإعدادات. ',button('إعادة الفحص',load,'text-btn'));
        }
      }
      void load();
    };
    function registration(){
      if(can('invitations'))inspect(1,base+'/admission-policy',({policy:p})=>({attention:false,text:p?.enabled?
        (p.visibility==='private'?'بالدعوة فقط':'تسجيل عام')+' · أيام الحضور '+(p.days||[]).length:
        'سياسة الدعوات غير مفعّلة. راجع التسجيل المجاني من صفحة الزوار.'}));
      else panel.append(h('p',{},'اطلب من مسؤول الدعوات مراجعة سياسة التسجيل لهذه الفعالية.'));
    }
    function team(){
      if(can('committee'))inspect(2,base+'/committee',({assignments})=>{
        const now=Date.now();
        const valid=assignments.filter(a=>a.status==='active'&&a.active&&(!a.valid_from||Date.parse(a.valid_from)<=now)&&(!a.valid_until||Date.parse(a.valid_until)>now));
        return {attention:!valid.length,text:'تكليفات سارية الآن '+valid.length+' من '+assignments.length+' · راجع وقت المناوبة يوم الفعالية.'};
      });
      else panel.append(h('p',{},'يتولى مسؤول اللجنة تحديد أدوار الفريق ومناوباته.'));
    }
    function gates(){
      if(can('devices'))inspect(3,'/api/admin/sites/'+encodeURIComponent(site.id)+'/devices',({devices})=>{
        const ops=devices.filter(d=>d.device_type==='operator'&&d.status==='active');
        return {attention:!ops.some(d=>d.last_seen_at),text:'طرفيات مشغّل مفعّلة '+ops.length+' · سبق لها الاتصال '+ops.filter(d=>d.last_seen_at).length+' · لا يغني ذلك عن اختبار المسح.'};
      });
    }
    if(step===0){
      const draft=site.draft;
      const title=field('اسم الفعالية','text',draft.title,{required:true,maxlength:160});
      const place=field('مكان الفعالية','text',draft.location||'',{required:true});
      const start=field('بداية الفعالية','datetime-local',isoToLocalInput(draft.start),{required:true});
      const end=field('نهاية الفعالية','datetime-local',isoToLocalInput(draft.end),{required:true});
      const form=h('form',{class:'setup-basics'},h('p',{},'الأوقات حسب جهازك · ',h('bdi',{},Intl.DateTimeFormat().resolvedOptions().timeZone)),
        h('div',{class:'setup-inputs'},title.node,place.node,start.node,end.node));
      panel.append(form);
      const submit=h('button',{type:'submit',class:'btn'},'حفظ ومتابعة');
      const changed=draftEditor(form,site,submit,()=>({...draft,title:title.input.value.trim(),location:place.input.value.trim(),
        start:sessionTime(start.input,draft.start),end:sessionTime(end.input,draft.end)}),()=>jump(1));
      const controls=[title,place,start,end].map(item=>item.input);
      const summary=h('div',{class:'notice setup-errors',role:'alert',hidden:true});
      form.querySelector('.setup-inputs').before(summary);
      let attempted=false,previous='';
      function summarize(){
        const errors=controls.filter(input=>!input.validity.valid);
        const signature=errors.map(input=>input.getAttribute('aria-label')).join('|');
        if(signature===previous)return;
        previous=signature;
        summary.hidden=!errors.length;
        summary.replaceChildren();
        if(errors.length)summary.append(h('strong',{},'راجع الحقول التالية قبل الحفظ'),
          h('div',{class:'actions'},errors.map(input=>button(input.getAttribute('aria-label'),()=>{
            input.focus();
            input.scrollIntoView({block:'center'});
          },'text-btn'))));
      }
      form.addEventListener('invalid',()=>{
        attempted=true;
        summarize();
      },true);
      function validate(){
        for(const f of [title,place])f.input.setCustomValidity(f.input.value.trim()?'':'أدخل قيمة صحيحة.');
        end.input.setCustomValidity(end.input.value&&start.input.value&&end.input.value<=start.input.value?'اختر نهاية بعد وقت البداية.':'');
        if(attempted){
          // Changing the start can resolve an error attached to the end.
          if(end.input.validity.valid)end.clearError();
          summarize();
        }
      }
      validate();
      form.addEventListener('input',()=>{changed();validate();});
      add('هوية الفعالية','الشعار والغلاف والألوان ورسالة الترحيب.','identity','تخصيص الهوية');
      add('البرنامج','الجلسات والقاعات والمتحدثون.','content','تجهيز البرنامج');
    }else if(step===1){
      registration();
      add('التسجيل والدعوات','حدّد الظهور والسعة وأيام الحضور وآلية الموافقة.','invitations','ضبط الدعوات');
      add('الزوار والبطاقات','راجع دليل المسجلين وبطاقات QR.','guests','فتح دليل الزوار');
      add('الخصوصية','راجع نصوص الموافقة قبل مشاركة رابط التسجيل.','legal','مراجعة الموافقة');
    }else if(step===2){
      team();
      add('أدوار الفريق','عيّن مسؤول الاستقبال ومشغّل المسح وراجع ما يستطيع كل دور فعله.','committee','إدارة اللجنة');
      add('الحسابات','راجع حسابات المساحة قبل إسناد المناوبات.','users','عرض الحسابات');
      add('موافقات الإدارة','تابع حالة طلبات الانضمام وتفعيل الحسابات.','account_requests','متابعة الطلبات');
    }else if(step===3){
      gates();
      add('ربط الجهاز','أنشئ طرفية مشغّل وحدّد النقطة وفترة العمل قبل تسليم الجهاز.','devices','إعداد الطرفيات');
      if(site.permissions.includes('policy.manage'))add('سياسة البوابات','راجع نقاط التفتيش وإعادة الدخول وصلاحية النسخة المحلية.','guests','ضبط البوابات');
      panel.append(h('p',{class:'notice'},'جرّب بطاقة على جهاز البوابة بعد تسجيل خروج الإدارة. جهّز قائمة ورقية ومشرفًا واحدًا لقرار آخر مقعد عند الانقطاع.'));
    }else{
      const d=site.draft;
      panel.append(h('h3',{},d.title),h('p',{},d.location||'لم يُحدّد المكان'),
        h('p',{},d.start&&d.end?[d.start,d.end].map(t=>new Date(t).toLocaleString('ar-YE')).join(' — '):'تحتاج أوقات الفعالية إلى مراجعة.'),
        h('p',{class:'setup-version'},'المسودة '+site.draft_rev+' · '+(site.published_version?'آخر إصدار منشور '+site.published_version:'لم تُنشر الفعالية بعد')));
      panel.append(h('h3',{},'قبل مشاركة الرابط'));
      const sessions=d.records.filter(r=>r.kind==='session'&&r.enabled);
      const incomplete=sessions.filter(r=>!r.start||!r.end);
      if(incomplete.length)panel.append(h('p',{class:'notice'},'جلسات دون بداية أو نهاية · '+incomplete.length));
      registration();
      team();
      gates();
      add('تجربة الزائر','تحقّق من الصفحة والمحتوى قبل إتاحتهما للجمهور.','preview','معاينة المسودة');
      add('متابعة الحضور','بعد التشغيل راجع أعداد الحضور وتعارضات البوابات.','overview','لوحة المتابعة');
      panel.append(h('p',{},'النشر يتيح محتوى المسودة للجمهور وفق سياسة الظهور. راجع الفريق والتجهيزات ميدانيًا.'));
      actions.append(button('نشر المسودة',()=>{if(confirm('نشر المسودة الحالية للفعالية «'+site.draft.title+'»؟'))publish.click();}));
    }
    if(step>0)actions.prepend(button('السابق',()=>jump(step-1),'btn secondary'));
    if(step<4)actions.append(button(step?'التالي':'متابعة دون حفظ',()=>jump(step+1),step?'btn':'text-btn'));
    panel.append(actions);
    if(focus){panel.focus({preventScroll:true});box.scrollIntoView({block:'start'});}
  }
  jump(step,false);
}
