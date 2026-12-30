import {api,apiFile,confirmReceivedBlob,msg,button,field,h,newRequestKey,selectField} from './ui.mjs';
import {tenantAuditActions} from './tenant-audit-catalog.mjs';
import {usageError} from './tenant-usage.mjs';
export async function tenantExportsPage(main,id){
  const base='/api/account/tenants/'+encodeURIComponent(id)+'/audit/exports';
  const status=h('p',{role:'status'}),rows=h('div',{class:'export-jobs'}),action=selectField('نوع الحدث — اختياري',[['','جميع الأنشطة'],...Object.entries(tenantAuditActions)]),actor=field('معرّف الفاعل — اختياري');
  let key=newRequestKey(),busy=false,receiving=0;
  const refresh=async()=>{
    if(busy||receiving)return;busy=true;
    try{
      const data=await api(base);
      // A scheduled refresh must not detach a link while its download is in flight.
      if(receiving||!rows.isConnected)return;
      rows.replaceChildren();
      if(!data.jobs.length)rows.append(h('p',{},'لا توجد مهام تصدير.'));
      for(const job of data.jobs){
        const labels={queued:'في الانتظار',running:'قيد التجهيز',complete:'جاهز',failed:'تعذر التجهيز',cancelled:'ملغى',expired:'منتهي'};
        const row=h('article',{class:'card'},h('strong',{},labels[job.state]||job.state),h('p',{},'تنتهي: '+new Date(job.expires_at).toLocaleString('ar')));
        if(job.preserve_until&&job.retained_artifact)row.append(h('p',{},'الاحتفاظ بالملف حتى '+new Date(job.preserve_until).toLocaleString('ar')+' على الأقل · سياسة '+job.policy_revision+' · لا يمدد صلاحية التنزيل'));
        if(job.retained_under_hold)row.append(h('p',{class:'notice'},'يوجد منع حذف فعال للمستأجر. يُحتفظ بالملف وحجمه حتى رفع المنع والتنظيف؛ تنتهي إمكانية تنزيله في موعدها المعتاد.'));
        if(job.state==='complete')row.append(h('p',{},String(job.count)+' حدث · '+String(job.size_bytes)+' بايت'),h('a',{href:base+'/'+encodeURIComponent(job.id)+'/download',class:'btn'},'تنزيل الملف الخاص'));
        if(job.state==='complete'&&job.size_bytes<=32*1024*1024&&globalThis.crypto?.subtle){
          const verified=button('تنزيل مع تأكيد استلام المتصفح',async()=>{
            receiving++;verified.disabled=true;
            status.textContent='جارٍ تنزيل الملف والتحقق من استلامه…';
            try{
              const response=await apiFile(base+'/'+encodeURIComponent(job.id)+'/download',undefined,false,'GET',{receipt:true});
              const blob=await response.blob();
              if(!row.isConnected)return;
              const objectURL=URL.createObjectURL(blob);
              h('a',{href:objectURL,download:'tenant-audit.json'}).click();
              setTimeout(()=>URL.revokeObjectURL(objectURL),1000);
              const confirmed=await confirmReceivedBlob('/api/account/tenants/'+encodeURIComponent(id),response,blob);
              status.textContent=confirmed?'تأكد وصول الملف كاملًا إلى المتصفح.':'بدأ التنزيل دون تأكيد استلام مستقل.';
            }catch(e){status.textContent=msg(e);}
            finally{receiving--;verified.disabled=false;}
          });
          row.append(verified);
        }
        if(job.byte_reservation){
          const reservation=job.byte_reservation,receipt=reservation.receipt;
          row.append(h('p',{},'الحجم الذي جرى فحصه: '+reservation.size_bytes+' بايت · '+({reserved:'محجوز قبل الإتاحة',published:'اكتمل تحويله إلى ملف محتفظ به',released:'حُرر الحجز أو انتهى احتفاظ الملف'}[reservation.state])),
            h('p',{},receipt.export_metered?'بايتات هذا الملف تحت حد الفترة المثبت في الإيصال: '+(receipt.export_limit??'غير محدود')+'.':'قياس بايتات التصدير غير مفعّل في إصدار الإيصال؛ لا يُختلق له احتساب سابق.'),
            h('p',{},receipt.storage_metered?'السعة المحتفظ بها تدخل في نطاق التخزين المسجل.':'السعة معروفة في المخزون، وخارج مقام حد التخزين في إصدار الإيصال.'));
        }
        if(['queued','running'].includes(job.state))row.append(button('إلغاء المهمة',()=>changeJob(job.id,'cancel'),'btn secondary'));
        if(['failed','cancelled'].includes(job.state))row.append(button('إعادة التجهيز',()=>changeJob(job.id,'retry'),'btn secondary'));
        if(job.error)row.append(h('p',{role:'alert'},usageError(new Error(job.error))));
        if(['failed','cancelled'].includes(job.state))row.append(h('p',{},'أعيدت الحجوزات غير المستهلكة. إعادة التجهيز تستخدم الصلاحيات والحدود النافذة ولقطة جديدة؛ الطلب الأصلي يبقى محفوظًا.'));
        rows.append(row);
      }
    }catch(e){status.textContent=usageError(e);}finally{busy=false;}
  };
  async function changeJob(jobId,operation){try{await api(base+'/'+jobId+'/'+operation,{});status.textContent='';await refresh();}catch(error){status.textContent=usageError(error);}}
  const form=h('section',{class:'access-form'},h('h1',{},'التصدير الكبير'),h('p',{},'يُجهز ملف خاص في الخلفية من لقطة متسقة. يُفحص حجمه الدقيق مقابل حدود التخزين وبايتات الفترة قبل إتاحته. الصلاحية الافتراضية يوم واحد، ولا يُعرض ملف جزئي. تنزيل الملف مجددًا لا يحتسب حجمه مرتين.'),h('p',{},'الملفات المؤقتة أثناء التجهيز تخضع لحدود القرص التشغيلية، وتظهر في الحصة المسجلة بعد حجز الحجم الدقيق. بعد انتهاء الصلاحية تزول السعة عند التنظيف الفعلي؛ يبقى حجم التصدير الناجح في سجل الفترة.'),action.node,actor.node);
  form.addEventListener('input',()=>{key=newRequestKey();});
  action.input.addEventListener('change',()=>{key=newRequestKey();});
  form.append(button('طلب تصدير جديد',async()=>{try{await api(base,{request_key:key,...(action.input.value?{action:action.input.value}:{}),...(actor.input.value?{actor_id:actor.input.value}:{})});key=newRequestKey();status.textContent='';await refresh();}catch(e){status.textContent=usageError(e);}}),button('تحديث المهام',refresh,'btn secondary'));
  main.replaceChildren(h('a',{href:'/account/tenants/'+encodeURIComponent(id)},'العودة إلى المساحة'),form,status,rows);
  await refresh();
  const timer=setInterval(()=>{if(document.visibilityState==='visible')refresh();},4000);
  window.addEventListener('pagehide',()=>clearInterval(timer),{once:true});
}
