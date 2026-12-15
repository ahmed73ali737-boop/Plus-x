"""Render synthetic monitoring data locally. No provider, HTTP or application DB."""
from datetime import datetime, timezone
import os
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.billing_checkpoint import render_dashboard


def main(target):
    now = datetime.now(timezone.utc)
    event = dict(at=now.isoformat(), checked=25, errors=0, error=None, outcomes=[
        dict(ref='f6f01c26e46e4e82', code='eligible', receipt=None)])
    good = dict(after='', recent=[event], pages=10, cycles=1, errors=0, receipts=0, attempts=1,
                last_complete=now.isoformat(), last_sweep_errors=0)
    failed = dict(event, errors=1, error='BILLING_SCAN_STORAGE_FAILED', outcomes=[])
    rows = {'renewals/preview': good, 'cancellations/preview': dict(good, errors=1, recent=[failed])}
    html = render_dashboard(rows, now, 30, 120).replace('وقت إنشاء التقرير', 'بيانات تجريبية · وقت إنشاء التقرير')
    target.write_text(html, encoding='utf-8')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get('PX_CHROMIUM'))
        try:
            for width in (360, 1280):
                page = browser.new_page(viewport={'width': width, 'height': 900}, offline=True)
                page.goto(target.resolve().as_uri())
                assert page.locator('section').count() == 4
                assert page.locator('section.warn').count() == 1
                assert page.locator('section.empty').count() == 2
                assert page.locator('html').get_attribute('dir') == 'rtl'
                page.screenshot(path=str(target.with_suffix(f'.{width}.png')), full_page=True)
                for queue, expected in [('renewals', 'eligible'), ('cancellations', 'BILLING_SCAN_STORAGE_FAILED')]:
                    card = page.locator('#' + queue + '-preview')
                    card.locator('details.history > summary').click()
                    card.locator('details details > summary').click()
                    assert expected in card.inner_text()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                print(browser.version, width, 'RTL / cards / alerts / expansion / overflow PASS')
                page.close()
        finally:
            browser.close()


if __name__ == '__main__':
    main(Path(sys.argv[1]))
