// Public pages only reflect the current session. Never persist identity or renew staff activity.
export function installPublicSession({managed=false}={}) {
  const params = new URLSearchParams(location.search);
  if (params.has('preview') || params.get('kiosk') === '1' || params.get('operator') === '1') return;
  const links = [...document.querySelectorAll('[data-session-link]')].map(link => ({
    link, href: link.getAttribute('href'), label: link.textContent
  }));
  if (!links.length) return;

  function render(state, user) {
    for (const {link, href, label} of links) {
      const primary = link.dataset.sessionLink === 'account';
      link.dataset.sessionState = state;
      if (!user) {
        link.href = state === 'unknown' && primary ? '/account' : href;
        link.textContent = state === 'unknown' && primary ? 'الحساب' : label;
      } else if (primary) {
        link.href = '/account';
        link.textContent = 'حسابي';
      } else {
        link.href = user.management_access ? '/admin' : '/account/tenants';
        link.textContent = user.management_access ? 'لوحة الإدارة' : 'مساحاتي';
      }
    }
  }

  render('unknown');
  // In the native shell, use the same identity check as the notification badge.
  if (managed) return render;
  let revision = 0;
  async function refresh() {
    const request = ++revision;
    if (!navigator.onLine) return render('unknown');
    try {
      const response = await fetch('/api/auth/me', {credentials:'same-origin', cache:'no-store'});
      const user = response.ok ? (await response.json()).user : null;
      if (request !== revision) return;
      if (user?.id) render('signed-in', user);
      else render(response.status === 401 ? 'guest' : 'unknown');
    } catch {
      if (request === revision) render('unknown');
    }
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
  window.addEventListener('pageshow', event => { if (event.persisted) refresh(); });
  window.addEventListener('online', refresh);
  window.addEventListener('offline', refresh);
  setInterval(() => {if (!document.hidden) refresh();},45000);
  refresh();
}
