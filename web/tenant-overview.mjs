import {accessSummary} from './subscription-access.mjs';
import {api,button,h,msg} from './ui.mjs';
const statuses={grace:'ضمن فترة السماح',pending_with_access:'بانتظار المصالحة مع وصول سابق',scheduled_with_access:'عقد قادم مع وصول سابق',active:'نشط',pending:'بانتظار المصالحة',cancelled:'ملغى',expired:'منتهي',not_started:'لم تبدأ الفترة',unsubscribed:'بلا اشتراك'};
const invoiceStates={open:'مفتوحة',settled:'مسوّاة',void:'ملغاة'};
export async function tenantOverviewPage(main,id){
 const base='/account/tenants/'+encodeURIComponent(id);
 const back=()=>h('a',{href:base},'العودة إلى المساحة');
 async function load(){
  main.replaceChildren(back(),h('p',{role:'status'},'جارٍ تحديث المؤشرات…'));
  try{
   const d=await api('/api/account/tenants/'+encodeURIComponent(id)+'/overview'),s=d.subscription;
   const section=(title,...items)=>h('section',{class:'card'},h('h2',{},title),...items);
   const line=(label,value)=>h('p',{},label+': '+value);
   const ws=d.workspace||{};
   main.replaceChildren(back(),h('h1',{},'لوحة المساحة · '+d.tenant.name),
    h('p',{},'وقت القراءة: '+new Date(d.as_of).toLocaleString('ar')),button('تحديث المؤشرات',load),h('a',{href:base+'/workbench',class:'text-btn'},'التعريفات والسجلات والإجراءات'),
    section('حالة المساحة',line('الحالة',d.closure.closed_at?'مغلقة':d.tenant.state==='active'?'نشطة':'معلقة'),
     line('أعضاء نشطون',d.members.active),line('حسابات غير نشطة مرتبطة',d.members.inactive)),
    section('الهيكل التنظيمي والتعريفات وسير الموافقات',
     line('أقسام نشطة',ws.departments??0),line('أدوار مخصصة نشطة',ws.business_roles??0),line('تعيينات أدوار نشطة',ws.role_assignments??0),
     line('تعريفات أعمال منشورة',ws.published_definitions??0),line('سجلات مرنة نشطة',ws.metadata_records??0),
     line('مسارات موافقة جارية',ws.open_workflows??0),line('مسارات موافقة متأخرة',ws.overdue_workflows??0),
     h('div',{class:'actions'},h('a',{href:base+'/departments-roles',class:'text-btn'},'الأقسام والأدوار المخصصة'),h('a',{href:base+'/workbench',class:'text-btn'},'فتح مركز التعريفات'))),
    section('الاشتراك والحصص',line('الاشتراك',statuses[d.effective_status]||d.effective_status),
     s?line('الباقة',s.plan_code+' · إصدار '+s.version):h('p',{},'لا يوجد عقد اشتراك؛ الاستخدام غير مقيد بحصة باقة.'),
     s?accessSummary(d.access):null,
     h('p',{},'الأرقام التالية حجوزات دفتر الحصص. عدادات الموارد المسندة تظهر أدناه؛ إعدادات العزل الفعلي مرتبطة بخريطة الملكية.'),
     ...[['users','حصة الأعضاء'],['sites','حصة المواقع'],['devices','حصة الأجهزة']].map(([key,label])=>line(label,d.quota_usage[key]+' / '+((d.access?.limits||s?.limits)?.[key]??'غير محدد'))),
     h('a',{href:base+'/billing'},'الاشتراك والفواتير')),
    section('موارد مسندة إلى المساحة',...Object.entries({event:'فعاليات',agency:'جهات',organization:'مؤسسات'}).map(([key,label])=>line(label,d.resources[key])),
     line('الأجهزة المرتبطة',Object.values(d.devices).reduce((a,b)=>a+b,0)),line('أجهزة نشطة',d.devices.active||0)),
    section('طلبات الدعم',...Object.entries({open:'مفتوحة',pending:'قيد المتابعة',closed:'مغلقة',overdue:'متأخرة وغير مغلقة'}).map(([key,label])=>line(label,d.support[key])),
     h('a',{href:base+'/support'},'متابعة طلبات الدعم')),
    section('أعداد الفواتير حسب العملة والحالة',h('p',{},'هذه أعداد فواتير وليست إيرادات أو إثبات تحصيل. لا تُجمع العملات المختلفة.'),
     ...(d.invoice_counts.length?d.invoice_counts.map(row=>line(row.currency+' · '+(invoiceStates[row.status]||row.status),row.count)):[h('p',{},'لا توجد فواتير.')])));
  }catch(error){main.replaceChildren(back(),h('p',{role:'alert'},msg(error)),button('إعادة المحاولة',load));}
 }
 await load();
}
