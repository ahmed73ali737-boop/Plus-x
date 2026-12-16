"""Install the pinned Playwright browser without refreshing unrelated apt sources by default."""
import subprocess
import sys

from playwright.sync_api import Error, sync_playwright


def probe():
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        try:
            page = browser.new_page(offline=True)
            page.set_content('<html dir="rtl"><body>قبول</body></html>')
            if page.locator('body').inner_text() != 'قبول' or not page.screenshot():
                raise RuntimeError('Chromium smoke check failed')
            print('Chromium launch and rendering verified:', browser.version)
        finally:
            browser.close()


def install():
    command = [sys.executable, '-m', 'playwright']
    subprocess.run([*command, 'install', 'chromium'], check=True)
    try:
        probe()
    except Error as exc:
        # Hosted Ubuntu usually already has the native libraries. Only invoke
        # the managed OS installer when the actual browser cannot start.
        if not any(marker in str(exc).lower() for marker in
                   ('missing dependencies', 'missing libraries', 'error while loading shared libraries')):
            raise
        print('Missing Chromium libraries, installing Playwright system dependencies', flush=True)
        subprocess.run([*command, 'install-deps', 'chromium'], check=True)
        probe()


if __name__ == '__main__':
    install()
