/** Isolated account UI contracts; live SMS delivery requires separate acceptance. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';

class Element{
  constructor(tag,attrs={},children=[]){this.tag=tag;this.attrs=attrs;this.children=[];this.handlers={};this.value=attrs.value??'';this.type=attrs.type;this.hidden=!!attrs.hidden;this.disabled=!!attrs.disabled;this.append(...children);}
  append(...nodes){this.children.push(...nodes.flat(Infinity).filter(node=>node!==null&&node!==undefined&&node!==false));}
  replaceChildren(...nodes){this.children=[];this.append(...nodes);}
  set textContent(value){this.children=[String(value)];}
  get textContent(){return this.children.map(node=>node instanceof Element?node.textContent:String(node)).join('');}
  addEventListener(type,handler){this.handlers[type]=handler;}
  reportValidity(){return true;}
  focus(){this.focused=true;}
}
const walk=node=>[node,...node.children.filter(child=>child instanceof Element).flatMap(walk)];
const failure=(message,status)=>Object.assign(new Error(message),{status});
const clone=value=>JSON.parse(JSON.stringify(value));

async function runtime({phone='+967777123456',verified=false,configured=true,onStart,onCheck,onBind}={}){
  const h=(tag,attrs={},...children)=>new Element(tag,attrs,children);
  const root=h('div'),head=h('head'),calls=[],csrf=[],timers=new Map(),events={};
  let time=Date.parse('2026-12-14T12:00:00Z'),timerId=0;
  const server={user:{id:'owner',name:'Owner',role:'attendee',phone,phone_verified:verified,email:'owner@example.test'},configured};
  const location={pathname:'/account',href:'/account',hash:'',replace(value){this.href=value;}};
  const ui={h,root,brand:()=>h('a',{href:'/'},'Eventna'),newRequestKey:()=> 'a'.repeat(48),setCSRF:value=>csrf.push(value),msg:error=>error.message,
    field:(label,type,value,attrs={})=>{const input=h('input',{'aria-label':label,type,value,...attrs});return{input,node:h('label',{},input)};},
    button:(label,fn)=>{const node=h('button',{type:'button'},label);node.fn=fn;return node;},modal:()=>{},
    api:async(path,body)=>{
      calls.push({path,body:body===undefined?undefined:clone(body)});
      if(path==='/api/auth/me')return{csrf:'csrf-owner',idle_timeout_seconds:300,user:clone(server.user)};
      if(path==='/api/self-certificates/access')return{can_manage:false,has_history:false};
      if(path==='/api/auth/options')return{phone_verification_available:server.configured,verification_required:false};
      if(path==='/api/auth/phone/verify/start')return onStart?onStart(server):{sent:true,expires_at:new Date(time+300000).toISOString(),attempts_left:5};
      if(path==='/api/auth/phone/verify/check'){
        if(onCheck)return onCheck(body,server);
        if(body.code!=='482913')throw failure('INVALID_CODE',422);
        server.user.phone_verified=true;return{verified:true,phone:server.user.phone};
      }
      if(path==='/api/auth/phone'){
        if(onBind)return onBind(body,server);
        if(body.current!=='Current-Password!')throw failure('INVALID_CREDENTIALS',401);
        server.user.phone=body.phone;return{ok:true,phone:body.phone,login_required:true};
      }
      throw new Error('Unexpected request '+path);
    }};
  class Clock extends Date{constructor(...args){super(...(args.length?args:[time]));}static now(){return time;}}
  const forbiddenStorage=new Proxy({}, {get(){throw new Error('Phone verification must not use browser storage');}});
  const context=vm.createContext({location,confirm:()=>false,Number,Error,TypeError,Date:Clock,encodeURIComponent,
    localStorage:forbiddenStorage,sessionStorage:forbiddenStorage,
    setTimeout:(fn,delay)=>{timers.set(++timerId,{fn,at:time+delay});return timerId;},clearTimeout:id=>timers.delete(id),
    addEventListener:(name,fn)=>{events[name]=fn;},
    document:{head,documentElement:{},querySelector:selector=>selector==='.access-header'?walk(root).find(node=>node.attrs.class==='access-header'):null}});
  const uiModule=new vm.SyntheticModule(Object.keys(ui),function(){for(const[key,value]of Object.entries(ui))this.setExport(key,value);},{context});
  const shared=new vm.SourceTextModule(await readFile(new URL('../web/account.mjs',import.meta.url),'utf8'),{context});
  const page=new vm.SourceTextModule(await readFile(new URL('../web/account-page.mjs',import.meta.url),'utf8'),{context});
  await page.link(specifier=>specifier==='./account.mjs'?shared:uiModule);await page.evaluate();await page.namespace.accountPage();
  const byId=id=>walk(root).find(node=>node.attrs.id===id);
  const button=label=>walk(root).find(node=>node.tag==='button'&&node.textContent===label);
  const field=label=>walk(root).find(node=>node.attrs['aria-label']===label);
  async function click(label){const node=button(label);assert.ok(node,'button '+label);if(!node.disabled)return node.handlers.click?node.handlers.click({preventDefault(){}}):node.fn();}
  const code=()=>field('رمز التحقق من الهاتف');
  const entry=()=>walk(byId('phone-verification')).find(node=>node.tag==='form');
  return{root,calls,csrf,server,location,byId,button,field,code,entry,click,events,
    submit:()=>entry().handlers.submit({preventDefault(){}}),
    advance:ms=>{time+=ms;for(const[id,timer]of [...timers])if(timer.at<=time){timers.delete(id);timer.fn();}},
    open:()=>click('خيارات التحقق من الهاتف'),start:()=>click('طلب رمز SMS'),
  };
}

test('opening account and opening capability never sends a verification message',async()=>{
  const r=await runtime({configured:false});
  assert.deepEqual(r.calls.map(call=>call.path),['/api/auth/me','/api/self-certificates/access']);
  assert.match(r.byId('phone-verification').textContent,/غير موثّق/);
  await r.open();
  assert.equal(r.button('طلب رمز SMS').hidden,true);
  assert.equal(r.button('تأكيد رمز التحقق').disabled,true);
  assert.match(r.byId('phone-verification').textContent,/غير متاح في إعدادات المنصة/);
  assert.equal(r.calls.some(call=>call.path.includes('/verify/')),false);
  r.server.configured=true;await r.click('تحديث حالة التحقق');
  assert.equal(r.button('طلب رمز SMS').hidden,false);
  assert.equal(r.calls.some(call=>call.path.includes('/verify/')),false);
});

test('server verification requires the explicit send and a valid code; Arabic digits normalize in the body',async()=>{
  const r=await runtime();await r.open();await r.start();
  assert.equal(r.entry().hidden,false);assert.equal(r.code().focused,true);
  assert.match(r.byId('phone-verification').textContent,/المحاولات المتاحة عند الإرسال: 5/);
  r.code().value='٤٨٢٩١٣';await r.submit();
  const request=r.calls.find(call=>call.path.endsWith('/verify/check'));
  assert.deepEqual(request.body,{code:'482913'});
  assert.equal(r.code().value,'');assert.equal(r.entry().hidden,true);
  assert.match(r.byId('phone-verification').textContent,/أكد الخادم اكتمال التحقق/);
  assert.equal(r.calls.some(call=>call.path.includes('482913')),false);
  assert.equal(r.location.href,'/account');
});

test('a previously received code can be checked without requesting another message',async()=>{
  const r=await runtime();await r.open();await r.click('لدي رمز تحقق');
  r.code().value='482913';await r.submit();
  assert.equal(r.calls.some(call=>call.path.endsWith('/verify/start')),false);
  assert.equal(r.server.user.phone_verified,true);
});

test('invalid code validation and provider rejection retain input without claiming verification',async()=>{
  const r=await runtime();await r.open();await r.start();
  r.code().value='bad-code';await r.submit();
  assert.equal(r.calls.some(call=>call.path.endsWith('/verify/check')),false);
  r.code().value='000000';await r.submit();
  assert.equal(r.code().value,'000000');assert.equal(r.server.user.phone_verified,false);
  assert.equal(r.button('تأكيد رمز التحقق').disabled,false);
  assert.match(r.byId('phone-verification').textContent,/الرمز غير صحيح/);
  assert.doesNotMatch(r.byId('phone-verification').textContent,/المحاولات المتاحة عند الإرسال: 5/);
});

for(const[reason,status]of [['VERIFICATION_EXPIRED',410],['VERIFICATION_ATTEMPTS_EXHAUSTED',429],['NO_PENDING_VERIFICATION',409]]){
  test(reason+' disables the spent check and a successful resend replaces its code',async()=>{
    const r=await runtime({onCheck:()=>{throw failure(reason,status);}});await r.open();await r.start();
    r.code().value='482913';await r.submit();
    assert.equal(r.code().value,'482913');assert.equal(r.button('تأكيد رمز التحقق').disabled,true);
    await r.click('إعادة إرسال رمز SMS');
    assert.equal(r.code().value,'');assert.equal(r.button('تأكيد رمز التحقق').disabled,false);
    assert.equal(r.server.user.phone_verified,false);
  });
}

test('advertised expiry disables the check and page exit clears the in-memory code',async()=>{
  const r=await runtime();await r.open();await r.start();r.code().value='482913';
  r.advance(300001);assert.equal(r.button('تأكيد رمز التحقق').disabled,true);
  assert.match(r.byId('phone-verification').textContent,/الموعد المعلن لانتهاء الرمز/);
  r.events.pagehide();assert.equal(r.code().value,'');
});

test('lost check acknowledgement keeps input until refreshed account state confirms completion',async()=>{
  const r=await runtime({onCheck:()=>{throw new TypeError('Failed to fetch');}});await r.open();await r.start();
  r.code().value='482913';await r.submit();
  assert.equal(r.code().value,'482913');assert.match(r.byId('phone-verification').textContent,/قد تكون العملية اكتملت/);
  assert.match(r.byId('phone-verification').textContent,/غير موثّق/);
  r.server.user.phone_verified=true;await r.click('تحديث حالة التحقق');
  assert.equal(r.code().value,'');assert.match(r.byId('phone-verification').textContent,/أكد الخادم اكتمال التحقق/);
});

test('a lost send acknowledgement allows received-code entry without reporting a successful send',async()=>{
  const r=await runtime({onStart:()=>{throw new TypeError('Failed to fetch');}});await r.open();await r.start();
  assert.equal(r.entry().hidden,false);assert.equal(r.button('تأكيد رمز التحقق').disabled,false);
  assert.match(r.byId('phone-verification').textContent,/تعذر تأكيد طلب الإرسال/);
  assert.doesNotMatch(r.byId('phone-verification').textContent,/قبلت خدمة التحقق طلب/);
});

test('capability loss and an expired session preserve the code while preventing further checks',async()=>{
  const r=await runtime({onCheck:()=>{throw failure('LOGIN_REQUIRED',401);}});await r.open();await r.start();
  r.code().value='482913';await r.submit();
  assert.equal(r.code().value,'482913');assert.equal(r.button('تأكيد رمز التحقق').disabled,true);
  assert.ok(walk(r.byId('phone-verification')).some(node=>node.tag==='a'&&node.attrs.href==='/account/login'&&!node.hidden));
  r.server.configured=false;await r.click('تحديث حالة التحقق');
  assert.equal(r.code().value,'482913');assert.equal(r.button('تأكيد رمز التحقق').disabled,true);
  r.server.configured=true;await r.click('تحديث حالة التحقق');
  assert.equal(r.button('تأكيد رمز التحقق').disabled,false);
  assert.equal(r.calls.filter(call=>call.path.endsWith('/verify/check')).length,1);
});

test('an already verified account keeps its proof even when sending is unavailable',async()=>{
  const r=await runtime({verified:true,configured:false});await r.open();
  assert.match(r.byId('phone-verification').textContent,/تم التحقق من ملكية رقم الهاتف/);
  assert.equal(r.calls.some(call=>call.path==='/api/auth/options'||call.path.includes('/verify/')),false);
  assert.equal(r.button('طلب رمز SMS').hidden,true);
});

test('already verified start response displays verified state and never asks for a code',async()=>{
  const r=await runtime({onStart:server=>({verified:true,phone:server.user.phone})});await r.open();await r.start();
  assert.equal(r.entry().hidden,true);assert.equal(r.button('طلب رمز SMS').hidden,true);
  assert.match(r.byId('phone-verification').textContent,/أكد الخادم اكتمال التحقق/);
});

test('a malformed successful response cannot create a verified state',async()=>{
  const r=await runtime({onCheck:()=>({valid:true})});await r.open();await r.start();r.code().value='482913';await r.submit();
  assert.equal(r.code().value,'482913');assert.match(r.byId('phone-verification').textContent,/غير موثّق/);
  assert.match(r.byId('phone-verification').textContent,/تعذر تأكيد نتيجة التحقق/);
});

test('rate limiting and provider unavailability remain distinct from a sent message',async()=>{
  for(const[reason,status,expected]of [['VERIFICATION_RATE_LIMITED',429,/الحد المسموح/],['PHONE_VERIFICATION_UNAVAILABLE',503,/خدمة التحقق غير متاحة الآن/]]){
    const r=await runtime({onStart:()=>{throw failure(reason,status);}});await r.open();await r.start();
    assert.equal(r.entry().hidden,true);assert.match(r.byId('phone-verification').textContent,expected);
    assert.doesNotMatch(r.byId('phone-verification').textContent,/قبلت خدمة التحقق طلب/);
  }
});

test('one send is issued while another is pending, and stale account identity blocks continuation',async()=>{
  let release;const pending=new Promise(resolve=>release=resolve);
  const r=await runtime({onStart:()=>pending});await r.open();
  const sending=r.start();await r.start();assert.equal(r.calls.filter(call=>call.path.endsWith('/verify/start')).length,1);
  release({sent:true,attempts_left:5});await sending;
  r.code().value='482913';r.server.user.id='different-owner';await r.click('تحديث حالة التحقق');
  assert.equal(r.code().value,'482913');assert.equal(r.button('تأكيد رمز التحقق').disabled,true);
  assert.match(r.byId('phone-verification').textContent,/الحساب المفتوح تغيّر/);
});

test('phone binding retains failed input, signs out on confirmed success and resumes only as the same account',async()=>{
  const r=await runtime({phone:null});
  const phone=r.field('رقم الهاتف للدخول'),password=r.field('كلمة مرور الحساب الحالية');
  phone.value='+967777123456';password.value='wrong';
  await r.byId('phone-login').handlers.submit({preventDefault(){}});
  assert.equal(phone.value,'+967777123456');assert.equal(password.value,'wrong');
  assert.match(r.byId('phone-login').textContent,/كلمة مرور الحساب الحالية غير صحيحة/);
  password.value='Current-Password!';await r.byId('phone-login').handlers.submit({preventDefault(){}});
  assert.equal(password.value,'');assert.equal(r.csrf.at(-1),'');assert.equal(r.server.user.phone_verified,false);
  assert.match(r.byId('phone-login').textContent,/تم ربط رقم الدخول وإنهاء الجلسات/);
  await r.click('متابعة بعد تسجيل الدخول');
  assert.ok(r.byId('phone-verification'));assert.match(r.byId('phone-verification').textContent,/غير موثّق/);
  assert.equal(r.calls.some(call=>call.path.includes('/verify/')),false);
});

test('an uncertain binding acknowledgement can be reconciled without a second binding request',async()=>{
  const r=await runtime({phone:null,onBind:(body,server)=>{server.user.phone=body.phone;throw new TypeError('Failed to fetch');}});
  r.field('رقم الهاتف للدخول').value='+967777123456';r.field('كلمة مرور الحساب الحالية').value='Current-Password!';
  await r.byId('phone-login').handlers.submit({preventDefault(){}});
  assert.match(r.byId('phone-login').textContent,/تعذر تأكيد نتيجة الربط/);
  assert.equal(r.field('رقم الهاتف للدخول').value,'+967777123456');
  await r.click('متابعة بعد تسجيل الدخول');
  assert.ok(r.byId('phone-verification'));
  assert.equal(r.calls.filter(call=>call.path==='/api/auth/phone').length,1);
  assert.equal(r.server.user.phone_verified,false);
});
