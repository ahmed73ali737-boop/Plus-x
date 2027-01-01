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
// The server revalidates eligibility, version and price before making any change.
const catalog = document.getElementById('catalog');
const signupURL = new URL(document.getElementById('start').href);
function node(tag, text) {
  const item = document.createElement(tag);
  item.textContent = text;
  return item;
}

function makeOffer(plan) {
  const {name, price} = plan.definition;
  if (!name || !plan.plan_code || !Number.isSafeInteger(plan.version)) throw Error();
  const exponent = price.minor_unit_exponent;
  if (!Number.isInteger(exponent) || exponent < 0 || exponent > 6 || !Number.isSafeInteger(price.amount_minor)) throw Error();
  const digits = String(price.amount_minor).padStart(exponent + 1,'0');
  const exact = exponent ? digits.slice(0, -exponent) + '.' + digits.slice(-exponent) : digits;
  const details = document.createElement('div');
  details.append(node('strong', name), node('span', exact + ' ' + price.currency + (price.interval === 'year' ? ' سنويًا' : ' شهريًا')));
  const target = new URL('plan-selection', signupURL);
  target.searchParams.set('plan', plan.plan_code);
  target.searchParams.set('version', plan.version);
  const link = node('a', 'مراجعة الباقة وتأكيدها ←');
  link.href = target.href;
  details.append(link);
  return details;
}

async function loadCatalog() {
  catalog.textContent = 'جارٍ تحميل الباقات المنشورة…';
  try {
    const endpoint = new URL(catalog.dataset.catalog, location.href);
    const response = await fetch(endpoint, {credentials:'omit', cache:'no-store', redirect:'error', signal:AbortSignal.timeout(7000)});
    if (!response.ok) throw Error();
    const data = await response.json();
    const plans = data.plans;
    if (!Array.isArray(plans)) throw Error();
    if (!plans.length) {
      catalog.textContent = 'لا توجد باقات منشورة حاليًا.';
      return;
    }
    const render = () => catalog.replaceChildren(...plans.map(makeOffer));
    render();
    if (data.next_after) {
      const all = node('a','عرض بقية الباقات ←');
      all.href = document.getElementById('more').href;
      catalog.append(all);
    }

  } catch {
    catalog.textContent = 'تعذر عرض القائمة. افتح دليل الباقات في النظام أو ';
    const retry = node('button', 'أعد المحاولة');
    retry.onclick = loadCatalog;
    catalog.append(retry);
  }
}
loadCatalog();

// A separately hosted brochure must never query the app's private session.
if (signupURL.origin === location.origin && location.pathname.startsWith('/assets/public-site/')) {
  import('/assets/public-session.mjs').then(module => module.installPublicSession());
}
