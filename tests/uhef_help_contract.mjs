// UHEF help engine contract: route detection mirrors web/app.mjs, the bot answers only from the
// knowledge and refuses otherwise, and the support report never carries tokens or typed numbers.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
const require = createRequire(import.meta.url);
const H = require('../web/uhef-help.js');
const K = JSON.parse(readFileSync(new URL('../web/uhef-knowledge.json', import.meta.url), 'utf8'));
const loc = pathname => ({pathname, hash: ''});

const cases = [
  ['/account/tenants/example/billing','account.billing'],
  ['/account/tenants/example/billing-party','account.billing_party'],
  ['/account/tenants/example/exports','account.exports'],
  ['/account/tenants/example/owner-recovery','account.owner_recovery'],
  ['/account/tenants/example/departments-roles','account.departments_roles'],
  ['/help','public.faq'], ['/account/tenants/example/faqs','account.faq'], ['/account/tenants/example/channel-operations','account.channels'], ['/account/tenants/example/chat','account.chat'],
  ['/', 'public.platform'], ['/anything', 'public.platform'], ['/e/demo', 'public.event'], ['/e/demo/p/agency-01', 'public.agency'],
  ['/e/demo/guest', 'guest.register'], ['/e/demo/guest/G-1234', 'guest.pass'], ['/e/demo/scan', 'gate.scan'], ['/e/demo/register', 'invite.register'],
  ['/invite/tok', 'invite.rsvp'], ['/live/demo', 'live.wall'], ['/certificate/tok', 'cert.access'], ['/verify/certificate/S1', 'cert.verify'],
  ['/certificates', 'selfcert.admin'], ['/certificates/request/t', 'selfcert.request'], ['/certificates/receive/t', 'selfcert.receive'], ['/certificates/verify/t', 'selfcert.verify'],
  ['/start', 'access.start'], ['/account', 'account.profile'], ['/account/tenants', 'account.tenants'], ['/account/tenants/example', 'account.tenants'], ['/account/recover', 'account.recover'], ['/account/signup', 'account.signup'], ['/account/request', 'account.request'], ['/account/invite', 'account.invite'],
  ['/admin', 'admin.login'],
];
for (const [path, key] of cases) { assert.equal(H.screenOf(loc(path)), key, path); assert.ok(K.screens[key], key + ' documented'); }
const peopleRoutes = [
  {pathname: '/e/demo', hash: '#section/people'},
  {pathname: '/e/demo', hash: '#section/people?role=speaker'},
  {pathname: '/e/demo/p/agency-01', hash: '#person/person-01'},
];
for (const route of peopleRoutes) {
  assert.equal(H.screenOf(route), 'public.people', JSON.stringify(route));
  assert.ok(K.screens['public.people'], 'people discovery and detail documented');
}
assert.equal(H.screenOf(loc('/admin'), {admin: 'password'}), 'admin.password');
assert.equal(H.screenOf(loc('/admin'), {admin: 'devices'}), 'admin.devices');
assert.equal(H.screenOf(loc('/e/demo'), {error: true}), 'app.error');

assert.deepEqual(H.problems(K, Object.keys(K.screens)), []);
const broken = structuredClone(K); broken.screens['gate.scan'].parts[1].use = []; broken.screens['admin.devices'].elements.device_name.howTo = '';
const gaps = H.problems(broken, Object.keys(K.screens)).join('\n');
assert.match(gaps, /gate\.scan: part .* has no roadmap/); assert.match(gaps, /admin\.devices: field device_name lacks howTo/);
assert.deepEqual(H.problems(K, ['admin.ghost']), ['admin.ghost: not documented']);

const items = H.passages(Object.keys(K.screens).map(k => H.model(K, k)));
const hit = H.ask('هل يظهر رقم هاتفي في QR؟', items, 'guest.register');
assert.ok(hit.length && hit[0].screen === 'guest.register', 'bot answers from the guest card screen');
assert.match(hit[0].text, /لا يوضع داخل QR/);
assert.deepEqual(H.ask('طقس مدينة طوكيو غدا', items, 'guest.register'), [], 'bot refuses an undocumented question');

const scan = H.journeysOf(K, 'gate.scan').map(j => j.id);
assert.ok(scan.includes('guest-admission') && scan.includes('invitation-rsvp'));
const financeRoutes = [['billing', 'account.billing'], ['billing-party', 'account.billing_party'], ['exports', 'account.exports']];
for (const [suffix, key] of financeRoutes) {
  const help = H.model(K, key);
  assert.equal(help.route, '/account/tenants/:id/' + suffix);
  assert.ok(H.journeysOf(K, key).some(j => j.id === 'tenant-billing-export'));
  const scopedReport = H.report({type: 'question', name: help.name, screen: key, page: help.route, description: 'أحتاج شرحًا لهذه الشاشة', at: '2026-12-14T00:00:00Z'});
  assert.match(scopedReport.description, /page=\/account\/tenants\/:id\//);
  assert.ok(!scopedReport.description.includes('/example/'), 'support uses the route pattern, not a tenant identifier');
}
assert.equal(H.model(K, 'account.exports').elements.action.kind, 'select');
assert.ok(!K.screens['account.closure'], 'closure remains documented inside tenant detail');
assert.equal(H.screenOf(loc('/account/tenants/example/billing/nested')), 'account.tenants', 'only the actual finance route gets that screen');
assert.equal(H.screenOf(loc('/account/tenants/example/constructor')), 'account.tenants', 'unknown route names are not finance screens');
assert.ok(H.journeysOf(K, 'admin.metrics').some(j => j.id === 'retained-reports'));

const r = H.report({type: 'bug', name: 'x', screen: 'invite.rsvp', page: K.screens['invite.rsvp'].route, description: 'رقمي 777123456 وبريدي a.b@example.com لا يعمل', at: '2026-11-04T00:00:00Z'});
assert.ok(!/777123456|example\.com/.test(r.description), 'typed numbers and e-mails are masked');
assert.match(r.description, /screen=invite\.rsvp page=\/invite\/:token at=2026-11-04T00:00:00Z/);
console.log(JSON.stringify({status: 'passed', routes: cases.length, hashRoutes: peopleRoutes.length, screens: Object.keys(K.screens).length, journeys: Object.keys(K.journeys).length}));

assert.equal(H.screenOf({pathname:'/account/tenants/example/support'}),'account.support');
