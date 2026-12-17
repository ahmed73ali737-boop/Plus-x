import {api,button,h,msg,selectField} from './ui.mjs';

const info=text=>h('p',{},text);
const message=e=>[404,409].includes(e.status)?'تغيّرت العضوية أو الموافقات أو الأرشفة. راجع الحالة المحدّثة.':msg(e);

export function recoveryControl({state,pause,path,current,poll,status}){
  const box=h('section',{'aria-label':'استعادة الكتابة'});
  async function send(suffix,body,method,confirmation){
    if(!current()||!confirm(confirmation))return;
    try{
      await api(path+suffix,body,method);
      if(current())status.textContent='حُفظ اختيارك.';
    }catch(e){if(current())status.textContent=message(e);}
    finally{if(current())await poll();}
  }
  if(pause)box.append(info('استؤنفت الكتابة بإجماع المشاركين. يمكنك إيقافها مجددًا.'),
    button('إيقاف الكتابة وإعادة الأرشفة',()=>send('/recovery/pause',{revision:pause,confirm:true},'POST',
      'إعادة الأرشفة للجميع؟ ستبقى الرسائل والمرفقات للمشاركين، ويلزم طلب جديد للاستعادة.'),'btn secondary'));
  if(state){
    box.append(h('h3',{},'استعادة الكتابة في الغرفة الأصلية'),
      info('تتطلب الاستعادة موافقة جميع المشاركين ثم المالك. يرى المالك الفعالية ووقت الطلب فقط ولا ينضم للمحادثة.'),
      info('الموافقات '+state.count+' من '+state.total));
    if(state.declined)box.append(info('رفض المالك الطلب السابق. يمكنك بدء طلب جديد.'));
    if(state.blocked)box.append(info('توقفت الاستعادة لوجود اعتراض. تبقى الغرفة للقراءة، ويمكن طلب غرفة متابعة فارغة دون نقل الأرشيف.'));
    if(!state.available)box.append(info('لا يمكن استكمال الإجماع حاليًا. لا يُستبعد أي مشارك بسبب تعطّل حسابه.'));
    if(state.waiting_owner)box.append(info('بانتظار قرار المالك. يمكنك سحب موافقتك قبل القرار.'));
    if(state.expired)box.append(info('انتهت صلاحية موافقتك. يمكنك الموافقة مجددًا إذا رغبت.'));
    if(state.expires_at)box.append(info('تنتهي موافقتك في '+new Date(state.expires_at).toLocaleString('ar')+' بتوقيت جهازك.'));
    if(state.agreed||(!state.blocked&&state.available)){
      const duration=selectField('مدة موافقتي قبل قرار المالك',[
        ['','حتى القرار أو السحب'],['1','يوم واحد'],['7','٧ أيام'],['30','٣٠ يومًا'],['90','٩٠ يومًا']],'');
      if(!state.agreed)box.append(duration.node,
        info('تبدأ المدة من حفظ الموافقة. بعد انتهائها يلزم تجديدها قبل القرار. لن تتوقف الكتابة تلقائيًا بعد اعتماد الاستعادة.'));
      box.append(button(state.agreed?'سحب موافقتي على الاستعادة':'الموافقة على استعادة الكتابة',
        ()=>send('/recovery',{scope:state.scope,revision:state.revision,agree:!state.agreed,
          ...(!state.agreed&&duration.input.value?{valid_days:Number(duration.input.value)}:{})},'PUT',
          state.agreed?'سحب الموافقة وإيقاف الطلب الحالي؟':'الموافقة على استئناف الكتابة للمشاركين في الغرفة نفسها دون إضافة المالك؟')));
    }
    box.append(info('يوقف الاعتراض الطلب ويلغي موافقتك السابقة. سحبه لا يُعد موافقة. يطّلع المشاركون على وجود اعتراض دون عرض اسم صاحبه.'),
      button(state.objected?'سحب اعتراضي':'الاعتراض على استعادة الكتابة',
        ()=>send('/recovery/objection',{scope:state.scope,revision:state.revision,objected:!state.objected},'PUT',
          state.objected?'سحب اعتراضك مع بقاء موافقتك مطلوبة؟':'إيقاف الاستعادة مع بقاء الأرشيف محفوظًا؟'),'btn secondary'));
  }
  return box;
}

export function recoveryQueue(base){
  const path=base+'/chat/recoveries',list=h('div'),status=h('p',{role:'status'});
  const panel=h('section',{class:'access-form'},h('h2',{},'طلبات استعادة الكتابة'),
    info('تظهر هنا الطلبات التي وافق عليها جميع المشاركين. لا يمنحك القرار حق الاطلاع أو المشاركة.'),
    button('عرض طلبات الاستعادة',()=>load(),'btn secondary'),status,list);
  let generation=0;
  async function load(after='',notice=''){
    const turn=++generation;
    if(!after)list.replaceChildren();
    status.textContent='جارٍ تحديث الطلبات…';
    try{
      const page=await api(path+'?after='+encodeURIComponent(after));
      if(turn!==generation||!panel.isConnected)return;
      list.querySelector('[data-next]')?.remove();
      for(const item of page.items){
        const card=h('article',{class:'card mini'},info('فعالية '+item.event_id+' · '+new Date(item.changed_at).toLocaleString('ar')),
          info('رقم الطلب '+item.id));
        async function review(decision){
          if(!card.isConnected||!confirm(decision==='approved'?'السماح للمشاركين بالكتابة في الغرفة الأصلية دون دخولك إليها؟':'رفض الطلب وإبقاء الغرفة مؤرشفة؟'))return;
          const version=++generation;
          for(const b of card.querySelectorAll('button'))b.disabled=true;
          let result;
          try{
            await api(path+'/'+encodeURIComponent(item.id)+'/decision',{decision,confirm:true});
            result=decision==='approved'?'استؤنفت الكتابة للمشاركين.':'رُفض الطلب وبقي الأرشيف محفوظًا.';
          }catch(e){result=message(e);}
          if(version===generation&&panel.isConnected)await load('',result);
        }
        card.append(button('اعتماد استعادة الكتابة',()=>review('approved')),
          button('رفض طلب الاستعادة',()=>review('declined'),'btn secondary'));
        list.append(card);
      }
      if(page.next_after){
        const more=button('عرض المزيد من طلبات الاستعادة',()=>load(page.next_after),'btn secondary');
        more.dataset.next='true';list.append(more);
      }
      status.textContent=notice||(list.childElementCount?'':'لا توجد طلبات مكتملة الموافقات.');
    }catch(e){if(turn===generation){list.replaceChildren();status.textContent=msg(e);}}
  }
  return panel;
}
