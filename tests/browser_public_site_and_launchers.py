"""Real Chromium E2E verification for the Arabic public site (/assets/public-site/)
and non-overlapping floating launchers (#uhef-launcher, .preferences-launcher, #product-experience)
across desktop and 390px mobile viewports."""
from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uvicorn
from playwright.sync_api import sync_playwright
from sqlalchemy import insert

from app.core.security import hash_password
from app.infrastructure.persistence.tables import users
from app.server import create_app


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def _wait_port(port: int) -> None:
    for _ in range(120):
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=0.1):
                return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError(f'Server failed to start on port {port}')


def _disjoint(a: dict, b: dict) -> bool:
    return (
        a['x'] + a['width'] <= b['x']
        or b['x'] + b['width'] <= a['x']
        or a['y'] + a['height'] <= b['y']
        or b['y'] + b['height'] <= a['y']
    )


def run() -> None:
    with tempfile.TemporaryDirectory(prefix='eventna-pub-launchers-') as folder:
        port = _free_port()
        origin = f'http://127.0.0.1:{port}'
        app = create_app('sqlite:///' + (Path(folder) / 'pub.sqlite').as_posix(), origin=origin, seed_demo=True)

        with app.state.engine.begin() as tx:
            tx.execute(insert(users).values(
                id='usr_plat_pub', email='plat-pub@pulsex.test', name='مسؤول المنصة',
                role='platform', scope_id=None, password_hash=hash_password('PlatPass!123456'),
                active=1, must_change_password=0, recovery_digest=None, recovery_expires_at=None,
            ))

        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='error'))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        _wait_port(port)

        checks: list[str] = []
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    executable_path=os.environ.get('PX_CHROMIUM_EXECUTABLE') or os.environ.get('CHROMIUM_EXECUTABLE') or None,
                    args=['--no-sandbox'],
                )
                context = browser.new_context(viewport={'width': 1366, 'height': 960})
                page = context.new_page()
                errors: list[str] = []
                page.on('pageerror', lambda e: errors.append(str(e)))

                # Seed and publish a commercial plan so the public site renders a real published offer
                login = context.request.post(origin + '/api/auth/login', data={'email': 'plat-pub@pulsex.test', 'password': 'PlatPass!123456'})
                assert login.status == 200
                hdr = {'X-CSRF': login.json()['csrf']}
                plan_def = {
                    'name': 'باقة المعارض الاحترافية',
                    'limits': {'users': 25, 'sites': 5, 'devices': 10},
                    'features': {'certificates': True},
                    'price': {'currency': 'SAR', 'amount_minor': 49900, 'interval': 'month'},
                }
                put_res = context.request.put(origin + '/api/admin/commercial/plans/expo-pro', headers=hdr, data={'revision': 0, 'definition': plan_def})
                assert put_res.status == 200, put_res.text()
                pub_res = context.request.post(origin + '/api/admin/commercial/plans/expo-pro/publish', headers=hdr, data={'revision': 1})
                assert pub_res.status == 200, pub_res.text()
                context.request.post(origin + '/api/auth/logout', headers=hdr, data={})

                # 1. Public site loads live catalog, switches theme/guide, and fits 390px mobile
                page.goto(origin + '/assets/public-site')
                assert page.url.endswith('/assets/public-site/')
                page.get_by_text('باقة المعارض الاحترافية').wait_for()
                offer_link = page.get_by_role('link', name='مراجعة الباقة وتأكيدها ←')
                offer_link.wait_for()
                assert '/account/plan-selection?plan=expo-pro&version=1' in (offer_link.get_attribute('href') or '')
                checks.append('public_site_live_plan_catalog_and_selection_link')

                page.get_by_role('button', name='الإعدادات والمساعدة').click()
                page.get_by_role('button', name='دليل الاستخدام').click()
                page.get_by_text('المحطات المطابقة · 4').wait_for()
                page.get_by_role('button', name='إغلاق').click()
                checks.append('public_site_experience_guide_dialog')

                page.set_viewport_size({'width': 390, 'height': 844})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                checks.append('public_site_mobile_390_no_overflow')

                # 2. Native shell renders disjoint floating launchers on desktop and 390px mobile
                for vp_name, vp in (('desktop', {'width': 1366, 'height': 960}), ('mobile', {'width': 390, 'height': 844})):
                    page.set_viewport_size(vp)
                    page.goto(origin + '/account/login')
                    page.locator('.preferences-launcher').wait_for()
                    page.locator('#uhef-help').wait_for()
                    exp_btn = page.get_by_role('button', name='الإعدادات والمساعدة')
                    exp_btn.wait_for()
                    pref_box = page.locator('.preferences-launcher').bounding_box()
                    uhef_box = page.locator('#uhef-help').bounding_box()
                    exp_box = exp_btn.bounding_box()
                    assert pref_box and uhef_box and exp_box
                    assert _disjoint(pref_box, exp_box), f'{vp_name} overlap between preferences and experience: {pref_box} vs {exp_box}'
                    assert _disjoint(pref_box, uhef_box), f'{vp_name} overlap between preferences and uhef: {pref_box} vs {uhef_box}'
                    assert _disjoint(exp_box, uhef_box), f'{vp_name} overlap between experience and uhef: {exp_box} vs {uhef_box}'
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    checks.append(f'native_launchers_disjoint_{vp_name}')

                # 3. Clicking .preferences-launcher works unobstructed and display:connect bridges from experience panel
                page.set_viewport_size({'width': 1366, 'height': 960})
                page.locator('.preferences-launcher').click()
                page.get_by_role('button', name='إغلاق الإعدادات', exact=True).click()
                checks.append('preferences_launcher_clickable_unobstructed')

                page.get_by_role('button', name='الإعدادات والمساعدة').click()
                page.get_by_role('button', name='نقل الإعدادات').click()
                page.get_by_role('button', name='فتح إعدادات الحساب').click()
                page.get_by_role('button', name='إغلاق الإعدادات', exact=True).wait_for()
                page.get_by_role('button', name='إغلاق الإعدادات', exact=True).click()
                checks.append('experience_display_connect_opens_native_preferences')

                assert not errors, errors
                checks.append('zero_js_page_errors')
                print(json.dumps({'status': 'passed', 'passed': len(checks), 'checks': checks}, ensure_ascii=False))
                context.close()
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
