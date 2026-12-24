"""Offline Arabic hardlink allocation with a round trip to the inventory reader."""
import os
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


def main():
    with TemporaryDirectory() as directory, sync_playwright() as pw:
        root = Path(directory).resolve()
        entries = []
        for name in ['a','__proto__','b']:
            folder = root / ('private-'+name)
            folder.mkdir()
            entries.append(dict(root=str(folder), tenant_id=name, category='backups'))
        for n,other in enumerate(['b','__proto__']):
            original = root/'private-a'/('hidden-'+str(n))
            original.write_bytes(b'x'*10000)
            (root/('private-'+other)/'alias').hardlink_to(original)
        manifest = root/'input.json'
        manifest.write_text(json.dumps(dict(entries=entries)))
        def run(path, *args, ok=True):
            trial = subprocess.run([sys.executable,'-m','tools.link_planner',str(manifest),str(path),*args],
                                   capture_output=True,text=True)
            assert (trial.returncode==0)==ok,trial.stderr
            if ok:
                return json.loads(trial.stdout)
        html = root/'page.html'
        assert run(html)['pools']==2
        assert 'private-a' not in html.read_text(encoding='utf-8')
        run(root/'private-b/out',ok=False)
        run(html,ok=False)
        browser = pw.chromium.launch(executable_path=os.environ.get("PX_CHROMIUM_EXECUTABLE") or None, args=['--no-sandbox'])
        page = browser.new_page(viewport=dict(width=360,height=820),offline=True)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.set_content(html.read_text(encoding='utf-8'))
        save = page.locator('#save')
        expect(save).to_be_disabled()
        for item in page.locator('article input').all():
            item.fill('٢')
        page.get_by_label('الوزن 1 __proto__',exact=True).fill('۰')
        page.locator('#filter').fill('backups')
        expect(page.locator('article:visible')).to_have_count(2)
        page.locator('#filter').fill('__proto__')
        expect(page.locator('article:visible')).to_have_count(1)
        expect(save).to_be_disabled()
        page.get_by_label('الوزن 1 __proto__',exact=True).fill('۱')
        expect(save).to_be_enabled()
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        with page.expect_download() as download:
            save.click()
        draft=root/'draft.json'
        download.value.save_as(draft)
        proposal=root/'proposal.json'
        result=run(proposal,'--draft',str(draft))
        assert result['activated'] is False
        for tid,n in result['proposed_bytes'].items():
            expect(page.locator('#totals')).to_contain_text(tid+' · 0 + '+str(n)+' = '+str(n))
        page.on('dialog',lambda dialog:dialog.accept())
        page.locator('#reset').click()
        expect(save).to_be_disabled()
        assert not errors,errors
        browser.close()
    print('PASS link planner mobile offline, two pools, draft, recheck and exact totals')


if __name__=='__main__':
    main()
