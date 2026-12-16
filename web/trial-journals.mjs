import {api,button,field,h,msg,newRequestKey,selectField} from './ui.mjs';

const accounts={receivable:'ذمم العملاء',sales:'المبيعات',tax:'الضريبة',bank:'البنك',fees:'الرسوم',
  provider:'مقاصة المزود',subscription:'فرق الاشتراك',cash:'التسوية',applied_credit:'رصيد مستخدم'};
const reasons={return:'إرجاع',price_adjustment:'تعديل السعر',correction:'عكس للتصحيح'};

export function journalView(journal){
  if(!journal)return null;
  return h('details',{},h('summary',{},'قيد تجريبي متوازن · '+journal.total_minor+' بأصغر وحدة '+journal.currency),
    h('table',{},h('thead',{},h('tr',{},...['الحساب','مدين','دائن'].map(label=>h('th',{scope:'col'},label)))),
      h('tbody',{},...journal.lines.map(r=>h('tr',{},h('th',{scope:'row'},accounts[r.account]),
        h('td',{},String(r.debit_minor)),h('td',{},String(r.credit_minor))))),
      h('tfoot',{},h('tr',{},h('th',{scope:'row'},'المجموع'),...['debit','credit'].map(()=>h('td',{},String(journal.total_minor)))))),
    h('p',{},'يعرض هذا السيناريو وحده دون ترحيل إلى الدفتر الفعلي.'));
}

export function creditBook(base,row,writable,money){
  const url=base+'/'+row.revision+'/credits';
  const book=h('details',{},h('summary',{},'سجل الإشعارات الدائنة التجريبية للمسودة '+row.revision));
  const status=h('p',{role:'status'}),body=h('div',{});
  let busy=false,loaded=false,last='',key;
  const refresh=button('تحديث الإشعارات الدائنة',()=>load(),'btn secondary');
  book.append(status,refresh,body);
  book.addEventListener('toggle',()=>{if(book.open&&!loaded)load();});
  async function load(command){
    if(busy)return;
    busy=true;refresh.disabled=true;
    const controls=Array.from(body.querySelectorAll('button,input,select'));
    controls.forEach(c=>c.disabled=true);
    status.textContent='جارٍ تحديث السجل…';
    let saved=false;
    try{
      if(command){
        const signature=JSON.stringify(command);
        if(signature!==last){last=signature;key=newRequestKey();}
        await api(url,{...command,request_key:key},'POST');saved=true;
      }
      const data=await api(url);
      loaded=true;
      status.textContent=saved?'حُفظت الحركة التجريبية دون أثر مالي.':'';
      body.replaceChildren(h('p',{},'الرصيد المتبقي '+money(data.remaining_gross_minor)+' · ضريبته '+money(data.remaining_tax_minor)),
        h('p',{},'حتى 100 إشعار لكل مسودة مستقلة. يمكن عكس آخر إشعار نشط أولًا. لا يُصدر مستندًا رسميًا.'));
      const open=data.remaining_by_line.map((n,i)=>[String(i+1),n]).filter(([,n])=>n>0);
      if(writable&&open.length&&data.issued_count<100){
        const line=selectField('البند الدائن',open.map(([i,n])=>[i,'البند '+i+' · متبقٍ '+money(n)]),open[0][0]);
        const gross=field('الإجمالي الدائن بأصغر وحدة','number','',{min:1,required:true,step:1});
        const limit=()=>{gross.input.max=String(data.remaining_by_line[Number(line.input.value)-1]);};
        line.input.addEventListener('change',limit);limit();
        const reason=selectField('سبب الإشعار الدائن',[['return',reasons.return],['price_adjustment',reasons.price_adjustment]],'return');
        const form=h('form',{class:'access-form'},line.node,gross.node,reason.node,h('button',{type:'submit',class:'btn'},'حفظ إشعار دائن تجريبي'));
        form.addEventListener('submit',e=>{
          e.preventDefault();
          if(form.reportValidity())load({action:'issue',sequence:data.sequence,line:Number(line.input.value),
            gross_minor:gross.input.valueAsNumber,reason:reason.input.value});
        });
        body.append(form);
      }
      if(writable&&data.reversible_sequence)body.append(button('عكس آخر إشعار دائن نشط',()=>{
        const source=data.items.find(x=>x.sequence===data.reversible_sequence);
        if(confirm('تسجيل قيد عكسي للإشعار '+source.number+' بمبلغ '+money(source.gross_minor)+'؟'))
          return load({action:'reverse',reason:'correction',sequence:data.sequence,source_sequence:data.reversible_sequence});
      },'btn secondary'));
      for(const r of data.items.slice().reverse()){
        body.append(h('article',{},h('strong',{},r.number+' · '+reasons[r.reason]),
          h('p',{},'بند '+r.line+' · صافي '+money(r.net_minor)+' · ضريبة '+money(r.tax_minor)+' · إجمالي '+money(r.gross_minor)),
          h('p',{},new Date(r.created_at).toLocaleString('ar-YE')+(r.source_sequence?' · عكس الحركة '+r.source_sequence:'')),journalView(r.journal)));
      }
    }catch(e){
      if(saved||[401,403,404,409].includes(e.status)){body.replaceChildren();loaded=false;}
      status.textContent=saved?'تم الحفظ. حدّث السجل لاستعادة النتيجة.':msg(e);
    }finally{busy=false;refresh.disabled=false;controls.forEach(c=>c.disabled=false);}
  }
  return book;
}
