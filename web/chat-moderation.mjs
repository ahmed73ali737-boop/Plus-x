import {api,button,check,field,h,modal,msg,newRequestKey,selectField} from './ui.mjs';

const states={pending:'بانتظار المراجعة',hidden:'مخفية',appealed:'اعتراض بانتظار المراجعة',dismissed:'أُغلق البلاغ دون إخفاء',restored:'أُعيد إظهار الرسالة'};
const reasons=[['abuse','إساءة'],['spam','رسائل مزعجة'],['privacy','خصوصية'],['mistake','خطأ في القرار'],['other','سبب آخر']];
const actionLabels={hide:'إخفاء الرسالة',dismiss:'إغلاق البلاغ دون إخفاء',restore:'استعادة الظهور',uphold:'تثبيت الإخفاء بعد الاعتراض'};
const grantStates={active:'تفويض سارٍ',expired:'انتهت المدة',revoked:'أُلغي التفويض',invalidated:'توقّف بسبب تغيّر الملكية أو العضوية أو الموافقة أو مرحلة المراجعة'};
const errors={
  CHAT_REPORT_CONSENT_REQUIRED:'اقرأ نطاق المشاركة ووافق عليه قبل إرسال البلاغ.',
  CHAT_REPORT_EXISTS:'سبق أن أبلغت عن هذه الرسالة. راجع حالة بلاغاتك.',
  CHAT_MODERATION_CONFLICT:'تغيّر البلاغ أو ظهور الرسالة. حدّث الحالة وراجع القرار قبل المحاولة.',
  CHAT_MODERATION_STATE:'هذا الإجراء لم يعد متاحًا للحالة الحالية.',
  CHAT_REPORT_NOT_FOUND:'البلاغ غير متاح في نطاق صلاحيتك أو انتهى تفويضك.',
  CHAT_MODERATION_REASON_INVALID:'اختر السبب وأكمل تفسيره.',CHAT_MESSAGE_NOT_FOUND:'الرسالة غير متاحة لهذا الإجراء.',
  CHAT_TEXT_INVALID:'أكمل السبب بنص لا يتجاوز ألف حرف.',CHAT_REPORT_INVALID:'راجع بيانات البلاغ ونطاق الموافقة.',
  CHAT_MODERATION_INVALID:'راجع بيانات القرار ثم أعد تحميل البلاغ.',CHAT_MODERATION_ACTION_INVALID:'اختر إجراءً متاحًا لهذه الحالة.',
  CHAT_MODERATION_REVISION_INVALID:'أعد تحميل الحالة قبل تسجيل القرار.',CHAT_REPORT_STATUS_INVALID:'اختر حالة بلاغ من القائمة.',
  CHAT_REPLAY_CONFLICT:'تغيّرت بيانات المحاولة السابقة؛ حدّث الحالة قبل إعادة الطلب.',
  CHAT_REVIEWER_CONSENT_REQUIRED:'موافقة المبلّغ الحالية للمالك فقط. يمكن للمبلّغ اختيار المراجعة المفوضة من «حالة بلاغاتي»؛ لا يغيّرها المالك نيابة عنه.',
  CHAT_APPEAL_CONSENT_REQUIRED:'نص الاعتراض للمالك فقط. يمكن لمؤلفه تحديث نطاقه من «القرار والاعتراض» قبل إسناده إلى مراجع مستقل.',
  CHAT_REVIEWER_CONFLICT_OF_INTEREST:'لا يمكن لمؤلف الرسالة أو المبلّغ اتخاذ قرار في هذا البلاغ. يلزم عضو مستقل وموافقة تسمح بتفويضه.',
  CHAT_APPEAL_INDEPENDENT_REVIEW_REQUIRED:'من اتخذ قرارًا سابقًا لا يحسم الاعتراض عليه. عيّن مراجعًا مستقلًا بعد اكتمال موافقة المبلّغ ومؤلف الاعتراض.',
  CHAT_APPEAL_REVIEW_CLOSED:'انتهت مراجعة هذا الاعتراض. يبقى الاطلاع المحدد متاحًا حتى انتهاء التفويض أو إلغائه، دون قرار جديد بهذا التفويض.',
  CHAT_REVIEWER_SCOPE_CHANGED:'تغيّرت مرحلة المراجعة. حدّث البلاغ لاختيار نطاق البلاغ أو الاعتراض الحالي.',
  CHAT_REVIEWER_GRANT_EXISTS:'يوجد تفويض سارٍ لهذا البلاغ. ألغِه قبل تعيين مراجع آخر.',
  CHAT_REVIEWER_GRANT_INVALID:'اختر عضوًا مؤهلًا ومدة من 15 إلى 1440 دقيقة ثم حدّث البلاغ.',
  CHAT_REVIEWER_SELF_ASSIGNMENT:'صلاحية المالك لا تحتاج إلى تفويض لنفسه. اختر عضوًا مستقلًا.',
  CHAT_REVIEWER_AUTHORITY_CHANGED:'تغيّرت صلاحية هذه المحاولة أو العضوية أو الملكية. أعد تحميل الحالة؛ لا تعيد المحاولة تفويضًا قديمًا.',
  CHAT_REVIEWER_GRANT_NOT_FOUND:'التفويض غير متاح لهذا البلاغ.',CHAT_REVIEWER_GRANT_REVOKED:'سبق إلغاء هذا التفويض. حدّث الحالة.',
};
const friendly=error=>errors[error?.message]||msg(error);
const base=tenantId=>'/api/account/tenants/'+encodeURIComponent(tenantId)+'/chat';
const roomPath=(tenantId,roomId)=>base(tenantId)+'/rooms/'+encodeURIComponent(roomId);
const reviewPath=(tenantId,id)=>base(tenantId)+'/moderation/'+encodeURIComponent(id);
const stamp=value=>new Date(value).toLocaleString('ar');
const scopeName=scope=>scope==='appeal'?'اعتراض واحد على هذا البلاغ':'هذا البلاغ وحده';
const consentName=consent=>consent?.delegation_allowed?'المالك ومراجعون مفوضون لهذا البلاغ':'المالك فقط';

