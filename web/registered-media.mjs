import {api,button,field,h,modal,newRequestKey} from './ui.mjs';
import {storageScopeLabels,usageError} from './tenant-usage.mjs';

const errors={MEDIA_SCOPE_AND_KEY_REQUIRED:'يلزم تحديد الصفحة والمستأجر ومرجع رفع ثابت. أعد فتح نافذة الرفع.',MEDIA_TENANT_MAPPING_REQUIRED:'هذه الصفحة غير مرتبطة بمستأجر صريح. اربط ملكية الصفحة قبل رفع وسائط جديدة.',MEDIA_SCOPE_CHANGED:'تغيّر مستأجر الصفحة. حدّث نطاق الرفع وراجعه قبل المحاولة مجددًا.',MEDIA_IDEMPOTENCY_CONFLICT:'استُخدم مرجع الرفع لملف مختلف. اختر الملف من جديد لإنشاء طلب مستقل.',MEDIA_MAX_4_MB:'اختر ملفًا غير فارغ بحجم لا يتجاوز ٤ ميغابايت.',MEDIA_INVALID:'تعذر قراءة بيانات الملف. اختر الملف من جديد.',MEDIA_PNG_JPEG_WEBP_MP4_ONLY:'الأنواع المتاحة: PNG وJPEG وWebP وMP4.',MEDIA_STORAGE_UNAVAILABLE:'تعذر حفظ الملف الآن. بقي مرجع الطلب نفسه لتتمكن من إعادة المحاولة دون احتساب مكرر.',MEDIA_REGISTRATION_CONFLICT:'تعارض سجل الملف مع بياناته. أعد التحميل وراجع مسؤول المساحة إذا استمر التعارض.'};
const errorText=error=>errors[error?.message]||usageError(error);

function fileBase64(file){
  return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(new Error('MEDIA_INVALID'));reader.readAsDataURL(file);});
}

export function registeredMediaUpload({siteId,onUploaded}={}){
  // Capture the originating page; a later Studio selection cannot retarget an
  // open dialog or a retry to another tenant.
  const capturedSite=String(siteId||'');
  const site=field('الصفحة التي تُسجّل لها الوسائط','text',capturedSite,{readonly:true}),tenant=field('المستأجر صاحب التسجيل','text','جارٍ تحديد النطاق…',{readonly:true});
  const file=field('ملف عام — صورة أو فيديو حتى ٤ ميغابايت','file','',{accept:'image/png,image/jpeg,image/webp,video/mp4'}),scopeHint=h('p',{class:'muted small'}),status=h('p',{role:'status','aria-live':'polite'}),result=h('div',{});
  let scope=null,key=newRequestKey(),busy=false;
  const upload=button('رفع الملف للمستأجر المحدد',async()=>{
    if(busy||!scope)return;
    const selected=file.input.files?.[0];
    if(!selected||!selected.size||selected.size>scope.max_bytes){status.textContent=errors.MEDIA_MAX_4_MB;return;}
    busy=true;controls();status.textContent='جارٍ رفع الملف وتسجيل ملكيته…';
    const selectedScope=scope,selectedKey=key;
    try{
      const value=await api('/api/admin/media',{site_id:capturedSite,tenant_id:selectedScope.tenant_id,request_key:selectedKey,base64:await fileBase64(selected)});
      if(!host.isConnected)return;
      status.textContent=value.storage.tenant_deduplicated?'الملف مسجل سابقًا للمستأجر؛ لم تُضف بايتات منطقية جديدة.':'حُفظ الملف وسُجل '+value.storage.logical_added_bytes+' بايت باسم المستأجر.';
      result.replaceChildren(h('p',{},'مسار الملف العام:'),h('code',{},value.url),button('نسخ المسار',async()=>{await navigator.clipboard.writeText(value.url);status.textContent='نُسخ المسار.';},'btn secondary small'));
      onUploaded?.(value);
    }catch(error){if(host.isConnected)status.textContent=errorText(error);}
    finally{busy=false;controls();}
  },'btn secondary');
  const refresh=button('تحديث نطاق الرفع',async()=>{if(busy)return;await loadScope();},'text-btn');
  const host=h('section',{class:'registered-media-upload',dir:'rtl'},site.node,tenant.node,scopeHint,
    h('p',{class:'muted small'},'الملف عام عبر رابطه. تُسجل بايتاته مرة لكل مستأجر وبصمة، ويظل اختيار الملف في المسودة خطوة مستقلة. تغيير حد الباقة لا يحذف الوسائط القائمة.'),file.node,upload,refresh,status,result);
  function controls(){upload.disabled=busy||!scope;file.input.disabled=busy;refresh.disabled=busy;host.setAttribute('aria-busy',String(busy));}
  file.input.addEventListener('change',()=>{key=newRequestKey();result.replaceChildren();status.textContent='';});
  async function loadScope(){
    busy=true;scope=null;controls();status.textContent='جارٍ قراءة مالك الصفحة الحالي…';
    try{
      if(!capturedSite)throw new Error('MEDIA_SCOPE_AND_KEY_REQUIRED');
      scope=await api('/api/admin/sites/'+encodeURIComponent(capturedSite)+'/media-scope');
      key=newRequestKey();site.input.value=scope.site_name+' · '+scope.site_id;tenant.input.value=scope.tenant_name+' · '+scope.tenant_id;
      scopeHint.textContent='نطاق التخزين: '+storageScopeLabels[scope.storage_scope]+'. '+(scope.storage_metered?'الملف الجديد يدخل في حصة التخزين النافذة.':'تُسجل ملكية الملف وحجمه؛ الوسائط العامة خارج حد التخزين في الإصدار الحالي.');status.textContent='';
    }catch(error){tenant.input.value='لم يثبت نطاق رفع صالح';status.textContent=errorText(error);}
    finally{busy=false;controls();}
  }
  loadScope();return host;
}

export function openRegisteredMediaUpload(options){return modal('رفع وسائط وتسجيل ملكيتها',registeredMediaUpload(options),true);}
