'use strict';
const {body} = document;
for (const key of ['mode','style']) {
  const control = document.getElementById(key);
  const storageKey = body.dataset.product + '.' + key;
  try {
    const saved = localStorage.getItem(storageKey);
    if ([...control.options].some(o => o.value === saved)) body.dataset[key] = saved;
  } catch {}
  control.value = body.dataset[key];
  control.addEventListener('change', () => {
    body.dataset[key] = control.value;
    try { localStorage.setItem(storageKey, control.value); } catch {}
  });
}
// Only the published catalogue is public. Continue in the application's own checkout.
const catalog = document.getElementById('catalog');
async function loadCatalog() {
  catalog.textContent = 'جارٍ تحميل الباقات المنشورة…';
  try {
    const endpoint = new URL(catalog.dataset.catalog, location.href);
    const response = await fetch(endpoint, {credentials:'omit', cache:'no-store', signal:AbortSignal.timeout(7000)});
    if (!response.ok) throw Error();
    const data = await response.json();
    const plans = data.plans;
    if (!Array.isArray(plans)) throw Error();
    const cards = plans.map(plan => {
      const anchor = document.createElement('a');
      const name = plan.definition.name;
      if (!name) throw Error();
      anchor.textContent = name + ' ←';
      anchor.href = new URL(endpoint.href.split('/api/public/')[0] + '/account/plan-selection?' + new URLSearchParams({plan:plan.plan_code, version:plan.version})).href;
      return anchor;
    });
    catalog.replaceChildren(...cards);
    if (!cards.length) catalog.textContent = 'لا توجد باقات منشورة حاليًا.';
  } catch {
    catalog.textContent = 'تعذّر تحميل القائمة هنا. افتح دليل الباقات في النظام أو ';
    const retry = document.createElement('button');
    retry.textContent = 'أعد المحاولة';
    retry.onclick = loadCatalog;
    catalog.append(retry);
  }
}
loadCatalog();