function scopedModal(title,body,isCurrent,wide=false){
  const dialog=modal(title,body,wide),timer=setInterval(()=>{if(!isCurrent())dialog.close();},1000);
  dialog.addEventListener('close',()=>clearInterval(timer),{once:true});
  return dialog;
}

function consentControls(policy,{kind='report',version=policy.owner_only_policy.version}={}){
  const ownerVersion=policy.owner_only_policy.version;
  const scope=selectField(kind==='appeal'?'من يراجع الاعتراض؟':'من يراجع البلاغ؟',[
    [ownerVersion,'مالك المساحة فقط'],[policy.version,'المالك ومراجع مفوض لهذا البلاغ بمدة محددة'],
  ],version);
  const notice=h('p'),accepted=check('قرأت نطاق المشاركة المحدد وأوافق عليه.',false);
  const refresh=()=>{
    notice.textContent=kind==='appeal'?policy.appeal_notices[scope.input.value]:
      (scope.input.value===policy.version?policy.notice:policy.owner_only_policy.notice);
    accepted.input.checked=false;
  };
  refresh();scope.input.addEventListener('change',refresh);
  return {scope,accepted,node:h('div',{class:'editor'},scope.node,notice,accepted.node)};
}

function changeConsentDialog({title,policy,kind,version,path,revision,isCurrent,onChange}){
  const consent=consentControls(policy,{kind,version}),status=h('p',{role:'status'});
  const form=h('form',{class:'editor'},h('p',{},'يحفظ هذا الطلب موافقة جديدة صريحة. تبقى النسخة الأصلية وسجل الموافقات والقرارات محفوظة. تتوقف التفويضات المرتبطة بالموافقة السابقة، ولا تُسحب النسخ المستلمة سابقًا.'),consent.node,status);
  const dialog=scopedModal(title,form,isCurrent);let key=newRequestKey();
  form.addEventListener('input',()=>{key=newRequestKey();});
  form.append(button('حفظ نطاق المشاركة',async()=>{
    if(!isCurrent()){dialog.close();return;}
    if(!consent.accepted.input.checked){status.textContent='اقرأ نطاق المشاركة المحدد ووافق عليه صراحةً.';return;}
    try{
      await api(path,{request_key:key,consent:true,consent_version:consent.scope.input.value,expected_revision:revision});
      dialog.close();if(isCurrent())await onChange();
    }catch(error){status.textContent=friendly(error);if([401,403,404].includes(error.status))dialog.close();}
  }));
}

