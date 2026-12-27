import {api,button,check,field,h,modal,msg,selectField} from './ui.mjs';

const CAP_LABELS={
  'records.read':'قراءة السجلات',
  'records.create':'إنشاء السجلات',
  'records.update':'تعديل السجلات',
  'records.transition':'تنفيذ انتقالات الحالة',
  'records.approve':'المشاركة في الاعتماد والموافقات',
  'records.export':'تصدير السجلات CSV',
  'records.import':'استيراد دفعات السجلات',
  'records.attachments':'إدارة المرفقات الخاصة',
  'analytics.view':'عرض التجميعات والتحليلات',
  'workflows.escalate':'متابعة وتصعيد الموافقات',
  'finance.review_drafts':'مراجعة المسودات المالية والضريبية',
  'department.manage':'تنسيق القسم والوحدة التنظيمية'
};

export async function renderDepartmentsRolesPanel(host,tenantId,{embedded=false}={}){
  const base='/api/account/tenants/'+encodeURIComponent(tenantId);
  const root=h('section',{class:embedded?'metadata-ext-panel':'access-form',dir:'rtl'});
  const status=h('p',{role:'status','aria-live':'polite',class:'metadata-status'});
  const body=h('div');
  if(!embedded){
    root.append(
      h('a',{href:'/account/tenants/'+encodeURIComponent(tenantId),class:'text-btn'},'العودة إلى المساحة'),
      h('h1',{},'الأقسام والأدوار المخصصة'),
      h('p',{class:'notice'},'تُعرَّف الأقسام وأدوار الأعمال محليًا داخل المساحة لتنظيم فرق العمل والموافقات. لا تغيّر هذه الأدوار حسابات الدخول أو كلمات المرور أو أدوار المنصة الأساسية.')
    );
  }else{
    root.append(
      h('h2',{},'الأقسام والأدوار المخصصة للمساحة'),
      h('p',{class:'muted'},'إدارة الوحدات التنظيمية وأدوار الأعمال المحلية وتعيين الأعضاء عليها.')
    );
  }
  root.append(status,body);
  host.replaceChildren(root);

  let disposed=false,seq=0;
  const active=()=>!disposed&&root.isConnected;
  const setStatus=(text,isError=false)=>{status.textContent=text;status.setAttribute('role',isError?'alert':'status');status.classList.toggle('is-error',isError);};

  async function load(){
    const gen=++seq;
    setStatus('جارٍ تحميل الأقسام والأدوار…');
    try{
      const [deptRes,roleRes,myRes]=await Promise.all([
        api(base+'/departments'),
        api(base+'/business-roles'),
        api(base+'/business-roles/me')
      ]);
      if(!active()||gen!==seq)return;
      setStatus('');
      draw(deptRes,roleRes,myRes);
    }catch(err){
      if(active()&&gen===seq)setStatus(msg(err),true);
    }
  }

  function draw(deptRes,roleRes,myRes){
    body.replaceChildren();
    const departments=deptRes.departments||[];
    const members=deptRes.members||[];
    const roles=roleRes.roles||[];
    const canManageDepts=Boolean(deptRes.can_manage);
    const canManageRoles=Boolean(roleRes.can_manage);

    function openEditDeptModal(d){
      const arF=field('اسم القسم (عربي)','text',d.name_ar,{required:true,maxlength:120});
      const enF=field('اسم القسم (English)','text',d.name_en,{required:true,maxlength:120,dir:'ltr'});
      const parentOpts=[['','قسم رئيسي'],...departments.filter(x=>x.id!==d.id&&x.active).map(x=>[x.id,x.name_ar])];
      const pSel=selectField('القسم الأب',parentOpts,d.parent_id||'');
      const hSel=selectField('رئيس القسم',[['','بدون تحديد'],...members.map(m=>[m.user_id,m.name])],d.head_user_id||'');
      const errP=h('p',{role:'alert',class:'metadata-status is-error'});
      const saveBtn=h('button',{type:'submit',class:'btn'},'حفظ تعديلات القسم');
      const mForm=h('form',{class:'metadata-ext-form',dir:'rtl'},arF.node,enF.node,pSel.node,hSel.node,errP,saveBtn);
      const dlg=modal('تعديل القسم · '+d.name_ar,mForm);
      let busy=false;
      mForm.addEventListener('submit',async e=>{
        e.preventDefault();if(busy||!mForm.reportValidity())return;
        busy=true;saveBtn.disabled=true;errP.textContent='';
        try{
          await api(base+'/departments/'+encodeURIComponent(d.id),{
            name_ar:arF.input.value.trim(),
            name_en:enF.input.value.trim(),
            parent_id:pSel.input.value||null,
            head_user_id:hSel.input.value||null
          },'PATCH');
          dlg.close();
          setStatus('تم تحديث القسم بنجاح.');
          await load();
        }catch(err){errP.textContent=msg(err);}
        finally{busy=false;if(saveBtn.isConnected)saveBtn.disabled=false;}
      });
    }

    function openEditRoleModal(r){
      const arF=field('اسم الدور (عربي)','text',r.name_ar,{required:true,maxlength:120});
      const enF=field('اسم الدور (English)','text',r.name_en,{required:true,maxlength:120,dir:'ltr'});
      const dSel=selectField('القسم المرتبط',[['','على مستوى المساحة'],...departments.filter(x=>x.active).map(x=>[x.id,x.name_ar])],r.department_id||'');
      const selected=new Set(r.capabilities||[]);
      const capGroup=h('fieldset',{class:'metadata-options'},h('legend',{},'صلاحيات الدور المحلي'));
      for(const cap of (roleRes.available_capabilities||Object.keys(CAP_LABELS))){
        const c=check(CAP_LABELS[cap]||cap,selected.has(cap));
        c.input.addEventListener('change',()=>{c.input.checked?selected.add(cap):selected.delete(cap);});
        capGroup.append(c.node);
      }
      const errP=h('p',{role:'alert',class:'metadata-status is-error'});
      const saveBtn=h('button',{type:'submit',class:'btn'},'حفظ تعديلات الدور');
      const mForm=h('form',{class:'metadata-ext-form',dir:'rtl'},arF.node,enF.node,dSel.node,capGroup,errP,saveBtn);
      const dlg=modal('تعديل الدور · '+r.name_ar,mForm,true);
      let busy=false;
      mForm.addEventListener('submit',async e=>{
        e.preventDefault();if(busy||!mForm.reportValidity())return;
        if(!selected.size){errP.textContent='اختر صلاحية واحدة على الأقل.';return;}
        busy=true;saveBtn.disabled=true;errP.textContent='';
        try{
          await api(base+'/business-roles/'+encodeURIComponent(r.id),{
            name_ar:arF.input.value.trim(),
            name_en:enF.input.value.trim(),
            department_id:dSel.input.value||null,
            capabilities:[...selected]
          },'PATCH');
          dlg.close();
          setStatus('تم تحديث الدور المخصص بنجاح.');
          await load();
        }catch(err){errP.textContent=msg(err);}
        finally{busy=false;if(saveBtn.isConnected)saveBtn.disabled=false;}
      });
    }

    // 1. My roles & effective capabilities
    const myBox=h('section',{class:'metadata-card'},h('h3',{},'أدواري وأقسامي الحالية'));
    if(myRes.owner)myBox.append(h('p',{class:'notice'},'أنت مالك المساحة وتمتلك صلاحية إدارة الأقسام والأدوار المخصصة.'));
    if((myRes.roles||[]).length){
      const ul=h('ul',{class:'metadata-ext-list'});
      for(const r of myRes.roles){
        ul.append(h('li',{},h('strong',{},r.name_ar+' ('+r.code+')'),r.department_name_ar?' · القسم: '+r.department_name_ar:'',h('div',{class:'metadata-chip-row'},...(r.capabilities||[]).map(c=>h('span',{class:'metadata-badge'},CAP_LABELS[c]||c)))));
      }
      myBox.append(ul);
    }else{
      myBox.append(h('p',{class:'muted'},'لم يُسند إليك دور أعمال مخصص حتى الآن.'));
    }
    body.append(myBox);

    // 2. Departments section
    const deptBox=h('section',{class:'metadata-card'},h('h3',{},'الأقسام والوحدات التنظيمية ('+departments.length+')'));
    if(!departments.length){
      deptBox.append(h('p',{class:'muted'},'لا توجد أقسام مضافة بعد.'));
    }else{
      const byId=new Map(departments.map(d=>[d.id,d]));
      const tbl=h('table',{class:'metadata-table'},
        h('thead',{},h('tr',{},h('th',{},'الرمز'),h('th',{},'الاسم'),h('th',{},'القسم الأب'),h('th',{},'رئيس القسم'),h('th',{},'الحالة'),...(canManageDepts?[h('th',{},'إجراءات')]:[]))),
        h('tbody',{},...departments.map(d=>{
          const parent=d.parent_id?byId.get(d.parent_id):null;
          const actions=canManageDepts?[h('td',{},
            button('تعديل',()=>openEditDeptModal(d),'btn secondary small'),
            ' ',
            button(d.active?'تعطيل':'تفعيل',async()=>{
              try{await api(base+'/departments/'+encodeURIComponent(d.id),{active:!d.active},'PATCH');await load();}
              catch(err){setStatus(msg(err),true);}
            },'btn secondary small'),
            ' ',
            button('حذف',async()=>{
              if(!confirm('حذف القسم '+d.name_ar+'؟ ستُفك ارتباطاته بالأدوار والأقسام الفرعية فقط.'))return;
              try{await api(base+'/departments/'+encodeURIComponent(d.id),undefined,'DELETE');await load();}
              catch(err){setStatus(msg(err),true);}
            },'text-btn danger')
          )]:[];
          return h('tr',{},h('td',{dir:'ltr'},d.code),h('td',{},d.name_ar+' / '+d.name_en),h('td',{},parent?parent.name_ar:'—'),h('td',{},d.head_name||'—'),h('td',{},d.active?'نشط':'معطّل'),...actions);
        }))
      );
      deptBox.append(h('div',{class:'table-wrap'},tbl));
    }

    if(canManageDepts){
      const dCode=field('رمز القسم (إنجليزي صغير)','text','',{required:true,maxlength:48,pattern:'[a-z][a-z0-9_\\-]{0,47}',dir:'ltr'});
      const dAr=field('اسم القسم (عربي)','text','',{required:true,maxlength:120});
      const dEn=field('اسم القسم (English)','text','',{required:true,maxlength:120,dir:'ltr'});
      const dParent=selectField('القسم الأب (اختياري)',[['','قسم رئيسي'],...departments.filter(d=>d.active).map(d=>[d.id,d.name_ar])],'');
      const dHead=selectField('رئيس القسم (اختياري)',[['','بدون تحديد'],...members.map(m=>[m.user_id,m.name])],'');
      const dSubmit=h('button',{type:'submit',class:'btn'},'إضافة قسم جديد');
      const dForm=h('form',{class:'metadata-ext-form'},h('h4',{},'إنشاء قسم جديد'),h('div',{class:'metadata-grid'},dCode.node,dAr.node,dEn.node,dParent.node,dHead.node),dSubmit);
      let dBusy=false;
      dForm.addEventListener('submit',async e=>{
        e.preventDefault();if(dBusy||!dForm.reportValidity())return;
        dBusy=true;dSubmit.disabled=true;
        try{
          await api(base+'/departments',{
            code:dCode.input.value.trim(),name_ar:dAr.input.value.trim(),name_en:dEn.input.value.trim(),
            ...(dParent.input.value?{parent_id:dParent.input.value}:{}),
            ...(dHead.input.value?{head_user_id:dHead.input.value}:{})
          });
          setStatus('تم إنشاء القسم بنجاح.');
          await load();
        }catch(err){setStatus(msg(err),true);}
        finally{dBusy=false;if(dSubmit.isConnected)dSubmit.disabled=false;}
      });
      deptBox.append(dForm);
    }
    body.append(deptBox);

    // 3. Custom Business Roles & Member Assignments
    const roleBox=h('section',{class:'metadata-card'},h('h3',{},'الأدوار المخصصة وتعيين الأعضاء ('+roles.length+')'));
    if(!roles.length){
      roleBox.append(h('p',{class:'muted'},'لا توجد أدوار أعمال مخصصة بعد.'));
    }else{
      for(const r of roles){
        const card=h('article',{class:'metadata-version'},
          h('h4',{},r.name_ar+' ('+r.code+')'+(r.active?'':' · معطّل')),
          h('p',{class:'muted small'},r.name_en+(r.department_name_ar?' · القسم: '+r.department_name_ar:' · على مستوى المساحة')),
          h('div',{class:'metadata-chip-row'},...(r.capabilities||[]).map(c=>h('span',{class:'metadata-badge'},CAP_LABELS[c]||c)))
        );
        const assigns=r.assignments||[];
        if(assigns.length){
          const aList=h('ul',{class:'metadata-ext-list'});
          for(const a of assigns){
            aList.append(h('li',{},
              h('span',{},a.user_name+(a.department_name_ar?' · '+a.department_name_ar:'')),
              ...(canManageRoles?[' ',button('سحب الدور',async()=>{
                try{await api(base+'/business-roles/assignments/'+encodeURIComponent(a.id),undefined,'DELETE');await load();}
                catch(err){setStatus(msg(err),true);}
              },'text-btn danger')]:[])
            ));
          }
          card.append(h('p',{class:'muted small'},'الأعضاء المعيّنون ('+assigns.length+'):'),aList);
        }else{
          card.append(h('p',{class:'muted small'},'لا يوجد أعضاء معيّنون على هذا الدور.'));
        }
        if(canManageRoles&&r.active&&members.length){
          const uSel=selectField('تعيين عضو على الدور',[['','اختر عضوًا'],...members.map(m=>[m.user_id,m.name])],'');
          const depSel=selectField('نطاق القسم (اختياري)',[['','نطاق الدور الافتراضي'],...departments.filter(d=>d.active).map(d=>[d.id,d.name_ar])],r.department_id||'');
          const assignBtn=h('button',{type:'submit',class:'btn secondary small'},'تعيين العضو');
          const aForm=h('form',{class:'metadata-inline-row'},uSel.node,depSel.node,assignBtn);
          let aBusy=false;
          aForm.addEventListener('submit',async e=>{
            e.preventDefault();if(aBusy||!uSel.input.value)return;
            aBusy=true;assignBtn.disabled=true;
            try{
              await api(base+'/business-roles/'+encodeURIComponent(r.id)+'/assignments',{
                user_id:uSel.input.value,...(depSel.input.value?{department_id:depSel.input.value}:{})
              });
              setStatus('تم تعيين العضو على الدور بنجاح.');
              await load();
            }catch(err){setStatus(msg(err),true);}
            finally{aBusy=false;if(assignBtn.isConnected)assignBtn.disabled=false;}
          });
          card.append(aForm);
        }
        if(canManageRoles){
          card.append(h('div',{class:'actions'},
            button('تعديل الدور',()=>openEditRoleModal(r),'btn secondary small'),
            button(r.active?'تعطيل الدور':'تفعيل الدور',async()=>{
              try{await api(base+'/business-roles/'+encodeURIComponent(r.id),{active:!r.active},'PATCH');await load();}
              catch(err){setStatus(msg(err),true);}
            },'btn secondary small'),
            button('حذف الدور',async()=>{
              if(!confirm('حذف الدور '+r.name_ar+' وسحب تعييناته؟'))return;
              try{await api(base+'/business-roles/'+encodeURIComponent(r.id),undefined,'DELETE');await load();}
              catch(err){setStatus(msg(err),true);}
            },'text-btn danger')
          ));
        }
        roleBox.append(card);
      }
    }

    if(canManageRoles){
      const rCode=field('رمز الدور (إنجليزي صغير)','text','',{required:true,maxlength:48,pattern:'[a-z][a-z0-9_\\-]{0,47}',dir:'ltr'});
      const rAr=field('اسم الدور (عربي)','text','',{required:true,maxlength:120});
      const rEn=field('اسم الدور (English)','text','',{required:true,maxlength:120,dir:'ltr'});
      const rDept=selectField('القسم المرتبط (اختياري)',[['','على مستوى المساحة'],...departments.filter(d=>d.active).map(d=>[d.id,d.name_ar])],'');
      const selectedCaps=new Set(['records.read']);
      const capGroup=h('fieldset',{class:'metadata-options'},h('legend',{},'صلاحيات الدور المحلي (اختر واحدة على الأقل)'));
      for(const cap of (roleRes.available_capabilities||Object.keys(CAP_LABELS))){
        const c=check(CAP_LABELS[cap]||cap,selectedCaps.has(cap));
        c.input.addEventListener('change',()=>{c.input.checked?selectedCaps.add(cap):selectedCaps.delete(cap);});
        capGroup.append(c.node);
      }
      const rSubmit=h('button',{type:'submit',class:'btn'},'إنشاء دور مخصص');
      const rForm=h('form',{class:'metadata-ext-form'},h('h4',{},'إنشاء دور أعمال مخصص'),h('div',{class:'metadata-grid'},rCode.node,rAr.node,rEn.node,rDept.node),capGroup,rSubmit);
      let rBusy=false;
      rForm.addEventListener('submit',async e=>{
        e.preventDefault();if(rBusy||!rForm.reportValidity())return;
        if(!selectedCaps.size){setStatus('اختر صلاحية واحدة على الأقل للدور.',true);return;}
        rBusy=true;rSubmit.disabled=true;
        try{
          await api(base+'/business-roles',{
            code:rCode.input.value.trim(),name_ar:rAr.input.value.trim(),name_en:rEn.input.value.trim(),
            capabilities:[...selectedCaps],...(rDept.input.value?{department_id:rDept.input.value}:{})
          });
          setStatus('تم إنشاء الدور المخصص بنجاح.');
          await load();
        }catch(err){setStatus(msg(err),true);}
        finally{rBusy=false;if(rSubmit.isConnected)rSubmit.disabled=false;}
      });
      roleBox.append(rForm);
    }
    body.append(roleBox);
  }

  await load();
  return {dispose(){disposed=true;root.remove();},get dirty(){return false;},refresh:load};
}

export async function tenantDepartmentsRolesPage(main,tenantId){
  document.title='الأقسام والأدوار المخصصة | إيفنتنا';
  return renderDepartmentsRolesPanel(main,tenantId,{embedded:false});
}
