"""Local file round trip with no server, network or active policy."""
import os
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from playwright.sync_api import expect, sync_playwright


def main():
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        base=Path(folder).resolve()
        root=base/'private-backups'
        root.mkdir()
        def run(output,*args):
            process=subprocess.run([sys.executable,'-m','tools.backup_planner',str(root),str(output),
                                   '--tenant','b','--tenant','a',*map(str,args)],
                                   check=True,capture_output=True,text=True)
            assert json.loads(process.stdout)['activated'] is False
        html=base/'page.html'
        run(html)
        assert root.name not in html.read_text(encoding='utf-8')
        browser=pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox'])
        page=browser.new_page(viewport=dict(width=360,height=820),offline=True)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.set_content(html.read_text(encoding='utf-8'))
        save=page.locator('#save')
        expect(save).to_be_disabled()
        page.locator('#reserve').fill('١١')
        for owner in ('a','b'):
            page.get_by_label('الوزن '+owner,exact=True).fill('۱')
            page.get_by_label('الحد بالبايت '+owner,exact=True).fill('5')
        page.locator('#filter').fill('b')
        expect(page.locator('article:visible')).to_have_count(1)
        expect(save).to_be_disabled()
        page.locator('#filter').fill('')
        expect(page.locator('output').first).to_contain_text('عجز 1')
        page.get_by_label('الحد بالبايت a',exact=True).fill('9007199254740993')
        with page.expect_download() as saved:
            save.click()
        draft=base/'draft.json'
        saved.value.save_as(draft)
        policy=base/'policy.json'
        run(policy,'--draft',draft)
        assert json.loads(policy.read_bytes())['limits']=={'a':9007199254740993,'b':5}
        revised=base/'edit.html'
        run(revised,'--current',policy)
        page.goto('about:blank')
        page.set_content(revised.read_text(encoding='utf-8'))
        page.locator('#reserve').fill('12')
        expect(save).to_be_disabled()
        page.locator('#reset').click()
        expect(page.locator('#reserve')).to_have_value('11')
        expect(save).to_be_enabled()
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        assert not errors and not list(root.iterdir())
        browser.close()
    print('PASS offline RTL backup policy, exact integers, overage, download, reimport and reset')


if __name__=='__main__':
    main()