async function showAuthorAppealScopes({path,isCurrent}){
  const rows=h('div'),status=h('p',{role:'status'}),body=h('div',{class:'editor'},status,rows);
  const dialog=scopedModal('اعتراضاتي على هذه الرسالة',body,isCurrent);
  let offset=0,generation=0;
  const more=button('اعتراضات إضافية',()=>load(false),'btn secondary');body.append(more);
  async function load(reset=true){
    const requested=++generation;
    try{
      const result=await api(path+'/appeals?offset='+(reset?0:offset)+'&limit=30');
      if(!isCurrent()||!dialog.isConnected){dialog.close();return;}if(requested!==generation)return;
      if(reset){offset=0;rows.replaceChildren();}status.textContent='';
      for(const appeal of result.appeals){
        const card=h('article',{class:'card'},h('strong',{},states[appeal.state]),
          h('p',{},'نطاق نص الاعتراض: '+consentName(appeal.consent)),h('small',{},stamp(appeal.appealed_at)));
        if(appeal.can_change)card.append(button('تغيير نطاق هذا الاعتراض',()=>changeConsentDialog({
          title:'نطاق مشاركة الاعتراض',policy:result.policy,kind:'appeal',version:appeal.consent.version,
          path:path+'/appeals/'+encodeURIComponent(appeal.report_id)+'/consent',revision:appeal.revision,
          isCurrent:()=>isCurrent()&&dialog.isConnected,onChange:()=>load(),
        }),'btn secondary'));
        else card.append(h('p',{},'الموافقة مرتبطة بعضوية سابقة؛ لا تنتقل صلاحية تغييرها عند الانضمام من جديد.'));
        rows.append(card);
      }
      if(reset&&!result.appeals.length)rows.append(h('p',{},'لا توجد اعتراضات محفوظة لهذه الرسالة.'));
      offset+=result.appeals.length;more.hidden=!result.has_more;
    }catch(error){if(requested===generation)status.textContent=friendly(error);}
  }
  await load();
}

export function messageModerationActions({tenantId,roomId,message,userId,isCurrent=()=>true,onChange=()=>{}}){
  const controls=h('div',{class:'actions'});
  if(!message.hidden){
    controls.append(button('الإبلاغ عن هذه الرسالة',async()=>{
      const policy=await api(base(tenantId)+'/moderation/policy');if(!isCurrent())return;
      const code=selectField('نوع البلاغ',reasons,'other'),reason=field('سبب البلاغ','textarea','',{required:true,maxlength:1000});
      const consent=consentControls(policy),status=h('p',{role:'status'});
      const form=h('form',{class:'editor'},h('blockquote',{},message.body),code.node,reason.node,consent.node,status);
      let key=newRequestKey();form.addEventListener('input',()=>{key=newRequestKey();});
      const dialog=scopedModal('بلاغ عن رسالة محددة',form,isCurrent);
      form.append(button('إرسال البلاغ',async()=>{
        if(!isCurrent()){dialog.close();return;}if(!form.reportValidity())return;
        if(!consent.accepted.input.checked){status.textContent=errors.CHAT_REPORT_CONSENT_REQUIRED;return;}
        try{
          await api(roomPath(tenantId,roomId)+'/messages/'+encodeURIComponent(message.id)+'/report',{
            request_key:key,reason_code:code.input.value,reason:reason.input.value.trim(),
            consent:true,consent_version:consent.scope.input.value,
          });
          if(!isCurrent()){dialog.close();return;}dialog.close();await onChange();
        }catch(error){status.textContent=friendly(error);if([401,403,404].includes(error.status))dialog.close();}
      }));
    },'text-btn'));
  }
  if(message.author_id===userId&&(message.hidden||message.visibility_revision>0)){
    controls.append(button('القرار والاعتراض',async()=>{
      const path=roomPath(tenantId,roomId)+'/messages/'+encodeURIComponent(message.id);
      const result=await api(path+'/moderation');if(!isCurrent())return;
      const status=h('p',{role:'status'}),body=h('div',{class:'editor'},
        h('p',{},states[result.report?.state]||'لا يوجد قرار'),h('p',{},result.report?.decision_reason||''),status);
      const dialog=scopedModal('مراجعة قرار الرسالة',body,isCurrent);
      if(result.can_appeal){
        const reason=field('سبب الاعتراض','textarea','',{required:true,maxlength:1000});
        const consent=consentControls(result.policy,{kind:'appeal'}),form=h('form',{class:'editor'},reason.node,consent.node);
        let key=newRequestKey();form.addEventListener('input',()=>{key=newRequestKey();});
        form.append(button('تقديم الاعتراض',async()=>{
          if(!isCurrent()){dialog.close();return;}if(!form.reportValidity())return;
          if(!consent.accepted.input.checked){status.textContent='اقرأ نطاق مشاركة الاعتراض ووافق عليه قبل إرساله.';return;}
          try{
            await api(path+'/appeal',{request_key:key,reason:reason.input.value.trim(),
              consent:true,consent_version:consent.scope.input.value,
              expected_revision:result.report.revision,expected_visibility_revision:result.visibility_revision});
            dialog.close();if(isCurrent())await onChange();
          }catch(error){status.textContent=friendly(error);if([401,403,404].includes(error.status))dialog.close();}
        }));body.append(form);
      }
      if(result.appeal_consent){
        body.append(h('p',{},'نطاق نص اعتراضك الحالي: '+consentName(result.appeal_consent)));
        if(!result.report_allows_delegation)body.append(h('p',{},'موافقة المبلّغ ما زالت للمالك فقط؛ لا يتاح تفويض الاعتراض إلا بعد أن يختار المبلّغ نطاقًا يسمح بذلك أيضًا.'));
        if(result.can_change_appeal_consent)body.append(button('تغيير نطاق مشاركة الاعتراض',()=>changeConsentDialog({
          title:'نطاق مشاركة الاعتراض',policy:result.policy,kind:'appeal',version:result.appeal_consent.version,
          path:path+'/appeal-consent',revision:result.report.revision,isCurrent,
          onChange:async()=>{dialog.close();await onChange();},
        }),'btn secondary'));
      }
      body.append(button('نطاقات اعتراضاتي السابقة',()=>showAuthorAppealScopes({path,isCurrent}),'btn secondary'));
    },'text-btn'));
  }
  return controls;
}

