import {api,apiFile,button,download,field,h,modal,msg,selectField} from './ui.mjs';
import {empty,errorText,feedback,localButton,statusNode,text,when} from './metadata-common.mjs';

const WF_MODE_LABELS={quorum:'تصويت نصاب (Quorum)',unanimous:'إجماع كامل (Unanimous)',parallel_branches:'فروع موافقة متوازية (Parallel Branches)'};
const WF_STATUS_LABELS={open:'مفتوح للتصويت',approved:'معتمد',rejected:'مرفوض',escalated:'مُصعَّد لتجاوز المهلة',cancelled:'ملغى'};

function csvEscape(v){
  const s=v===null||v===undefined?'':String(v);
  const safe=/^[=+\-@\t\r]/.test(s)?"'"+s:s;
  return /[",\r\n]/.test(safe)?'"'+safe.replaceAll('"','""')+'"':safe;
}

// =====================================================================
// R02: Bulk Schema Version Migration Tab
// =====================================================================
export function renderSchemaMigrationsTab({host,base,definitions=[],canManage=false,isActive=()=>true}){
  let disposed=false,seq=0,selectedDef=definitions.find(d=>d.published_version)?.id||'';
  const root=h('section',{class:'metadata-ext-panel',dir:'rtl'}),status=statusNode(),body=h('div');
  const active=()=>!disposed&&root.isConnected&&isActive();
  root.append(h('h2',{},'ترحيل السجلات بين إصدارات المخطط'),h('p',{class:'muted'},'معاينة فورية لكل سجل قبل الترحيل مع حفظ لقطة كاملة تتيح التراجع الآمن (Rollback) دون فقد البيانات.'),status,body);
  host.replaceChildren(root);

  if(!canManage){
    body.append(empty('ترحيل السجلات بين إصدارات المخطط متاح لمالك المساحة فقط.'));
    return{dispose(){disposed=true;root.remove();},get dirty(){return false;}};
  }
  const published=definitions.filter(d=>d.published_version);
  if(!published.length){
    body.append(empty('لا توجد تعريفات منشورة بعد. انشر إصدارين على الأقل لتشغيل الترحيل.'));
    return{dispose(){disposed=true;root.remove();},get dirty(){return false;}};
  }

  const defSelect=selectField('اختر التعريف',published.map(d=>[d.id,text(d.label,d.code)+' (v'+d.published_version+')']),selectedDef);
  defSelect.input.addEventListener('change',()=>{selectedDef=defSelect.input.value;void load();});
  const detailHost=h('div');
  body.append(defSelect.node,detailHost);

  async function load(){
    const gen=++seq;
    feedback(status,'جارٍ تحميل إصدارات وسجل الترحيل…');
    try{
      const data=await api(base+'/definitions/'+encodeURIComponent(selectedDef)+'/migrations');
      if(!active()||gen!==seq)return;
      feedback(status,'');
      draw(data);
    }catch(err){if(active()&&gen===seq)feedback(status,errorText(err),true);}
  }

  function draw(data){
    detailHost.replaceChildren();
    const versions=data.versions||[];
    const planBox=h('section',{class:'metadata-card'},h('h3',{},'إعداد دفعة ترحيل جديدة'));
    if(versions.length<2){
      planBox.append(h('p',{class:'notice'},'يحتوي هذا التعريف حاليًا على إصدار منشور واحد فقط (v'+(versions[0]||1)+'). انشر إصدارًا جديدًا لتفعيل الترحيل بين الإصدارات.'));
    }else{
      const fromSel=selectField('الإصدار المصدر',versions.map(v=>[String(v),'الإصدار '+v]),String(versions[0]));
      const toSel=selectField('الإصدار الهدف',versions.map(v=>[String(v),'الإصدار '+v]),String(versions[versions.length-1]));
      const mapInput=field('خريطة إعادة تسمية الحقول JSON (اختياري)','textarea','{}',{dir:'ltr',rows:2,maxlength:4000});
      const defInput=field('قيم افتراضية للحقول الجديدة JSON (اختياري)','textarea','{}',{dir:'ltr',rows:2,maxlength:4000});
      const reasonInput=field('سبب الترحيل (مطلوب عند التنفيذ)','text','',{maxlength:500});
      const previewBox=h('div'),notice=statusNode();
      let lastPreview=null;
      const commitBtn=localButton('اعتماد وتنفيذ الترحيل',async()=>{
        if(!lastPreview)return;
        const reason=reasonInput.input.value.trim();
        if(!reason){feedback(notice,'أدخل سبب الترحيل قبل التنفيذ.',true);return;}
        try{
          const res=await api(base+'/definitions/'+encodeURIComponent(selectedDef)+'/migrations',{
            ...lastPreview.payload,preview_hash:lastPreview.preview_hash,reason
          });
          feedback(status,'اكتمل ترحيل '+res.migration.migrated_count+' سجلًا بنجاح.');
          lastPreview=null;commitBtn.disabled=true;
          await load();
        }catch(err){feedback(notice,errorText(err),true);}
      },'btn');
      commitBtn.disabled=true;
      const previewBtn=localButton('معاينة الترحيل (Dry-Run)',async()=>{
        lastPreview=null;commitBtn.disabled=true;previewBox.replaceChildren();
        let field_mapping,defaults;
        try{field_mapping=JSON.parse(mapInput.input.value||'{}');defaults=JSON.parse(defInput.input.value||'{}');}
        catch{feedback(notice,'تأكد من صحة صيغة JSON في خريطة الحقول أو القيم الافتراضية.',true);return;}
        const payload={from_version:Number(fromSel.input.value),to_version:Number(toSel.input.value),field_mapping,defaults};
        try{
          const res=await api(base+'/definitions/'+encodeURIComponent(selectedDef)+'/migrations/preview',payload);
          if(!active())return;
          lastPreview={payload,preview_hash:res.preview_hash};
          feedback(notice,'السجلات المؤهلة: '+res.eligible_count+' · الصالحة: '+res.valid_count+' · الأخطاء: '+res.error_count);
          if(res.errors?.length){
            previewBox.append(h('p',{role:'alert'},'توجد أخطاء تمنع التنفيذ: '+res.errors.map(e=>'#'+e.number+' ('+e.error+')').join('، ')));
          }
          if(res.sample_records?.length){
            previewBox.append(h('ul',{class:'metadata-ext-list'},...res.sample_records.map(r=>h('li',{},'سجل #'+r.number+' · '+r.new_title+(r.changed_keys?.length?' · حقول متأثرة: '+r.changed_keys.join(', '):'')))));
          }
          commitBtn.disabled=!(res.valid_count>0&&res.error_count===0);
        }catch(err){feedback(notice,errorText(err),true);}
      },'btn secondary');
      planBox.append(h('div',{class:'metadata-grid'},fromSel.node,toSel.node),mapInput.node,defInput.node,reasonInput.node,h('div',{class:'actions'},previewBtn,commitBtn),notice,previewBox);
    }
    detailHost.append(planBox);

    const histBox=h('section',{class:'metadata-card'},h('h3',{},'سجل دفعات الترحيل السابقة ('+(data.migrations||[]).length+')'));
    if(!(data.migrations||[]).length){
      histBox.append(empty('لم تُنفّذ أي عملية ترحيل لهذا التعريف بعد.'));
    }else{
      for(const m of data.migrations){
        const row=h('article',{class:'metadata-version'},
          h('h4',{},'v'+m.from_version+' ← v'+m.to_version+' · '+(m.status==='committed'?'منفّذ':'تم التراجع عنه')),
          h('p',{class:'muted small'},'عدد السجلات: '+m.migrated_count+' · '+when(m.created_at)),
          h('p',{},'السبب: '+m.reason)
        );
        if(m.status==='rolled_back'){
          row.append(h('p',{class:'notice'},'تراجع بتاريخ '+when(m.rolled_back_at)+(m.rollback_reason?' · السبب: '+m.rollback_reason:'')));
        }else{
          row.append(localButton('تراجع عن الترحيل (Rollback)',async()=>{
            const reason=window.prompt('أدخل سبب التراجع عن الترحيل:');
            if(!reason||!reason.trim())return;
            try{
              const r=await api(base+'/definitions/'+encodeURIComponent(selectedDef)+'/migrations/'+encodeURIComponent(m.id)+'/rollback',{reason:reason.trim()});
              feedback(status,'تم التراجع واستعادة '+r.restored_count+' سجلًا.');
              await load();
            }catch(err){feedback(status,errorText(err),true);}
          },'btn secondary small'));
        }
        histBox.append(row);
      }
    }
    detailHost.append(histBox);
  }

  void load();
  return{dispose(){disposed=true;root.remove();},get dirty(){return false;},refresh:load};
}

// =====================================================================
// R05: Computed Fields & Business Aggregates Tab
// =====================================================================
export function renderComputedAggregatesTab({host,base,definitions=[],isActive=()=>true}){
  let disposed=false,seq=0,selectedDef=definitions.find(d=>d.published_version)?.id||'';
  const root=h('section',{class:'metadata-ext-panel',dir:'rtl'}),status=statusNode(),body=h('div');
  const active=()=>!disposed&&root.isConnected&&isActive();
  root.append(h('h2',{},'الحقول المحسوبة والتجميعات المالية والكمية'),h('p',{class:'muted'},'صيغ حسابية آمنة بدقة عشرية (Decimal) دون تنفيذ شيفرات، ولوحة تجميعات (المجموع/المتوسط/الأدنى/الأعلى/العدد) على السجلات المخولة فقط.'),status,body);
  host.replaceChildren(root);

  const published=definitions.filter(d=>d.published_version);
  if(!published.length){
    body.append(empty('انشر تعريفًا يحتوي على حقول رقمية لتكوين الصيغ المحسوبة والتجميعات.'));
    return{dispose(){disposed=true;root.remove();},get dirty(){return false;}};
  }
  const defSelect=selectField('اختر التعريف',published.map(d=>[d.id,text(d.label,d.code)]),selectedDef);
  defSelect.input.addEventListener('change',()=>{selectedDef=defSelect.input.value;void load();});
  const detailHost=h('div');
  body.append(defSelect.node,detailHost);

  async function load(){
    const gen=++seq;
    feedback(status,'جارٍ تحميل الحقول المحسوبة وخيارات التجميع…');
    try{
      const data=await api(base+'/definitions/'+encodeURIComponent(selectedDef)+'/computed-fields');
      if(!active()||gen!==seq)return;
      feedback(status,'');
      draw(data);
    }catch(err){if(active()&&gen===seq)feedback(status,errorText(err),true);}
  }

  function draw(data){
    detailHost.replaceChildren();
    const numeric=data.numeric_fields||[];
    const computed=data.computed_fields||[];
    const groupable=data.groupable_fields||[];

    // Part A: Aggregates Dashboard
    const aggBox=h('section',{class:'metadata-card'},h('h3',{},'لوحة التجميعات والمؤشرات (Aggregates)'));
    const metricChoices=[
      ...numeric.map(f=>[f.key,text(f.label,f.key)+' (حقل رقمي)']),
      ...computed.map(c=>[c.field_key,c.label_ar+' (محسوب: '+c.expression+')'])
    ];
    if(!metricChoices.length){
      aggBox.append(empty('هذا التعريف لا يحتوي على حقول رقمية أو محسوبة للتجميع.'));
    }else{
      const metricSel=selectField('الحقل الرقمي أو المحسوب',metricChoices,metricChoices[0][0]);
      const groupSel=selectField('التجميع حسب (اختياري)',[['','إجمالي عام بدون تقسيم'],...groupable.map(g=>[g.key,text(g.label,g.key)])],'state');
      const aggOut=h('div'),aggNotice=statusNode();
      let lastAgg=null;
      const runAgg=async()=>{
        feedback(aggNotice,'جارٍ احتساب التجميعات…');
        try{
          const qs=new URLSearchParams({definition_id:selectedDef,metric_field:metricSel.input.value,...(groupSel.input.value?{group_by:groupSel.input.value}:{})});
          const res=await api(base+'/records-aggregates?'+qs.toString());
          if(!active())return;
          lastAgg=res;
          feedback(aggNotice,'');
          aggOut.replaceChildren();
          const o=res.overall||{};
          const unit=res.unit?' '+res.unit:'';
          const stats=[['إجمالي السجلات',o.record_count??0],['السجلات الرقمية',o.numeric_count??0],['المجموع',(o.sum??'—')+unit],['المتوسط',(o.avg??'—')+unit],['الأدنى',(o.min??'—')+unit],['الأعلى',(o.max??'—')+unit]];
          aggOut.append(h('div',{class:'metadata-summary'},...stats.map(([l,v])=>h('div',{class:'metadata-stat'},h('strong',{},String(v)),h('span',{},l)))));
          if(res.groups?.length){
            const maxVal=Math.max(...res.groups.map(g=>Math.abs(Number(g.sum||0))),1);
            const tbl=h('table',{class:'metadata-table'},
              h('thead',{},h('tr',{},h('th',{},'المجموعة'),h('th',{},'العدد'),h('th',{},'المجموع'),h('th',{},'المتوسط'),h('th',{},'الأدنى'),h('th',{},'الأعلى'),h('th',{},'النسبة البصرية'))),
              h('tbody',{},...res.groups.map(g=>{
                const pct=Math.min(100,Math.round((Math.abs(Number(g.sum||0))/maxVal)*100));
                return h('tr',{},h('td',{},g.group),h('td',{},String(g.numeric_count)+' / '+String(g.record_count)),h('td',{},(g.sum??'—')+unit),h('td',{},(g.avg??'—')+unit),h('td',{},(g.min??'—')+unit),h('td',{},(g.max??'—')+unit),h('td',{},h('div',{class:'metadata-bar-track'},h('div',{class:'metadata-bar-fill',style:'width:'+pct+'%'}))));
              }))
            );
            aggOut.append(h('div',{class:'table-wrap'},tbl));
          }
        }catch(err){if(active())feedback(aggNotice,errorText(err),true);}
      };
      const exportBtn=localButton('تصدير التجميعات CSV',()=>{
        if(!lastAgg)return;
        const lines=[['group','record_count','numeric_count','sum','avg','min','max'].join(',')];
        const o=lastAgg.overall||{};
        lines.push(['ALL',o.record_count,o.numeric_count,o.sum,o.avg,o.min,o.max].map(csvEscape).join(','));
        for(const g of lastAgg.groups||[])lines.push([g.group,g.record_count,g.numeric_count,g.sum,g.avg,g.min,g.max].map(csvEscape).join(','));
        download('metadata-aggregates.csv','\uFEFF'+lines.join('\r\n'),'text/csv;charset=utf-8');
      },'btn secondary');
      aggBox.append(h('div',{class:'metadata-grid'},metricSel.node,groupSel.node),h('div',{class:'actions'},localButton('احتساب التجميعات',runAgg,'btn'),exportBtn),aggNotice,aggOut);
      void runAgg();
    }
    detailHost.append(aggBox);

    // Part B: Computed Fields List & Builder
    const compBox=h('section',{class:'metadata-card'},h('h3',{},'الحقول المحسوبة المعرَّفة ('+computed.length+')'));
    if(!computed.length){
      compBox.append(h('p',{class:'muted'},'لا توجد حقول محسوبة مضافة لهذا التعريف بعد.'));
    }else{
      for(const c of computed){
        const editCompBtn=localButton('تعديل الحقل المحسوب',()=>{
          const arF=field('الاسم (عربي)','text',c.label_ar,{required:true,maxlength:120});
          const enF=field('الاسم (English)','text',c.label_en,{required:true,maxlength:120,dir:'ltr'});
          const exprF=field('الصيغة الحسابية','text',c.expression,{required:true,maxlength:400,dir:'ltr'});
          const precF=field('المنازل العشرية (0-6)','number',String(c.precision??2),{required:true,min:0,max:6,step:1});
          const unitF=field('الوحدة / العملة الوصفية','text',c.unit||'',{maxlength:32});
          const mNotice=statusNode(),saveB=h('button',{type:'submit',class:'btn'},'حفظ التعديلات');
          const mForm=h('form',{class:'metadata-ext-form',dir:'rtl'},arF.node,enF.node,exprF.node,precF.node,unitF.node,mNotice,saveB);
          const dlg=modal('تعديل الحقل المحسوب · '+c.field_key,mForm);
          let mBusy=false;
          mForm.addEventListener('submit',async ev=>{
            ev.preventDefault();if(mBusy||!mForm.reportValidity())return;
            mBusy=true;saveB.disabled=true;
            try{
              await api(base+'/definitions/'+encodeURIComponent(selectedDef)+'/computed-fields/'+encodeURIComponent(c.id),{
                label_ar:arF.input.value.trim(),label_en:enF.input.value.trim(),
                expression:exprF.input.value.trim(),precision:Number(precF.input.value||2),unit:unitF.input.value.trim()
              },'PATCH');
              dlg.close();
              feedback(status,'تم تحديث الحقل المحسوب بنجاح.');
              await load();
            }catch(err){feedback(mNotice,errorText(err),true);}
            finally{mBusy=false;if(saveB.isConnected)saveB.disabled=false;}
          });
        },'btn secondary small');
        compBox.append(h('article',{class:'metadata-version'},
          h('h4',{},c.label_ar+' ('+c.field_key+')'+(c.unit?' · '+c.unit:'')),
          h('p',{dir:'ltr',class:'metadata-hash'},c.expression+'  [precision='+c.precision+']'),
          ...(data.can_manage?[h('div',{class:'actions'},editCompBtn,localButton('حذف الحقل المحسوب',async()=>{
            try{await api(base+'/definitions/'+encodeURIComponent(selectedDef)+'/computed-fields/'+encodeURIComponent(c.id),undefined,'DELETE');await load();}
            catch(err){feedback(status,errorText(err),true);}
          },'text-btn danger'))]:[])
        ));
      }
    }

    if(data.can_manage&&numeric.length){
      const keyF=field('مفتاح الحقل المحسوب','text','',{required:true,maxlength:48,pattern:'[a-z][a-z0-9_]{0,47}',dir:'ltr'});
      const arF=field('الاسم (عربي)','text','',{required:true,maxlength:120});
      const enF=field('الاسم (English)','text','',{required:true,maxlength:120,dir:'ltr'});
      const exprF=field('الصيغة الحسابية (مثال: round(amount * 0.15, 2))','text','',{required:true,maxlength:400,dir:'ltr'});
      const precF=field('المنازل العشرية (0-6)','number','2',{required:true,min:0,max:6,step:1});
      const unitF=field('الوحدة / العملة الوصفية (اختياري)','text','',{maxlength:32});
      const chips=h('div',{class:'metadata-chip-row'},h('span',{class:'muted small'},'إدراج حقل: '),...numeric.map(f=>button(f.key,()=>exprF.input.value=(exprF.input.value?exprF.input.value+' ':'')+f.key,'btn secondary small')));
      const testNotice=statusNode();
      const testBtn=localButton('اختبار الصيغة',async()=>{
        const sample=Object.fromEntries(numeric.map(f=>[f.key,10]));
        try{
          const res=await api(base+'/definitions/'+encodeURIComponent(selectedDef)+'/computed-fields/preview',{expression:exprF.input.value.trim(),sample_values:sample,precision:Number(precF.input.value||2)});
          feedback(testNotice,res.valid?'صيغة صالحة · نتيجة تجريبية (بقيم 10): '+res.value:'مراجع غير صالحة: '+(res.invalid_references||[]).join(', '),!res.valid);
        }catch(err){feedback(testNotice,errorText(err),true);}
      },'btn secondary');
      const saveBtn=h('button',{type:'submit',class:'btn'},'حفظ الحقل المحسوب');
      const form=h('form',{class:'metadata-ext-form'},h('h4',{},'إضافة حقل محسوب جديد'),chips,h('div',{class:'metadata-grid'},keyF.node,arF.node,enF.node,precF.node,unitF.node),exprF.node,h('p',{class:'muted small'},'الدوال المسموحة: '+(data.safe_functions||[]).join(', ')),h('div',{class:'actions'},testBtn,saveBtn),testNotice);
      let busy=false;
      form.addEventListener('submit',async e=>{
        e.preventDefault();if(busy||!form.reportValidity())return;
        busy=true;saveBtn.disabled=true;
        try{
          await api(base+'/definitions/'+encodeURIComponent(selectedDef)+'/computed-fields',{
            field_key:keyF.input.value.trim(),label_ar:arF.input.value.trim(),label_en:enF.input.value.trim(),
            expression:exprF.input.value.trim(),precision:Number(precF.input.value||2),unit:unitF.input.value.trim()
          });
          feedback(status,'تم حفظ الحقل المحسوب بنجاح.');
          await load();
        }catch(err){feedback(testNotice,errorText(err),true);}
        finally{busy=false;if(saveBtn.isConnected)saveBtn.disabled=false;}
      });
      compBox.append(form);
    }
    detailHost.append(compBox);
  }

  void load();
  return{dispose(){disposed=true;root.remove();},get dirty(){return false;},refresh:load};
}

// =====================================================================
// R06: Parallel Timed Approval Workflows & Unified Inbox Tab
// =====================================================================
export function renderParallelWorkflowsTab({host,base,definitions=[],canManage=false,isActive=()=>true}){
  let disposed=false,seq=0,selectedDef=definitions.find(d=>d.published_version)?.id||'';
  const root=h('section',{class:'metadata-ext-panel',dir:'rtl'}),status=statusNode(),inboxHost=h('div'),policyHost=h('div');
  const active=()=>!disposed&&root.isConnected&&isActive();
  root.append(h('h2',{},'سير الموافقات المتوازية والتصويت والتصعيد الزمني'),h('p',{class:'muted'},'تصويت متعدد بالنصاب أو الإجماع أو فروع متوازية مع مهلة SLA وتصعيد تلقائي/يدوي للطلبات المتأخرة.'),status,inboxHost,policyHost);
  host.replaceChildren(root);

  async function loadInbox(){
    try{
      const inbox=await api(base+'/workflows/inbox');
      if(!active())return;
      inboxHost.replaceChildren();
      const runs=inbox.runs||[];
      const box=h('section',{class:'metadata-card'},h('h3',{},'صندوق الموافقات الموحّد ('+runs.length+' مفتوح · '+(inbox.overdue_count||0)+' متأخر)'));
      const inboxActions=[];
      if(inbox.can_escalate){
        inboxActions.push(localButton('فحص وتصعيد الطلبات المتأخرة (SLA)',async()=>{
          try{
            const res=await api(base+'/workflows/process-escalations',{});
            feedback(status,res.escalated_count?'تم تصعيد '+res.escalated_count+' طلبًا متأخرًا.':'لا توجد طلبات متأخرة لتصعيدها حاليًا.');
            await loadInbox();
          }catch(err){feedback(status,errorText(err),true);}
        },'btn secondary'));
      }
      if(runs.length){
        inboxActions.push(localButton('تصدير صندوق الموافقات CSV',()=>{
          const lines=[['run_id','record_number','record_title','transition_key','mode','status','approvals','required','rejections','due_at','overdue'].join(',')];
          for(const r of runs){
            lines.push([r.id,r.record_number||'',r.record_title||'',r.transition_key,r.mode,r.status,r.approvals_count,r.required_approvals,r.rejections_count,r.due_at,r.overdue?'yes':'no'].map(csvEscape).join(','));
          }
          download('workflow-inbox.csv','\uFEFF'+lines.join('\r\n'),'text/csv;charset=utf-8');
        },'btn secondary'));
      }
      if(inboxActions.length)box.append(h('div',{class:'actions'},...inboxActions));
      if(!runs.length){
        box.append(empty('لا توجد طلبات موافقة متوازية مفتوحة حاليًا.'));
      }else{
        for(const run of runs){
          box.append(renderRunCard(run,base,status,loadInbox));
        }
      }
      inboxHost.append(box);
    }catch(err){if(active())feedback(status,errorText(err),true);}
  }

  async function loadPolicies(){
    const published=definitions.filter(d=>d.published_version);
    if(!published.length){policyHost.replaceChildren();return;}
    if(!selectedDef)selectedDef=published[0].id;
    const gen=++seq;
    try{
      const data=await api(base+'/definitions/'+encodeURIComponent(selectedDef)+'/workflow-policies');
      if(!active()||gen!==seq)return;
      policyHost.replaceChildren();
      const box=h('section',{class:'metadata-card'},h('h3',{},'سياسات الموافقات المتوازية لكل تعريف'));
      const defSel=selectField('التعريف',published.map(d=>[d.id,text(d.label,d.code)]),selectedDef);
      defSel.input.addEventListener('change',()=>{selectedDef=defSel.input.value;void loadPolicies();});
      box.append(defSel.node);
      const memberChoices=[['','المالك الافتراضي'],...(data.members||[]).map(m=>[m.user_id,m.name])];
      const roleChoices=[['','بدون دور تصعيد'],...(data.roles||[]).map(r=>[r.id,r.name_ar])];
      for(const p of data.policies||[]){
        const branchSummary=(p.branches||[]).map(b=>{
          const tags=[b.role_name_ar?'دور: '+b.role_name_ar:'',b.department_name_ar?'قسم: '+b.department_name_ar:''].filter(Boolean);
          return b.label_ar+(tags.length?' ('+tags.join(' · ')+')':'');
        }).join('، ');
        const escTarget=p.escalate_to_user_name||p.escalate_to_role_name_ar||'المالك';
        const editPolBtn=localButton('تعديل السياسة',()=>{
          const slaE=field('مهلة التصعيد SLA (بالساعات)','number',String(p.sla_hours||24),{required:true,min:1,max:720,step:1});
          const minE=field('الحد الأدنى للموافقات','number',String(p.min_approvals||1),{required:true,min:1,max:20,step:1});
          const escUE=selectField('تصعيد SLA إلى عضو',memberChoices,p.escalate_to_user_id||'');
          const escRE=selectField('تصعيد SLA إلى دور مخصص',roleChoices,p.escalate_to_role_id||'');
          const mNotice=statusNode(),saveB=h('button',{type:'submit',class:'btn'},'حفظ تعديلات السياسة');
          const mForm=h('form',{class:'metadata-ext-form',dir:'rtl'},slaE.node,...(p.mode!=='parallel_branches'?[minE.node]:[]),escUE.node,escRE.node,mNotice,saveB);
          const dlg=modal('تعديل سياسة الانتقال · '+p.transition_key,mForm);
          let mBusy=false;
          mForm.addEventListener('submit',async ev=>{
            ev.preventDefault();if(mBusy||!mForm.reportValidity())return;
            mBusy=true;saveB.disabled=true;
            try{
              const patchBody={
                sla_hours:Number(slaE.input.value||24),
                escalate_to_user_id:escUE.input.value||null,
                escalate_to_role_id:escRE.input.value||null,
                ...(p.mode!=='parallel_branches'?{min_approvals:Number(minE.input.value||1)}:{})
              };
              await api(base+'/definitions/'+encodeURIComponent(selectedDef)+'/workflow-policies/'+encodeURIComponent(p.id),patchBody,'PATCH');
              dlg.close();
              feedback(status,'تم تحديث سياسة الموافقات المتوازية بنجاح.');
              await loadPolicies();
            }catch(err){feedback(mNotice,errorText(err),true);}
            finally{mBusy=false;if(saveB.isConnected)saveB.disabled=false;}
          });
        },'btn secondary small');
        box.append(h('article',{class:'metadata-version'},
          h('h4',{},'انتقال: '+p.transition_key+' · '+(WF_MODE_LABELS[p.mode]||p.mode)),
          h('p',{class:'muted small'},'الموافقات المطلوبة: '+p.min_approvals+' · مهلة SLA: '+p.sla_hours+' ساعة · التصعيد إلى: '+escTarget+' · الفروع: '+branchSummary),
          ...(data.can_manage?[h('div',{class:'actions'},editPolBtn,localButton('إيقاف السياسة',async()=>{
            try{await api(base+'/definitions/'+encodeURIComponent(selectedDef)+'/workflow-policies/'+encodeURIComponent(p.id),undefined,'DELETE');await loadPolicies();}
            catch(err){feedback(status,errorText(err),true);}
          },'text-btn danger'))]:[])
        ));
      }
      if(data.can_manage&&(data.transitions||[]).length){
        const roleOpts=[['','أي عضو مخول'],...(data.roles||[]).map(r=>[r.id,r.name_ar+' ('+r.code+')'])];
        const deptOpts=[['','أي قسم'],...(data.departments||[]).map(d=>[d.id,d.name_ar+' ('+d.code+')'])];
        const memberOpts=[['','المالك الافتراضي'],...(data.members||[]).map(m=>[m.user_id,m.name])];
        const trSel=selectField('الانتقال المستهدف',(data.transitions||[]).map(t=>[t.key,text(t.label,t.key)+' ('+t.key+')']),data.transitions[0].key);
        const modeSel=selectField('نمط الموافقة',Object.entries(WF_MODE_LABELS),'quorum');
        const minF=field('الحد الأدنى للموافقات','number','2',{required:true,min:1,max:20,step:1});
        const slaF=field('مهلة التصعيد SLA (بالساعات)','number','24',{required:true,min:1,max:720,step:1});
        const escUserSel=selectField('تصعيد SLA إلى عضو (اختياري)',memberOpts,'');
        const escRoleSel=selectField('أو تصعيد SLA إلى دور مخصص (اختياري)',[['','بدون دور تصعيد'],...(data.roles||[]).map(r=>[r.id,r.name_ar])],'');
        const branchBox=h('div',{class:'metadata-card'},h('h4',{},'تخصيص الفروع المتوازية حسب الأقسام والأدوار المخصصة'));
        const branchRows=[];
        const branchList=h('div');
        function addBranchRow(defaultLabel=''){
          const lblF=field('اسم الفرع','text',defaultLabel,{maxlength:120});
          const rSel=selectField('الدور المخصص المطلوب',roleOpts,'');
          const dSel=selectField('القسم المرتبط',deptOpts,'');
          const row={lblF,rSel,dSel,node:null};
          const rmBtn=localButton('حذف الفرع',()=>{
            if(branchRows.length<=2)return;
            const i=branchRows.indexOf(row);
            if(i>=0){branchRows.splice(i,1);row.node.remove();}
          },'text-btn danger');
          row.node=h('div',{class:'metadata-grid'},lblF.node,rSel.node,dSel.node,rmBtn);
          branchRows.push(row);
          branchList.append(row.node);
        }
        addBranchRow('المراجعة المالية');
        addBranchRow('المراجعة الفنية');
        branchBox.append(branchList,localButton('+ إضافة فرع موافقة',()=>{if(branchRows.length<8)addBranchRow('فرع '+(branchRows.length+1));},'btn secondary small'));
        const syncBranchVisibility=()=>{branchBox.hidden=modeSel.input.value!=='parallel_branches';};
        modeSel.input.addEventListener('change',syncBranchVisibility);
        syncBranchVisibility();
        const submit=h('button',{type:'submit',class:'btn'},'حفظ سياسة الموافقات المتوازية');
        const form=h('form',{class:'metadata-ext-form'},
          h('h4',{},'إضافة سياسة موافقات متوازية'),
          h('div',{class:'metadata-grid'},trSel.node,modeSel.node,minF.node,slaF.node,escUserSel.node,escRoleSel.node),
          branchBox,submit
        );
        let busy=false;
        form.addEventListener('submit',async e=>{
          e.preventDefault();if(busy||!form.reportValidity())return;
          const mode=modeSel.input.value;
          const branches=mode==='parallel_branches'
            ?branchRows.map((row,i)=>({
              key:'branch_'+(i+1),
              label_ar:(row.lblF.input.value||'').trim()||('فرع '+(i+1)),
              min_approvals:1,
              role_id:row.rSel.input.value||null,
              department_id:row.dSel.input.value||null,
            }))
            :[];
          busy=true;submit.disabled=true;
          try{
            await api(base+'/definitions/'+encodeURIComponent(selectedDef)+'/workflow-policies',{
              transition_key:trSel.input.value,mode,min_approvals:Number(minF.input.value||2),
              sla_hours:Number(slaF.input.value||24),branches,
              escalate_to_user_id:escUserSel.input.value||null,
              escalate_to_role_id:escRoleSel.input.value||null,
            });
            feedback(status,'تم حفظ سياسة الموافقات المتوازية بنجاح.');
            await loadPolicies();
          }catch(err){feedback(status,errorText(err),true);}
          finally{busy=false;if(submit.isConnected)submit.disabled=false;}
        });
        box.append(form);
      }else if(!(data.transitions||[]).length){
        box.append(h('p',{class:'muted'},'أضف انتقال حالة واحدًا على الأقل في التعريف لربط سياسة موافقات متوازية به.'));
      }
      policyHost.append(box);
    }catch(err){if(active()&&gen===seq)feedback(status,errorText(err),true);}
  }

  void loadInbox();
  void loadPolicies();
  return{dispose(){disposed=true;root.remove();},get dirty(){return false;},refresh:()=>{void loadInbox();void loadPolicies();}};
}

function renderRunCard(run,base,statusEl,onRefresh){
  const card=h('article',{class:'metadata-version'},
    h('h4',{},(run.record_number?'سجل '+run.record_number+' · ':'')+run.transition_key+' · '+(WF_STATUS_LABELS[run.status]||run.status)+(run.overdue?' ⚠ متأخر':'')),
    h('p',{class:'muted small'},(WF_MODE_LABELS[run.mode]||run.mode)+' · الموافقات: '+run.approvals_count+'/'+run.required_approvals+' · الرفض: '+run.rejections_count+' · المهلة: '+when(run.due_at)),
    ...(run.reason?[h('p',{},'سبب الطلب: '+run.reason)]:[]),
    ...(run.escalated_at?[h('p',{class:'notice'},'تم التصعيد بتاريخ '+when(run.escalated_at)+' إلى: '+(run.escalated_to_label||run.escalated_to||'المالك'))]:[])
  );
  if((run.branch_progress||[]).length){
    const ul=h('ul',{class:'metadata-ext-list'});
    for(const b of run.branch_progress){
      const reqs=[b.role_name_ar?'الدور: '+b.role_name_ar:'',b.department_name_ar?'القسم: '+b.department_name_ar:''].filter(Boolean);
      const reqSuffix=reqs.length?' · ['+reqs.join(' / ')+']':'';
      const eligTag=b.eligible_to_vote===false?' · (غير مؤهل لهذا الفرع)':'';
      ul.append(h('li',{},h('strong',{},b.label_ar+': '),b.approvals+'/'+b.min_approvals+' موافقة'+(b.rejections?' · '+b.rejections+' رفض':'')+reqSuffix+eligTag));
    }
    card.append(ul);
  }
  if(run.can_vote){
    const allBranches=run.branch_progress||[{key:'main',label_ar:'الموافقة الرئيسية',eligible_to_vote:true}];
    const eligibleBranches=allBranches.filter(b=>b.eligible_to_vote!==false);
    const branches=eligibleBranches.length?eligibleBranches:allBranches;
    const bSel=selectField('الفرع',branches.map(b=>[b.key,b.label_ar]),branches[0].key);
    const dSel=selectField('القرار',[['approve','موافقة'],['reject','رفض']],'approve');
    const rIn=field('ملاحظة / سبب القرار','text','',{maxlength:500});
    const send=h('button',{type:'submit',class:'btn small'},'تسجيل التصويت');
    const vForm=h('form',{class:'metadata-inline-row'},...(branches.length>1?[bSel.node]:[]),dSel.node,rIn.node,send);
    let busy=false;
    vForm.addEventListener('submit',async e=>{
      e.preventDefault();if(busy)return;
      busy=true;send.disabled=true;
      try{
        const res=await api(base+'/workflows/'+encodeURIComponent(run.id)+'/vote',{
          branch_key:bSel.input.value,decision:dSel.input.value,reason:rIn.input.value.trim()
        });
        feedback(statusEl,res.transition_applied?'تم تسجيل التصويت وتطبيق الانتقال على السجل تلقائيًا.':'تم تسجيل التصويت بنجاح.');
        await onRefresh();
      }catch(err){feedback(statusEl,errorText(err),true);}
      finally{busy=false;if(send.isConnected)send.disabled=false;}
    });
    card.append(vForm);
  }else if(run.status==='open'||run.status==='escalated'){
    card.append(h('p',{class:'muted small'},'لا توجد فروع مؤهلة لتصويتك على هذا المسار (يتطلب دورًا مخصصًا أو قسمًا محددًا أو مراجعًا مستقلًا عن المنشئ).'));
  }
  if(run.can_cancel){
    card.append(localButton('إلغاء المسار',async()=>{
      const reason=window.prompt('سبب إلغاء مسار الموافقة:');
      if(!reason||!reason.trim())return;
      try{await api(base+'/workflows/'+encodeURIComponent(run.id)+'/cancel',{reason:reason.trim()});await onRefresh();}
      catch(err){feedback(statusEl,errorText(err),true);}
    },'text-btn danger'));
  }
  return card;
}

// =====================================================================
// Record Detail Panels: Computed Values, Private Attachments & Workflows
// =====================================================================
export function renderRecordComputedCard({base,recordId,isActive=()=>true}){
  const box=h('section',{class:'metadata-card',hidden:true},h('h3',{},'القيم المحسوبة تلقائيًا'));
  const grid=h('div',{class:'metadata-summary'});
  box.append(grid);
  api(base+'/records/'+encodeURIComponent(recordId)+'/computed').then(res=>{
    if(!isActive()||!box.isConnected)return;
    const items=res.computed||[];
    if(!items.length)return;
    box.hidden=false;
    grid.replaceChildren(...items.map(c=>h('div',{class:'metadata-stat'},h('strong',{},(c.value??'—')+(c.unit?' '+c.unit:'')),h('span',{},c.label_ar))));
  }).catch(()=>{});
  return box;
}

export function renderRecordAttachmentsPanel({base,recordId,isActive=()=>true}){
  const box=h('section',{class:'metadata-card'},h('h3',{},'المرفقات الخاصة بالسجل'));
  const status=statusNode(),list=h('div'),uploadHost=h('div');
  box.append(status,list,uploadHost);

  async function load(){
    try{
      const res=await api(base+'/records/'+encodeURIComponent(recordId)+'/attachments');
      if(!isActive()||!box.isConnected)return;
      const items=res.attachments||[];
      list.replaceChildren();
      if(!items.length){
        list.append(h('p',{class:'muted small'},'لا توجد مرفقات محفوظة لهذا السجل.'));
      }else{
        for(const att of items){
          const row=h('div',{class:'metadata-inline-row'},
            h('span',{},att.filename+' ('+Math.max(1,Math.round(att.size_bytes/1024))+' KB · '+att.content_type+')'),
            localButton('تنزيل آمن',async()=>{
              try{
                const resp=await apiFile(base+'/records/'+encodeURIComponent(recordId)+'/attachments/'+encodeURIComponent(att.id)+'/download',undefined,false,'GET');
                const blob=await resp.blob();
                if(!isActive())return;
                const url=URL.createObjectURL(blob),a=h('a',{href:url,download:att.filename});
                a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
              }catch(err){feedback(status,errorText(err),true);}
            },'btn secondary small'),
            ...(res.can_upload?[localButton('حذف',async()=>{
              if(!confirm('حذف المرفق '+att.filename+'؟'))return;
              try{await api(base+'/records/'+encodeURIComponent(recordId)+'/attachments/'+encodeURIComponent(att.id),undefined,'DELETE');await load();}
              catch(err){feedback(status,errorText(err),true);}
            },'text-btn danger')]:[])
          );
          list.append(row);
        }
      }
      uploadHost.replaceChildren();
      if(res.can_upload){
        const fileInput=h('input',{type:'file','aria-label':'اختيار ملف مرفق',accept:'.pdf,.png,.jpg,.jpeg,.txt,.csv,.xlsx'});
        const upBtn=localButton('رفع المرفق الخاص',async()=>{
          const file=fileInput.files?.[0];
          if(!file){feedback(status,'اختر ملفًا أولًا (PDF/PNG/JPEG/TXT/CSV/XLSX حتى 5 ميغابايت).',true);return;}
          const ctype=file.type||'application/octet-stream';
          const qs=new URLSearchParams({filename:file.name,content_type:ctype,field_key:'attachment'});
          feedback(status,'جارٍ رفع المرفق والتحقق من سلامته…');
          try{
            await apiFile(base+'/records/'+encodeURIComponent(recordId)+'/attachments?'+qs.toString(),file,false,'POST');
            fileInput.value='';
            feedback(status,'تم حفظ المرفق الخاص بنجاح.');
            await load();
          }catch(err){feedback(status,errorText(err),true);}
        },'btn secondary');
        uploadHost.append(h('div',{class:'metadata-inline-row'},fileInput,upBtn),h('p',{class:'muted small'},'استخدام مرفقات المساحة: '+Math.round((res.tenant_attachments_bytes||0)/1024)+' KB · الحد الأقصى للملف 5 MB.'));
      }
    }catch(err){if(isActive()&&box.isConnected)feedback(status,errorText(err),true);}
  }
  void load();
  return box;
}

export function renderRecordWorkflowsPanel({base,recordId,isActive=()=>true,onTransitionApplied=()=>{}}){
  const box=h('section',{class:'metadata-card'},h('h3',{},'سير الموافقات المتوازية والتصويت'));
  const status=statusNode(),body=h('div');
  box.append(status,body);

  async function load(){
    try{
      const res=await api(base+'/records/'+encodeURIComponent(recordId)+'/workflows');
      if(!isActive()||!box.isConnected)return;
      body.replaceChildren();
      const policies=res.policies||[],runs=res.runs||[];
      if(!policies.length&&!runs.length){
        body.append(h('p',{class:'muted small'},'لا توجد سياسات موافقات متوازية مفعّلة لهذا التعريف.'));
        return;
      }
      const hasOpen=runs.some(r=>r.status==='open'||r.status==='escalated');
      if(policies.length&&!hasOpen){
        const pSel=selectField('بدء مسار موافقات متوازي',policies.map(p=>[p.id,p.transition_key+' · '+(WF_MODE_LABELS[p.mode]||p.mode)+' ('+p.min_approvals+')']),policies[0].id);
        const rIn=field('سبب بدء المسار','text','',{maxlength:500});
        const startBtn=h('button',{type:'submit',class:'btn secondary'},'إطلاق مسار الموافقات');
        const form=h('form',{class:'metadata-inline-row'},pSel.node,rIn.node,startBtn);
        let busy=false;
        form.addEventListener('submit',async e=>{
          e.preventDefault();if(busy)return;
          busy=true;startBtn.disabled=true;
          try{
            await api(base+'/records/'+encodeURIComponent(recordId)+'/workflows',{policy_id:pSel.input.value,reason:rIn.input.value.trim()});
            feedback(status,'تم إطلاق مسار الموافقات المتوازي بنجاح.');
            await load();
          }catch(err){feedback(status,errorText(err),true);}
          finally{busy=false;if(startBtn.isConnected)startBtn.disabled=false;}
        });
        body.append(form);
      }
      for(const run of runs){
        body.append(renderRunCard(run,base,status,async()=>{await load();onTransitionApplied();}));
      }
    }catch(err){if(isActive()&&box.isConnected)feedback(status,errorText(err),true);}
  }
  void load();
  return box;
}
