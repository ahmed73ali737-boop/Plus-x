// Local guide. Optional account commands use the native session adapter. No credential storage.
(() => {
  'use strict';
  const product = {
  "name": [
    "إيفنتنا",
    "Eventna"
  ],
  "topic": [
    "تنظيم فعالية",
    "Organize an event"
  ],
  "start": [
    "قدّم طلب الحساب ثم تابع قرار الإدارة برقم الطلب. بعد الموافقة افتح مساحة العمل لاختيار الباقة وتأكيد شروطها.",
    "Request access and keep your reference. After approval, select an offer and confirm its terms in your workspace."
  ],
  "links": [
    [
      "طلب حساب",
      "Request access"
    ],
    [
      "اختيار الباقة",
      "Compare plans"
    ],
    [
      "إدارة الاشتراك والفواتير",
      "Billing and tenants"
    ],
    [
      "استعادة الحساب",
      "Recover account"
    ]
  ],
  "faq": [
    [
      "لمن صُمّم النظام؟",
      "الفئة المستفيدة هي منظّمو المعارض والفعاليات. نظّم المعارض والفعاليات وتابع حضور ضيوفك."
    ],
    [
      "كيف أبدأ؟",
      "تراجع الإدارة طلب التسجيل أولًا. يختار مالك المساحة الباقة ويؤكدها بعد الدخول. إنشاء الحساب وحده لا يفعّل اشتراكًا."
    ],
    [
      "ما البيانات التي تحفظها هذه الصفحة؟",
      "يحفظ المتصفح المظهر عند توفر التخزين. إذا فعّلت المزامنة، تُحفظ نسخة في حسابك. تبقى أذونات الإشعارات على الجهاز. تخضع العمليات داخل النظام لصلاحيات الحساب وسياسات الجهة المشغّلة."
    ]
  ],
  "quick": [
    "كيف أتابع طلب حساب منظّم الفعالية؟",
    "How do I track an organizer account request?"
  ]
};
  const boot = () => {
    if (document.getElementById('product-experience')) return;
    const journey = document.getElementById('service-journey');
    const links = journey ? [...journey.querySelectorAll('a')] : [];
    // Never dispatch changes to an account form with a similarly named field.
    const mode = journey && document.body.dataset.product && document.querySelector('select#mode');
    const siteDefault = 'night';
    const english = new Map([
      ['الخصائص','Features'], ['الباقات والاشتراك','Plans and access'], ['الأخبار','News'],
      ['الأسئلة الشائعة','FAQ'], ['دخول','Sign in'], ['تسجيل الدخول','Sign in'], ['أخبار المنتج','Product news'],
      ['خصائص النظام','Features'], ['العودة إلى الأعلى ↑','Back to top ↑'], ['نهاري','Light'],
      ['ليلي','Dark'],['ورقي','Paper'],['متوازن','Balanced'],['استوديو','Studio'],['تحريري','Editorial'],
      ['الباقات','Plans'],['الاشتراك','Subscription'],['استكشاف','Explore'],['الباقات المنشورة','Published plans'],
      ['مساعدة','Help'],['استعادة الحساب','Recover account'],['إنشاء حساب','Create account'],
      ['تقديم طلب حساب ←','Request access →'],['التسجيل','Register'],...product.links
    ]);
    const captions = journey ? [...document.querySelectorAll('header a,footer a,#style option,#mode option,.hero .actions a,main>section>h2,.line h2')]
      .filter(el=>!el.childElementCount && !journey.contains(el) && english.has(el.textContent.trim()))
      .map(el=>[el,el.textContent]) : [];
    const key = 'experience.v1.' + product.name[1];
    const fonts = {default:'', sans:'Tahoma, Arial, sans-serif', serif:'"Noto Naskh Arabic", "Times New Roman", serif', system:'system-ui, sans-serif'};
    const colors = {default:'', teal:'#006b65', blue:'#254dcc', plum:'#843981', clay:'#993f1b'};
    const base = {language:'ar', font:'default', size:'100', theme:'native', color:'default', motion:false, updates:true, network:true, desktop:false};
    const valid = {language:['ar','en'], font:Object.keys(fonts), size:['90','100','110','120','135'], theme:['native','system','day','night','paper'], color:Object.keys(colors)};
    const prefs = {...base};
    let durable = true;
    function readLocal() {
      let stored;
      try { stored=JSON.parse(localStorage.getItem(key) || '{}'); }
      catch { durable=false; return; }
      if (!stored || typeof stored!=='object' || Array.isArray(stored)) return;
      const next={...base};
      for (const k of Object.keys(base)) {
        if (!Object.hasOwn(stored,k)) continue;
        if (valid[k] ? !valid[k].includes(stored[k]) : typeof stored[k]!=='boolean') return;
        next[k]=stored[k];
      }
      durable=true;
      Object.assign(prefs,next);
      return true;
    }
    readLocal();
    const tr = (ar,en) => prefs.language === 'en' ? en : ar;
    const pick = pair => tr(...pair);
    const node = (tag, text, cls) => {
      const el = document.createElement(tag);
      if (text != null) el.textContent = text;
      if (cls) el.className = cls;
      return el;
    };
    const button = (title, fn, cls) => {
      const b = node('button',title,cls);
      b.type = 'button';
      b.addEventListener('click',fn);
      return b;
    };
    const mount = node('div');
    mount.id = 'product-experience';
    if (!journey) mount.classList.add('compact');
    const root = mount.attachShadow({mode:'open'});
    const launcher = button('',()=>show('settings'),'launcher');
    launcher.setAttribute('part','launcher');
    const panel = node('dialog');
    panel.setAttribute('aria-labelledby','guide-title');
    const head = node('header'), title = node('strong'), tabs = node('nav'), view = node('section'), foot = node('footer');
    title.id = 'guide-title';
    const close = button('×',()=>panel.close(),'close');
    head.append(title,close);
    panel.append(head,tabs,view,foot);
    const toast = node('div',null,'guide-toast');
    toast.setAttribute('role','status');
    root.append(launcher,panel,toast);
    document.body.append(mount);

    function sheet(target) {
      if ('adoptedStyleSheets' in target && window.CSSStyleSheet?.prototype.replaceSync) {
        const style = new CSSStyleSheet();
        target.adoptedStyleSheets = [...target.adoptedStyleSheets, style];
        return text => style.replaceSync(text);
      }
      const style = node('style');
      (target.head || target).append(style);
      return text => { style.textContent = text; };
    }
    const stylePanel = sheet(root), stylePage = sheet(document);
    const night = matchMedia('(prefers-color-scheme: dark)');
    const labels = {settings:['الإعدادات','Settings'], guide:['دليل الاستخدام','Roadmap'], faq:['المساعدة','Help'], chat:['شات المساعد','Assistant chat'], alerts:['الإشعارات','Alerts'], transfer:['نقل الإعدادات','Transfer'],cloud:['الحساب والدعم','Account & support']};
    const original = journey ? [...journey.querySelectorAll('h2,p,a')].map(el=>[el,el.textContent]) : [];
    const originalDir = journey?.dir;
    let current = 'settings', messages = [], events = [], timeout;
    const save = () => {
      companion?.changed();
      try { localStorage.setItem(key, JSON.stringify(prefs)); durable = true; }
      catch { durable = false; }
    };
    const css = `.cloud-actions{display:flex;gap:8px;flex-wrap:wrap;margin-block:0 12px}
.cloud-actions button{flex:1 1 auto}
section [hidden]{display:none!important}
:host{all:initial;direction:inherit;line-height:1.6;--line:color-mix(in srgb,var(--text) 16%,var(--bg));--tint:color-mix(in srgb,var(--a) 9%,var(--bg))}
*{box-sizing:border-box}
button,select,input{font:inherit;line-height:1.45;min-width:0;min-height:42px;padding:.5em .8em;border:1px solid var(--line);border-radius:12px;color:var(--text);background:var(--bg)}
button,select,summary,input[type=checkbox]{cursor:pointer}
button{font-weight:600;font-size:.88em}
button:disabled{cursor:auto;opacity:.72}
button:hover:not(:disabled),[aria-pressed=true]{background:var(--tint);color:var(--a);border-color:var(--a)}
:focus-visible{outline:3px solid var(--a);outline-offset:2px}
.launcher,.guide-toast{position:fixed;bottom:calc(var(--launcher-b,16px) + env(safe-area-inset-bottom));left:16px;max-width:calc(100vw - 32px);z-index:var(--launcher-z,1500);box-shadow:0 6px 22px #09222f25;border-radius:26px;line-height:1.5;font-size:14px;padding:10px 17px}
.launcher,.primary{background:var(--hue);color:white;border:1px solid #ffffff80}
.guide-toast{bottom:calc(var(--toast-b,68px) + env(safe-area-inset-bottom));z-index:1500;background:var(--text);color:var(--bg)}
.guide-toast:empty,.log:empty,.feed:empty{display:none}
dialog{width:min(478px,calc(100vw - 20px));padding:0;max-height:92vh;max-height:92dvh;border:1px solid var(--line);border-radius:24px;box-shadow:0 24px 90px #051f3040;color:var(--text);background:var(--bg);line-height:1.6;overflow:auto}
dialog[open]{display:flex;flex-direction:column}
dialog::backdrop{background:#0e202d78;backdrop-filter:blur(3px)}
header,nav,label,form{display:flex;gap:9px;align-items:center}
header,label{justify-content:space-between}
header{padding:16px 20px 8px;font-size:1.15em}
.close{font-size:24px;line-height:1;width:42px;padding:0;border-radius:50%}
nav{padding:4px 16px 12px;gap:5px;flex-wrap:wrap;border-bottom:1px solid var(--line)}
nav button{padding:.32em .58em;font-size:.8em;border-color:transparent;min-height:36px}
section{padding:18px 21px;overflow-y:auto;min-height:108px;overscroll-behavior:contain}
footer{padding:12px 20px;background:var(--tint);font-size:.78em;color:var(--text)}
label{margin-bottom:12px;font-size:.94em}
select{width:51%}
input[type=checkbox]{accent-color:var(--hue);width:23px;height:23px;min-height:23px;flex:none}
input:not([type=checkbox]){width:100%}
h3{margin:0 0 10px;color:var(--a);font-size:1.08em}
p{margin:.5em 0 1em;font-size:.9em}
ol{padding-inline-start:1.4em}
li{padding:.45em 0;border-bottom:1px solid var(--line)}
li::marker{font-weight:bold;color:var(--a)}
.route{color:var(--a);display:block;padding:5px 0;font-weight:600;text-underline-offset:4px}
summary{padding:13px 0;font-weight:600}
details{border-bottom:1px solid var(--line);font-size:.94em}
details[open]{padding-bottom:12px}
.log{max-height:30vh;overflow:auto;overscroll-behavior:contain}
.mine,.reply,.feed{white-space:pre-wrap;overflow-wrap:anywhere;border-radius:16px;margin:10px 0;padding:12px 14px;font-size:.92em;background:var(--tint)}
.mine{margin-inline-start:auto;width:fit-content;background:var(--hue);color:white}
.reply button{display:block;margin-top:.5em}
form{margin:12px 0}
@media(max-width:600px){.launcher{left:10px;bottom:calc(var(--launcher-mb,11px) + env(safe-area-inset-bottom));font-size:0;width:44px;height:44px;padding:0}.launcher::after{content:"⚙︎";font:23px/1 system-ui}input,select{font-size:16px}header{padding-block:8px 2px}nav{padding:5px 10px}section{padding:14px}footer{padding:8px 12px}}
@media(max-height:520px){dialog[open]{display:block}section{overflow:visible}.log{max-height:140px}}
:host(.compact) .launcher{width:44px;height:44px;left:14px;bottom:calc(14px + env(safe-area-inset-bottom));padding:0;font-size:0;border-radius:50%;display:flex;align-items:center;justify-content:center}
:host(.compact) .launcher::after{content:"";width:22px;height:22px;background:currentColor;mask:center/contain no-repeat url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='1.7' stroke-linecap='round'%3E%3Cpath d='M3 7h3m6 0h9M3 17h9m6 0h3'/%3E%3Ccircle cx='9' cy='7' r='3'/%3E%3Ccircle cx='15' cy='17' r='3'/%3E%3C/svg%3E")}
@media print{.launcher,.guide-toast,dialog[open]{display:none}}
.file{align-items:stretch;flex-direction:column;gap:6px;margin:14px 0}
input[type=file]{padding:6px;font-size:.86em}
input::file-selector-button,kbd{font:inherit;color:var(--a);border-radius:8px;padding:.24em .6em;border:1px solid var(--line);background:var(--tint)}
input::file-selector-button{cursor:pointer}
kbd{direction:ltr;display:inline-block;font-size:.9em;white-space:nowrap}
.hint,.matches{color:var(--a);font-size:.8em;margin:1em 0 0}
.account{border-bottom:1px solid var(--line);margin-bottom:1em;padding-bottom:1em}
section [role=status]:not(:empty){border-inline-start:3px solid var(--a);padding:10px 12px;margin:12px 0;background:var(--tint);border-radius:10px;font-size:.92em}
section [role=status] p{margin-top:0}
section [role=status] p:last-child{margin-bottom:0}
`;
    function apply() {
      const theme = prefs.theme === 'system' ? (night.matches ? 'night':'day') : prefs.theme;
      const dark = theme === 'night' || (theme === 'native' && (mode?.value === 'night' || (!mode && night.matches)));
      const hue = colors[prefs.color] || '#08665c';
      const font = fonts[prefs.font];
      const accent = dark ? 'color-mix(in srgb,'+hue+' 46%,white)' : hue;
      const background = dark ? '#14212b' : theme === 'paper' ? '#fff9ef' : '#fff';
      const text = dark ? '#f0f6fa' : '#182c35';
      const ltr = prefs.language === 'en';
      mount.dir = ltr ? 'ltr' : 'rtl';
      mount.lang = prefs.language;
      panel.dir = mount.dir;
      launcher.textContent = tr('⚙  الإعدادات والمساعدة','⚙  Settings & help');
      launcher.setAttribute('aria-haspopup','dialog');
      launcher.setAttribute('aria-label',tr('الإعدادات والمساعدة','Settings and help'));
      launcher.title = launcher.getAttribute('aria-label');
      for (const [el,ar] of captions) {
        el.lang = prefs.language;
        el.textContent = tr(ar,english.get(ar.trim()));
      }
      close.setAttribute('aria-label',tr('إغلاق','Close'));
      title.textContent = pick(product.name);
      const stacked = !journey;
      stylePanel(css + `
        :host,dialog {--bg:${background};--text:${text};--hue:${hue};--a:${accent};--launcher-b:${stacked?'68px':'16px'};--launcher-mb:${stacked?'64px':'11px'};--toast-b:${stacked?'120px':'68px'};--launcher-z:${stacked?'70':'1500'};color-scheme:${dark?'dark':'light'};font-family:${font||'system-ui,sans-serif'};font-size:${16*Number(prefs.size)/100}px}
      `);
      if (mode && theme !== 'native' && mode.value !== theme && [...mode.options].some(o=>o.value===theme)) {
        mode.value = theme;
        mode.dispatchEvent(new Event('change',{bubbles:true}));
      }
      if (journey) {
        journey.dir = ltr ? 'ltr' : originalDir;
        journey.lang = prefs.language;
        for (const [el,ar] of original) {
          const english = el.matches('h2') ? product.topic[1] : el.matches('p') ? product.start[1] : product.links[links.indexOf(el)]?.[1];
          if (english && el.childElementCount === 0) el.textContent = tr(ar,english);
        }
      }
      let rules = '';
      if (font) rules += `html body,body :is(h1,h2,h3,h4,p,label,summary,button,select,input,textarea,td,th,li,a){font-family:${font}!important}`;
      if (prefs.size !== '100') rules += `html{font-size:${prefs.size}%!important}body :where(p,li,summary,td,th,input,select,textarea,button,label){font-size:1rem!important;line-height:1.65!important}`;
      if (prefs.motion) rules += 'html,body *,body *::after,body *::before{scroll-behavior:auto!important;animation-duration:.01ms!important;transition-duration:.01ms!important;animation-iteration-count:1!important}';
      if (prefs.color !== 'default') rules += `html body{--brand:${hue}!important;--accent:${accent}!important}body :is(a,button,input,select,textarea):focus-visible{outline:3px solid ${accent}!important;outline-offset:3px}body :is(a.btn.primary,button.primary){background:${hue}!important;color:#fff!important}`;
      if (!mode && theme !== 'native') rules += `html body{color-scheme:${dark?'dark':'light'};--bg:${background}!important;--surface:${background}!important;--ink:${text}!important;--text:${text}!important;background-color:${background}!important;color:${text}!important}`;
      stylePage(rules);
      foot.textContent = durable ? tr('يُحفظ المظهر محليًا، وفي حسابك عند تفعيل المزامنة.','Display settings are saved locally and to your account if you enable sync.') : tr('التخزين المحلي محظور. لا تبقى نسخة على الجهاز.','Local storage unavailable. No copy is kept on this device.');
    }
    const set = (k,v) => {
      prefs[k] = v;
      if (k==='theme') restoreMode();
      save();
      apply();
      if (k === 'language') render(k);
    };
    function select(k, ar, en, options) {
      const label = node('label',tr(ar,en));
      const input = node('select');
      input.name = k;
      for (const [value,titles] of Object.entries(options)) input.add(new Option(pick(titles),value));
      input.value = prefs[k];
      input.onchange = () => set(k,input.value);
      label.append(input);
      view.append(label);
    }
    function toggle(k,ar,en) {
      const label = node('label',tr(ar,en));
      const input = node('input');
      input.type = 'checkbox';
      input.name = k;
      input.checked = prefs[k];
      input.onchange = () => set(k,input.checked);
      label.append(input);
      view.append(label);
    }
    const choices = {
      font:{default:['خط النظام الأصلي','Original'],sans:['تاهوما','Tahoma'],serif:['نسخي / مزخرف','Serif'],system:['خط الجهاز','Device']},
      theme:{native:['مظهر التطبيق','Application'],system:['حسب الجهاز','Device'],day:['فاتح','Light'],night:['داكن','Dark'],paper:['ورقي','Paper']},
      color:{default:['الأصلي','Original'],teal:['فيروزي','Teal'],blue:['أزرق','Blue'],plum:['بنفسجي','Plum'],clay:['طيني','Clay']},
    };
    // Share only appearance. Device alert permissions, chat and account data stay out.
    const displayFields = [...Object.keys(valid), 'motion'];
    const snapshot = () => Object.fromEntries(displayFields.map(k=>[k,prefs[k]]));
    function isDisplay(data) {
      return data && typeof data === 'object' && !Array.isArray(data) &&
        Object.keys(data).length === displayFields.length &&
        displayFields.every(k=>Object.hasOwn(data,k) &&
          (k==='motion' ? typeof data[k]==='boolean' : valid[k].includes(data[k])));
    }
    function applyDisplay(data) {
      if (!isDisplay(data)) return;
      Object.assign(prefs,data);
      restoreMode();
      save();
      apply();
      show('settings');
    }
    function restoreMode() {
      if (mode && prefs.theme==='native' && siteDefault && mode.value!==siteDefault) {
        mode.value=siteDefault;
        mode.dispatchEvent(new Event('change',{bubbles:true}));
      }
    }
    function exportDisplay() {
      const file = {format:'display-v1',product:product.name[1],display:snapshot()};
      const blob = new Blob([JSON.stringify(file,null,2)],{type:'application/json'});
      const href = URL.createObjectURL(blob);
      const link = node('a');
      link.download = 'display-settings.json';
      link.href = href;
      link.click();
      setTimeout(()=>URL.revokeObjectURL(href),30000);
    }
    function preview(target,data,active=()=>true) {
      const summary = node('p',[
        data.language==='ar'?'العربية':'English', data.size+'%',
        ...['font','theme','color'].map(k=>pick(choices[k][data[k]])),
        data.motion ? tr('حركة مخفّضة','Reduced motion') : tr('حركة عادية','Normal motion')
      ].join(' · '));
      const accept = button(tr('تطبيق على هذا الجهاز','Apply on this device'),()=>{
        if (active()) applyDisplay(data);
        else target.replaceChildren(node('p',tr('تغيّر الحساب. أعد فتح اللوحة.','Account changed. Reopen this panel.')));
      },'primary');
      accept.dataset.action='apply';
      target.append(summary,accept);
    }
    function accountControls(api) {
      const block = node('div',null,'account');
      block.append(node('h3',tr('إعدادات حسابي','My account settings')));
      view.append(block);
      if (api.open) {
        block.append(button(tr('فتح إعدادات الحساب','Open account settings'),()=>{
          panel.close();
          api.open();
        }));
        return;
      }
      const status = node('div');
      status.setAttribute('role','status');
      const read = button(tr('قراءة نسخة الحساب','Read account copy'),()=>request(false));
      const write = button(tr('حفظ المظهر الحالي في حسابي','Save current display to account'),()=>request(true));
      read.dataset.action='read';
      write.dataset.action='save';
      write.disabled=true;
      let revision;
      async function request(push) {
        if (read.disabled || (push && write.disabled)) return;
        read.disabled=write.disabled=true;
        status.textContent=tr('جارٍ الاتصال…','Connecting…');
        try {
          const result = await (push ? api.save(snapshot(),revision) : api.read());
          if (!status.isConnected || !panel.open) return;
          if (!Number.isSafeInteger(result.revision) || result.revision<0 ||
              (result.revision===0 ? result.display!==null || push : !isDisplay(result.display))) throw Error();
          revision=result.revision;
          status.replaceChildren(node('p',push ? tr('حُفظت النسخة في حسابك.','Saved to your account.') :
            revision ? tr('المظهر المحفوظ في حسابك','Saved account display') :
            tr('لا توجد نسخة محفوظة بعد.','No saved display yet.')));
          if (result.display) preview(status,result.display,api.active);
          write.disabled=false;
        } catch (error) {
          status.textContent=error.status===409 ?
            tr('تغيّرت النسخة على جهاز آخر. اقرأها مجددًا قبل الحفظ.','Another device updated this copy. Read it again before saving.') :
            tr('تعذّر الاتصال بحسابك. تحقق من الشبكة وتسجيل الدخول.','Account unavailable. Check your connection and sign-in.');
        } finally { read.disabled=false; }
      }
      block.append(read,status,write);
    }
    let companion, connection;
    function cloud() {
      const host=node('div',tr('فتح خدمات الحساب…','Opening account services…'));
      view.append(host);
      const live=()=>host.isConnected && panel.open && current==='cloud';
      if (!connection) {
        connection=import('/_companion/v1/client.mjs').then(module=>{
          companion=module.connect({
            tr,node,button,show,snapshot,valid:isDisplay,product:product.name[1],
            apply(data){
              if(!isDisplay(data))return;
              Object.assign(prefs,data);
              restoreMode();
              save();apply();
              if(panel.open && current==='settings') render();
            },
            notify(text) {
              const target=panel.open?foot:toast;
              target.textContent=text;
              clearTimeout(timeout);
              timeout=setTimeout(()=>{toast.textContent='';apply();},4500);
            }
          });
          return companion;
        });
      }
      connection.then(client=>{if(live())return client.mount(host,live);}).catch(()=>{
        connection=null;
        if(live())host.replaceChildren(
          node('p',tr('خدمة الحساب غير متاحة على هذا العنوان. يمكنك متابعة العمل محليًا أو فتح النظام بعد تسجيل الدخول.','Account services are unavailable at this address. Continue locally or open the signed-in app.')),
          button(tr('نقل الإعدادات','Transfer settings'),()=>show('transfer')),
          button(tr('فتح دليل النظام','Open roadmap'),()=>show('guide')));
      });
    }
    function transfer() {
      if (!journey) {
        let api;
        document.dispatchEvent(new CustomEvent('display:connect',{detail:value=>{ api=value; }}));
        if (api) accountControls(api);
        else nativeLink(/(?:^#\/?|\/)(account|settings|preferences)\/?$/i,'إعدادات التطبيق','App settings');
      } else {
        const settingsLink=document.querySelector('header a[href="#settings"]');
        if (settingsLink && settingsLink.getClientRects().length) {
          const link=node('a',tr('إعدادات الموقع والحساب','Site and account settings'),'route');
          link.href='#settings';
          link.onclick=()=>panel.close();
          view.append(link);
        }
      }
      view.append(node('h3',tr('نقل إعدادات العرض','Transfer display settings')),
        node('p',tr('احفظ ملفًا لفتحه في هذا النظام على جهاز آخر. يتضمن لغة الدليل والخط وحجمه والمظهر واللون والحركة فقط.','Save a file for this system on another device. Only the guide language, font, size, theme, accent and motion are included.')));
      const download = button(tr('تنزيل ملف الإعدادات','Download settings'),exportDisplay);
      download.dataset.action='export';
      const label = node('label',tr('معاينة ملف من جهازك','Preview a file from this device'),'file');
      const input = node('input');
      input.type='file';
      input.accept='.json,application/json';
      const status = node('div');
      status.setAttribute('role','status');
      label.append(input);
      input.onchange=async()=>{
        status.replaceChildren();
        const file=input.files[0];
        if (!file) return;
        input.disabled=true;
        try {
          if (file.size>4096) throw Error();
          const data=JSON.parse(await file.text());
          if (data.format!=='display-v1' || data.product!==product.name[1] ||
              Object.keys(data).length!==3 || !isDisplay(data.display)) throw Error();
          preview(status,data.display);
        } catch {
          status.textContent=tr('اختر ملف إعدادات صالحًا لهذا النظام بحجم لا يتجاوز ٤ كيلوبايت.','Choose a valid settings file for this system up to 4 KB.');
        } finally { input.disabled=false; input.value=''; }
      };
      view.append(download,label,status);
    }
    function settings() {
      select('language','لغة الدليل والمساعد','Guide and assistant language',{ar:['العربية','العربية'],en:['English','English']});
      select('font','نوع الخط','Typeface',choices.font);
      select('size','حجم النص','Text size',Object.fromEntries(valid.size.map(x=>[x,[x+'%',x+'%']])));
      select('theme','المظهر','Appearance',choices.theme);
      select('color','لون التمييز','Accent',choices.color);
      toggle('motion','تقليل الحركة','Reduce motion');
      view.append(button(tr('استعادة الإعدادات الأصلية','Restore defaults'),()=>{
        Object.assign(prefs,base);
        restoreMode();
        save();apply();render('language');
      }));
      const hint=node('p',tr('اختصار دليل الاستخدام','Roadmap shortcut'),'hint');
      hint.append(' ',node('kbd','Alt + Shift + K'));
      view.append(hint);
    }
    function route(i) {
      const source = links[i];
      if (!source || !['http:','https:'].includes(source.protocol)) return null;
      const a = node('a',pick(product.links[i]),'route');
      a.href = source.href;
      a.onclick = ()=>panel.close();
      return a;
    }
    // Offer only destinations already visible in this authenticated interface.
    // The app owns the link, active tenant, router and authorization decision.
    function nativeLink(pattern, ar, en) {
      if (journey) return;
      const link = [...document.querySelectorAll('a[href]')].find(a =>
        a.origin===location.origin && !a.hasAttribute('download') && a.getClientRects().length &&
        !a.closest('[hidden],[inert],[aria-disabled=true]') && pattern.test(a.getAttribute('href')));
      if (link) view.append(button(tr(ar,en),()=>{
        panel.close();
        if (link.isConnected && link.getClientRects().length && link.origin===location.origin && pattern.test(link.getAttribute('href'))) link.click();
      }));
    }
    function guide() {
      view.append(node('h3',pick(product.topic)),node('p',pick(product.start)));
      const search = node('input');
      search.type='search';
      search.placeholder=tr('ابحث عن خدمة أو خطوة…','Find a service or step…');
      search.setAttribute('aria-label',search.placeholder);
      const list=node('ol'), count=node('p',null,'matches');
      count.setAttribute('role','status');
      function update() {
        list.replaceChildren();
        const terms = normalize(search.value).split(' ');
        for (const [i,pair] of product.links.entries()) {
          const text = normalize(pair.join(' '));
          if (!terms.every(term=>text.includes(term))) continue;
          const row = node('li');
          row.value=i+1;
          row.append(route(i) || node('strong',pick(pair)));
          list.append(row);
        }
        count.textContent=list.childElementCount ?
          tr('المحطات المطابقة','Matching steps')+' · '+list.childElementCount :
          tr('لم نجد هذه الخدمة. جرّب كلمة أقصر أو اسأل المساعد.','No step found. Try a shorter word or ask the assistant.');
      }
      search.oninput=update;
      view.append(search,count,list);
      update();
      view.append(node('p',tr('اختر المحطة المناسبة لدورك. قد يتطلب فتح الخدمة تسجيل الدخول أو موافقة الجهة.','Choose a task for your role. Sign-in or organization approval may be required.')));
      if (!journey) {
        nativeLink(/(?:^#\/?|\/)(profile|account|settings|preferences)\/?$/i,'إعدادات حسابي','Account settings');
        nativeLink(/(?:^#\/?|\/)(help|faqs|support)\/?$/i,'دعم مساحة العمل','Workspace support');
      }
      view.append(button(tr('اسأل المساعد عن الخطوات','Ask about the steps'),()=>show('chat'),'primary'));
    }
    function topics() {
      const intro = pick(product.start);
      return [
        [tr('كيف أبدأ؟','How do I start?'),intro,tr('تسجيل دخول حساب اشتراك تفعيل انشاء باقة سعر دفع رسوم كيف ابدا','register signup login account activate payment plans billing price'),0],
        ...product.links.map((pair,i)=>[pick(pair),intro,'',i]),
        [tr('كيف أغيّر الخط والمظهر؟','How do I change the appearance?'),tr('افتح الإعدادات واختر الخط والحجم والمظهر واللون. يمكنك ربط المظهر بتفضيل الجهاز.','Open Settings to change the typeface, size, theme and accent or follow the device.'),tr('الوان ثيم لون خط حجم مود ليلي داكن لغة','mode font size theme color dark language'),'settings'],
        [tr('كيف أوقف إشعارات هذا الموقع؟','How do I silence this site?'),tr('افتح الإشعارات وأوقف التنبيهات المطلوبة. لا تتغير رسائل حسابك أو رموز التحقق.','Open Alerts and disable the events you want to silence. Account notices and verification codes are unaffected.'),tr('تنبيه اشعار تنبيهات اشعارات','notifications alert'),'alerts'],
        [tr('كيف أنقل مظهر الدليل لجهاز آخر؟','How do I move my display to another device?'),tr('افتح نقل الإعدادات ونزّل الملف. افتح الملف من اللوحة نفسها في الجهاز الآخر، وراجع المعاينة ثم اختر التطبيق.','Open Transfer and download the file. On the other device, preview that file in Transfer and choose Apply.'),tr('نقل استيراد تصدير نسخه حفظ','transfer import export backup save'),'transfer'],
        [pick(product.quick),intro,'',0],
        [tr('كيف أزامن المظهر مع حسابي؟','How do I sync my display?'),tr('بعد الدخول افتح الحساب والدعم ثم المزامنة. اختر حفظ مظهر هذا الجهاز أو تطبيق النسخة المحفوظة. تنتهي المزامنة عند إعادة تحميل الصفحة. أعد القراءة عند تعارض النسخ.','Sign in and open Account and support, then Sync. Save this display or apply the saved copy. Sync ends on reload. Read the saved copy again if versions conflict.'),tr('مزامنة سحابة جهاز','cloud sync device'),'cloud'],
        [tr('أين تُحفظ المحادثة؟','Where is the chat saved?'),tr('يبقى شات الدليل في الصفحة حتى تمسحه أو تعيد تحميلها. يعالج خادم النظام سؤال المساعد دون حفظه. تُحفظ رسائل الدعم في حسابك ويطّلع عليها موظفو الدعم المخوّلون.','Guide chat stays on the page until you clear it or reload. The server processes assistant questions without saving them. Support messages are saved to your account and visible to authorized staff.'),tr('الخصوصية بيانات تخزين شات','privacy data storage chat'),'cloud'],
        ...(!journey || prefs.language==='en' ? [] : product.faq)
      ];
    }
    function faq() {
      view.append(node('h3',tr('الأسئلة الشائعة','Frequently asked questions')));
      nativeLink(/(?:^#\/?|\/)(help|faqs|support)\/?$/i,'دعم مساحة العمل','Workspace help');
      const search = node('input');
      search.type = 'search';
      search.placeholder = tr('ابحث في الأسئلة','Search questions');
      search.setAttribute('aria-label',search.placeholder);
      const results = node('div');
      function update() {
        results.replaceChildren();
        for (const [q,a,,target] of topics().filter(([q,a])=>normalize(q+' '+a).includes(normalize(search.value)))) {
          const d = node('details');
          d.append(node('summary',q),node('p',a));
          action(d,target);
          results.append(d);
        }
        if (!results.childElementCount) results.append(node('p',tr('لا توجد نتائج. جرّب كلمة أقصر.','No results. Try a shorter phrase.')));
      }
      search.oninput = update;
      view.append(search,results);
      update();
    }
    function action(parent,target) {
      if (typeof target==='string') parent.append(button(pick(labels[target]),()=>show(target)));
      else if (typeof target==='number') {
        const link = route(target);
        if (link) parent.append(link);
      }
    }
    function normalize(s) {
      return s.toLowerCase().normalize('NFKC').replace(/[\u064b-\u065fـ]/g,'').replace(/[أإآ]/g,'ا').replace(/ى/g,'ي').replace(/ة/g,'ه').replace(/[^\p{L}\p{N}]+/gu,' ').trim();
    }
    const tokens = s => new Set(normalize(s).split(' ').map(x=>x.replace(/^(?:وال|ال)/,'')).filter(x=>x.length>1&&!['كيف','اين','هل','ما','من','في','عن','اريد','how','the','can','to','do','what','where','is','my'].includes(x)));
    // Rank public answers using term rarity, question overlap and Arabic prefix matches.
    function answer(question) {
      const needle = tokens(question);
      const docs = topics().map(([q,a,tags='',target])=>({q,a,target,heading:tokens(q+' '+tags),body:tokens(a)}));
      const score = doc => {
        let total = 0;
        for (const word of needle) {
          const count = docs.filter(x=>x.heading.has(word)||x.body.has(word)).length;
          const weight = 1+Math.log((docs.length+1)/(count+1));
          if (doc.heading.has(word)) total += 5*weight;
          else if (word.length>=3 && [...doc.heading].some(x=>x.startsWith(word)||word.startsWith(x))) total += 2*weight;
          else if (doc.body.has(word)) total += weight;
        }
        return total;
      };
      const best = docs.map(d=>({...d,score:score(d)})).sort((a,b)=>b.score-a.score)[0];
      return best.score ? best : {a:tr('لم أجد إجابة موثوقة. جرّب اسم الخدمة أو افتح دليل الاستخدام.','No reliable match. Try a service name or open the roadmap.'),target:'guide'};
    }
    function chat() {
      view.append(button(tr('المساعد الذكي ومحادثة الدعم','AI assistant and support chat'),()=>show('cloud'),'primary'));
      view.append(node('h3',tr('محادثة مع مساعد الدليل','Chat with the guide')),node('p',tr('أبحث في دليل هذا النظام محليًا. لا أقرأ حسابك ولا أنفّذ معاملات. لا تشارك كلمات المرور أو بيانات الدفع.','I search this guide locally. I cannot read accounts or make transactions. Never share passwords or payment details.')));
      nativeLink(/(?:^#\/?|\/)(chat|messages|inbox|support|discuss)\/?$/i,'فتح المحادثات أو الدعم داخل الحساب','Open account chat or support');
      const log = node('div',null,'log');
      log.setAttribute('role','log');
      const form = node('form'), input = node('input');
      input.maxLength = 240;
      input.required = true;
      input.autocomplete = 'off';
      input.placeholder = tr('اكتب سؤالك…','Ask a question…');
      input.setAttribute('aria-label',input.placeholder);
      const ask = question => {
        if (!question.trim()) return;
        if (/(?:\d[ -]?){12,}|\S+@\S+\.\S+|(?:password|كلمة المرور)\s*[:=]/i.test(question)) {
          input.value='';
          log.append(node('p',tr('اكتب السؤال دون بيانات شخصية أو مالية.','Remove personal or financial details before asking.')));
          log.scrollTop=log.scrollHeight;
          return;
        }
        messages.push({q:question.trim(),reply:answer(question)});
        messages = messages.slice(-8);
        input.value = '';
        draw();input.focus();
      };
      function draw() {
        log.replaceChildren();
        for (const {q,reply} of messages) {
          const bubble = node('div',reply.a,'reply');
          action(bubble,reply.target);
          log.append(node('div',q,'mine'),bubble);
        }
        log.scrollTop = log.scrollHeight;
      }
      form.onsubmit = e=>{e.preventDefault();ask(input.value);};
      const send = node('button',tr('إرسال','Send'),'primary');
      send.type = 'submit';
      form.append(input,send);
      view.append(button(tr('كيف أبدأ؟','How do I start?'),e=>ask(e.currentTarget.textContent)),log,form,button(tr('مسح المحادثة','Clear chat'),()=>{messages=[];draw();}));
      draw();
    }
    function alerts() {
      view.append(node('h3',tr('إشعارات الموقع','Site alerts')));
      nativeLink(/(?:^#\/?|\/)(notifications|alerts)\/?$/i,'إشعارات الحساب','Account notifications');
      toggle('updates','عرض مستجدات الخدمة','Show service updates');
      toggle('network','تنبيه عند انقطاع الاتصال وعودته','Connection changes');
      const desktop = button('',async()=>{
        if (prefs.desktop) set('desktop',false);
        else {
          try { set('desktop', (await Notification.requestPermission())==='granted'); }
          catch { set('desktop',false); }
        }
        if (current==='alerts') render();
      });
      if (window.isSecureContext && 'Notification' in window) {
        desktop.textContent = Notification.permission==='denied' ? tr('الإذن محظور في المتصفح','Blocked in browser settings') : prefs.desktop ? tr('إيقاف تنبيهات المتصفح','Disable browser alerts') : tr('السماح بتنبيهات المتصفح','Allow browser alerts');
        desktop.disabled = Notification.permission==='denied';
        view.append(desktop);
      }
      view.append(node('p',tr('تعمل أثناء فتح الصفحة. إعدادات رسائل الحساب تبقى داخل النظام.','Active while this page is open. Account delivery preferences stay in the app.')));
      const feed = node('div');
      function update() {
        feed.replaceChildren();
        if (prefs.updates) {
          const headline = journey && document.querySelector('#news h3')?.textContent;
          feed.append(node('strong',tr('من دليل الخدمة','Service guide')),node('p',tr(headline || product.topic[0],product.topic[1])));
        }
        if (prefs.network) feed.append(node('p',navigator.onLine ? tr('الجهاز متصل بالشبكة','Device online') : tr('الجهاز غير متصل','Device offline')));
        for (const pair of events) feed.append(node('p',pick(pair)));
      }
      feed.className='feed';
      view.append(feed);
      view.onchange=update;
      update();
    }
    for (const name of ['online','offline']) window.addEventListener(name,()=>{
      if (!prefs.network) return;
      const msg = name==='online' ? ['عاد الاتصال بالشبكة','Back online'] : ['انقطع الاتصال بالشبكة','Connection lost'];
      events=[msg,...events].slice(0,5);
      if (panel.open && current==='alerts') render();
      toast.textContent=pick(msg);
      clearTimeout(timeout);
      timeout=setTimeout(()=>{toast.textContent='';},4200);
      if (prefs.desktop && document.hidden && window.Notification?.permission==='granted') {
        try { new Notification(pick(product.name),{body:pick(msg),tag:key}); } catch { /* In-page alert remains available. */ }
      }
    });
    function render(focus) {
      tabs.replaceChildren();
      for (const [id,pair] of Object.entries(labels)) {
        const b=button(pick(pair),()=>show(id));
        b.setAttribute('aria-pressed',String(current===id));
        b.dataset.tab=id;
        tabs.append(b);
      }
      view.replaceChildren();
      view.onchange=null;
      ({settings,guide,faq,chat,alerts,transfer,cloud})[current]();
      view.scrollTop=0;
      if (focus) view.querySelector('[name="'+focus+'"]')?.focus();
    }
    function show(id) {
      current=id;
      render();
      if (!panel.open) panel.showModal();
      tabs.querySelector('[aria-pressed=true]').focus();
    }
    launcher.setAttribute('aria-keyshortcuts','Alt+Shift+K');
    let returnTo;
    window.addEventListener('keydown',e=>{
      if (e.defaultPrevented || e.repeat || e.isComposing || e.ctrlKey || e.metaKey ||
          !e.altKey || !e.shiftKey || e.code!=='KeyK' || panel.open ||
          document.querySelector('dialog[open], [aria-modal=true]:not([hidden])')) return;
      const el=e.composedPath()[0];
      if (el?.isContentEditable || el?.closest?.('input,textarea,select,[role=textbox]')) return;
      e.preventDefault();
      returnTo=document.activeElement;
      show('guide');
      view.querySelector('input')?.focus();
    });
    panel.addEventListener('close',()=>{
      if (current==='cloud' && !panel.open) view.replaceChildren();
      if (!panel.open && !document.querySelector('dialog[open]') &&
          (document.activeElement===document.body || document.activeElement===mount)) {
        (returnTo?.isConnected && returnTo!==document.body ? returnTo : launcher).focus();
      }
      returnTo=null;
    });
    window.addEventListener('storage',e=>{
      if ((e.key!==null && e.key!==key) || !readLocal()) return;
      const field=root.activeElement?.name;
      const draft=view.querySelector('input:not([type]),input[type=search]');
      const text=draft?.value;
      const focused=draft && root.activeElement===draft;
      restoreMode();
      apply();
      if (panel.open) {
        render(field);
        const replacement=view.querySelector('input:not([type]),input[type=search]');
        if (replacement && text) {
          replacement.value=text;
          replacement.dispatchEvent(new Event('input'));
        }
        if (focused) replacement?.focus();
      }
    });
    mode?.addEventListener('change',e=>{
      if (e.isTrusted && ['night','day','paper'].includes(mode.value)) set('theme',mode.value);
    });
    night.addEventListener('change',apply);
    apply();
  };
  if (document.readyState==='loading') document.addEventListener('DOMContentLoaded',boot,{once:true});
  else boot();
})();