export async function showOwnChatReports({tenantId,roomId,isCurrent=()=>true}){
  let offset=0,generation=0;
  const rows=h('div'),status=h('p',{role:'status'}),body=h('div',{class:'editor'},status,rows);
  const dialog=scopedModal('بلاغاتي في هذه المحادثة',body,isCurrent);
  const more=button('بلاغات إضافية',()=>load(false),'btn secondary');body.append(button('تحديث بلاغاتي',()=>load(),'btn secondary'),more);
  async function load(reset=true){
    const requested=++generation;
    try{
      const result=await api(roomPath(tenantId,roomId)+'/reports?offset='+(reset?0:offset)+'&limit=30');
      if(!isCurrent()||!dialog.isConnected){dialog.close();return;}if(requested!==generation)return;
      status.textContent='';if(reset){rows.replaceChildren();offset=0;}
      for(const report of result.reports)rows.append(h('article',{class:'card'},
        h('strong',{},states[report.state]||report.state),h('p',{},report.decision_reason||'لم يُسجل قرار بعد.'),
        h('p',{},'نطاق مشاركتك: '+consentName(report.consent)),h('small',{},stamp(report.created_at)),
        button('تغيير نطاق مشاركة البلاغ',()=>changeConsentDialog({
          title:'نطاق مشاركة البلاغ',policy:result.policy,kind:'report',version:report.consent.version,
          path:roomPath(tenantId,roomId)+'/reports/'+encodeURIComponent(report.id)+'/consent',
          revision:report.revision,isCurrent:()=>isCurrent()&&dialog.isConnected,onChange:()=>load(),
        }),'btn secondary')));
      if(reset&&!result.reports.length)rows.append(h('p',{},'لا توجد بلاغات محفوظة لك في هذه المحادثة.'));
      offset+=result.reports.length;more.hidden=!result.has_more;
    }catch(error){if(requested!==generation)return;status.textContent=friendly(error);if([401,403,404].includes(error.status)){rows.replaceChildren();more.hidden=true;}}
  }
  await load();
}

export async function renderChatModeration(host,{tenantId,owner=false,onChange=()=>{}}){
  const title=h('h2'),intro=h('p'),status=h('p',{role:'status'}),rows=h('div');
  const filter=selectField('حالة البلاغ',[['','كل البلاغات المتاحة'],...Object.entries(states)],owner?'pending':'');
  let offset=0,generation=0,activeDialog=null,loading=false;
  const more=button('بلاغات إضافية',()=>load(false),'btn secondary');
  function describe(role){
    title.textContent=role==='owner'?'مراجعة بلاغات المحادثات':'البلاغات المسندة إليّ';
    intro.textContent=role==='owner'?
      'المراجعة لنسخة الرسالة التي وافق المبلّغ على مشاركتها فقط. يمكن تعيين عضو مستقل لبلاغ واحد بمدة محددة بعد الموافقات المطلوبة. لا يمنح التفويض تصفح الغرفة أو المرفقات.':
      'تظهر هنا فقط البلاغات التي فُوّضت بمراجعتها وبالموافقة والمدة المحددتين. ينتهي الاطلاع عند انتهاء المدة أو الإلغاء أو تغيّر الصلاحية، وتبقى الغرف والمرفقات ضمن أذونها الأصلية.';
  }
  describe(owner?'owner':'reviewer');
  host.replaceChildren(title,intro,filter.node,button('تحديث البلاغات',()=>load(),'btn secondary'),status,rows,more);
  filter.input.addEventListener('change',()=>load());
  async function load(reset=true){
    const requested=++generation,selected=filter.input.value;loading=true;
    try{
      const result=await api(base(tenantId)+'/moderation?'+new URLSearchParams({status:selected,offset:reset?0:offset,limit:30}));
      if(!host.isConnected||requested!==generation)return;
      describe(result.reviewer_role);status.textContent='';if(reset){rows.replaceChildren();offset=0;}
      for(const report of result.reports)rows.append(h('article',{class:'card'},h('strong',{},states[report.state]),
        h('p',{},'نطاق البلاغ: '+consentName(report.consent)),
        report.reviewer_scope?h('p',{},'تفويض '+scopeName(report.reviewer_scope)+' حتى '+stamp(report.expires_at)):null,
        h('small',{},stamp(report.created_at)),button('مراجعة البلاغ',()=>review(report.id),'btn secondary')));
      if(reset&&!result.reports.length)rows.append(h('p',{},result.reviewer_role==='owner'?'لا توجد بلاغات بهذه الحالة.':'لا توجد بلاغات مفوضة سارية بهذه الحالة.'));
      offset+=result.reports.length;more.hidden=!result.has_more;
    }catch(error){
      if(!host.isConnected||requested!==generation)return;status.textContent=friendly(error);
      if([401,403,404].includes(error.status))rows.replaceChildren();more.hidden=true;
    }finally{if(requested===generation)loading=false;}
  }
  async function review(id){
    let detail;
    try{detail=await api(reviewPath(tenantId,id));}catch(error){status.textContent=friendly(error);return;}
    if(!host.isConnected)return;
    if(activeDialog?.isConnected)activeDialog.close();
    const report=detail.report,access=detail.access,grant=access.grant,feedback=h('p',{role:'status'});
    const live=()=>host.isConnected&&(!grant||Date.now()<Date.parse(grant.expires_at));
    const body=h('div',{class:'editor'},h('p',{},'نسخة الرسالة المبلّغ عنها'),
      h('blockquote',{},detail.message_snapshot.body),h('p',{},'سبب البلاغ: '+report.reason),
      report.appeal_reason_shared?h('p',{},'سبب الاعتراض: '+report.appeal_reason):null,
      h('p',{},'الحالة: '+states[report.state]),h('p',{},'النطاق المقبول: '+consentName(report.consent)),
      h('p',{},'هذه المراجعة لا تتيح الغرفة أو بقية الرسائل أو المرفقات.'),
      grant?h('p',{},'تفويضك: '+scopeName(grant.scope)+' · ينتهي '+stamp(grant.expires_at)):null,feedback);
    const dialog=scopedModal('مراجعة البلاغ',body,live,true);activeDialog=dialog;
    let pinging=false;
    const authorityTimer=setInterval(async()=>{
      if(!dialog.isConnected||pinging)return;
      if(!live()){dialog.close();return;}pinging=true;
      try{
        const latest=await api(reviewPath(tenantId,id)+'/access');
        if(!dialog.isConnected)return;
        if(latest.role!==access.role||latest.grant_id!==(grant?.id||null)){
          dialog.close();rows.replaceChildren();status.textContent='تغيّر نطاق المراجعة. حدّث البلاغات لمتابعة صلاحيتك الحالية.';
        }else if(latest.report_revision!==report.revision)feedback.textContent=errors.CHAT_MODERATION_CONFLICT;
      }catch(error){
        if(dialog.isConnected){dialog.close();rows.replaceChildren();status.textContent='تعذّر تأكيد استمرار صلاحية المراجعة. '+friendly(error);}
      }finally{pinging=false;}
    },10000);
    dialog.addEventListener('close',()=>{clearInterval(authorityTimer);if(activeDialog===dialog)activeDialog=null;},{once:true});
    body.append(button('تحديث هذا البلاغ',async()=>{dialog.close();await review(id);},'btn secondary'));
    if(access.decision_block)body.append(h('p',{role:'note'},errors[access.decision_block]||access.decision_block));
    if(access.allowed_actions.length){
      const code=selectField('سبب القرار',reasons,'other');
      const reason=field('تفسير القرار — يراه صاحب الرسالة والمبلّغ','textarea','',{required:true,maxlength:1000});
      const form=h('form',{class:'editor'},code.node,reason.node,
        report.consent.delegation_allowed?h('p',{},'يُتاح تفسير هذا القرار أيضًا للمراجع المخول لهذا البلاغ ضمن الموافقة الحالية.'):null);
      let key=newRequestKey();form.addEventListener('input',()=>{key=newRequestKey();});
      form.append(h('div',{class:'actions'},access.allowed_actions.map(action=>button(actionLabels[action],async()=>{
        if(!live()){dialog.close();return;}if(!form.reportValidity())return;
        try{
          await api(reviewPath(tenantId,id)+'/decision',{
            request_key:key+'_'+action,action,reason_code:code.input.value,reason:reason.input.value.trim(),
            expected_revision:report.revision,expected_visibility_revision:detail.visibility.revision,
          });
          dialog.close();if(host.isConnected){await load();await onChange();}
        }catch(error){feedback.textContent=friendly(error);if([401,403,404].includes(error.status))dialog.close();}
      },action==='hide'?'btn secondary':'btn'))));body.append(form);
    }
    if(detail.history.length)body.append(h('details',{},h('summary',{},'سجل القرارات — أحدث '+detail.history_limit+' إجراء كحد أقصى'),detail.history.map(item=>
      h('p',{},stamp(item.created_at)+' · '+(states[item.result_state]||item.result_state)+' · '+(item.reason_shared?item.reason:'تفسير سابق لم يُشارك مع نطاق مراجعتك.')))));
    if(access.can_manage_reviewers){
      const panel=h('section',{class:'editor'},h('h3',{},'تفويض مراجعة محددة'));body.append(panel);
      await delegationPanel(panel,detail,dialog,async()=>{dialog.close();await load();if(host.isConnected)await review(id);});
    }
  }
  async function delegationPanel(panel,detail,dialog,onSaved){
    const report=detail.report,state=detail.delegation,path=reviewPath(tenantId,report.id);
    const feedback=h('p',{role:'status'}),history=h('div'),candidates=selectField('المراجع المستقل',[['','اختر عضوًا مؤهلًا']],'');
    candidates.input.required=true;
    const duration=field('مدة التفويض بالدقائق','number',state.limits.default_minutes,{
      required:true,min:state.limits.minimum_minutes,max:state.limits.maximum_minutes,step:1,
    });
    const form=h('form',{class:'editor'},h('p',{},'النطاق: '+scopeName(state.required_scope)+'. المدة من 15 دقيقة إلى 24 ساعة، وتنتهي تلقائيًا. تغيير العضوية أو الملكية أو الموافقة يوقف التفويض، ولا يعيده تسجيل العضوية من جديد.'),
      candidates.node,duration.node);
    let candidateOffset=0,grantOffset=0,candidatesLoading=false,grantsLoading=false,key=newRequestKey();
    const current=()=>host.isConnected&&dialog.isConnected;
    form.addEventListener('input',()=>{key=newRequestKey();});
    const candidateMore=button('أعضاء مؤهلون إضافيون',()=>loadCandidates(),'btn secondary');candidateMore.hidden=true;
    const grantMore=button('تفويضات سابقة إضافية',()=>loadGrants(),'btn secondary');grantMore.hidden=true;
    for(const code of state.assignment_blocks)panel.append(h('p',{role:'note'},errors[code]||code));
    panel.append(h('p',{},'يبقى البلاغ القديم للمالك فقط حتى يحدّث المبلّغ موافقته بنفسه. كما يتطلب تفويض الاعتراض موافقة مؤلفه على نص الاعتراض. لا يستطيع المالك قبول أيٍّ منهما نيابة عن صاحبه.'),
      form,candidateMore,feedback,h('h4',{},'حالة التفويض وسجله'),history,grantMore,
      h('a',{href:'/account/tenants/'+encodeURIComponent(tenantId)},'إدارة أعضاء المساحة والدعوات'));
    const assign=button('تعيين المراجع لمدة محددة',async()=>{
      if(!current()||!form.reportValidity())return;
      try{
        await api(path+'/reviewers',{request_key:key,reviewer_id:candidates.input.value,
          scope:state.required_scope,duration_minutes:Number(duration.input.value),expected_revision:report.revision});
        if(current())await onSaved();
      }catch(error){feedback.textContent=friendly(error);if([401,403,404].includes(error.status))dialog.close();}
    });assign.disabled=!state.can_assign;form.append(assign);
    async function loadCandidates(){
      if(candidatesLoading)return;candidatesLoading=true;
      try{
        const result=await api(path+'/reviewer-candidates?offset='+candidateOffset+'&limit=100');if(!current())return;
        for(const member of result.reviewers)candidates.input.append(h('option',{value:member.user_id},member.name));
        candidateOffset+=result.reviewers.length;candidateMore.hidden=!result.has_more;
        if(!candidateOffset){feedback.textContent='لا يوجد عضو مستقل مؤهل حاليًا. يمكن دعوة عضو من صفحة إدارة المساحة ثم تحديث البلاغ بعد قبوله الدعوة.';assign.disabled=true;}
        if(result.report_revision!==report.revision){feedback.textContent=errors.CHAT_MODERATION_CONFLICT;assign.disabled=true;}
      }catch(error){if(current())feedback.textContent=friendly(error);}finally{candidatesLoading=false;}
    }
    async function loadGrants(){
      if(grantsLoading)return;grantsLoading=true;
      try{
        const result=await api(path+'/reviewers?offset='+grantOffset+'&limit=30');if(!current())return;
        for(const grant of result.grants){
          const card=h('article',{class:'card'},h('strong',{},grantStates[grant.status]),
            h('p',{},'المراجع: '+grant.reviewer_id+' · '+scopeName(grant.scope)),
            h('p',{},'يبدأ '+stamp(grant.created_at)+' · ينتهي '+stamp(grant.expires_at)),
            grant.revoked_at?h('p',{},'أُلغي '+stamp(grant.revoked_at)):null);
          if(grant.can_revoke){
            const revokeKey=newRequestKey();card.append(button('إلغاء هذا التفويض',async()=>{
              if(!current())return;
              try{
                await api(path+'/reviewers/'+encodeURIComponent(grant.id)+'/revoke',{
                  request_key:revokeKey,expected_revision:report.revision,
                });if(current())await onSaved();
              }catch(error){feedback.textContent=friendly(error);if([401,403,404].includes(error.status))dialog.close();}
            },'btn secondary'));
          }history.append(card);
        }
        if(!grantOffset&&!result.grants.length)history.append(h('p',{},'لم يُسجل تفويض لهذا البلاغ.'));
        grantOffset+=result.grants.length;grantMore.hidden=!result.has_more;
      }catch(error){if(current())feedback.textContent=friendly(error);}finally{grantsLoading=false;}
    }
    await Promise.all([loadCandidates(),loadGrants()]);
  }
  await load();
  const timer=setInterval(()=>{
    if(!host.isConnected){clearInterval(timer);activeDialog?.close();return;}
    if(!loading&&!activeDialog&&offset<=30&&document.visibilityState==='visible')load();
  },30000);
  window.addEventListener('pagehide',()=>{clearInterval(timer);activeDialog?.close();},{once:true});
}
