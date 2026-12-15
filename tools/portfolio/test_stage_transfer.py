"""Run from tools/portfolio with python -m unittest test_stage_transfer."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from reuse import candidates
from upgrade import review
from stage_transfer import digest, sha, stage, validate


class Transfer(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = root = Path(temp.name)
        self.src, self.dst, self.out = root/'first', root/'second', root/'review'
        for repo in (self.src, self.dst):
            repo.mkdir()
            self.git(repo,'init','-q')
            (repo/'base.py').write_text('pass')
            self.commit(repo)
        (self.src/'base.py').write_text('from app import reminders\n')
        (self.src/'app').mkdir()
        (self.src/'app/__init__.py').write_text('')
        (self.src/'app/reminders.py').write_text("q='SELECT id FROM accounts'")
        (self.src/'alias.py').symlink_to('base.py')
        (self.src/'new.py').write_text('pass')
        self.commit(self.src)
        rev = self.git(self.src,'rev-parse','HEAD').decode().strip()
        parts = dict(core='base.py',api='new.py')
        scope = dict(repos=['first','second'])
        index = dict(scope={'first':dict(sha=rev),'second':{}},
                     records=[dict(owner='first',asset_id='first/test',sha=rev,parts=dict(parts,tool='.audit-copy/tool.py'))])
        for key, obj in [('scope',scope),('index',index)]:
            (root/(key+'.json')).write_text(json.dumps(obj))
        self.snapshot = root/'view.json'
        d = digest([scope,index])
        view = dict(schema='reuse-review/1',digest=d,rows=[
            dict(owner='first',key='test',revision=rev,paths=parts)])
        self.snapshot.write_text(json.dumps(view))
        self.m = dict(schema='reuse-transfer/1',version=1,workRevision='1',source='first',target='second',
                      key='test',revision=rev,paths=parts,digest=d,snapshot=sha(self.snapshot.read_bytes()),
                      executionAllowed=False)

    def git(self,repo,*args):
        return subprocess.check_output(['git','-C',str(repo),*args])

    def commit(self,repo):
        self.git(repo,'add','.')
        self.git(repo,'-c','user.name=test','-c','user.email=test@example.org','commit','-qm','fixture')

    def verify(self,**changes):
        m = dict(self.m,**changes)
        return validate(dict(manifest=m,sha256=digest(m),executionAllowed=False),self.root,self.snapshot)

    def run_stage(self):
        return stage(self.verify(),self.src,self.dst,self.out)

    def test_preserve_dirty_and_trace(self):
        (self.src/'base.py').write_text('uncommitted')
        (self.dst/'base.py').write_text('custom')
        report = self.run_stage()
        self.assertEqual(report['targetFiles']['base.py']['state'],'different')
        self.assertEqual(report['targetFiles']['new.py']['state'],'missing')
        self.assertEqual((self.dst/'base.py').read_text(),'custom')
        self.assertFalse((self.dst/'new.py').exists())
        self.assertEqual((self.out/'source/base.py').read_text(),'from app import reminders\n')
        self.assertIn('app/reminders.py',report['reviewOnly'])
        self.assertIn('accounts',report['dependencies']['files']['app/reminders.py']['possible_tables'])
        self.assertFalse((self.out/'source/app').exists())
        self.assertRaises(ValueError,self.run_stage)

    def test_identical(self):
        (self.dst/'new.py').write_text('pass')
        self.assertEqual(self.run_stage()['targetFiles']['new.py']['state'],'identical')

    def test_drift_after_staging(self):
        self.run_stage()
        origin = json.loads((self.out/'origin.json').read_text())
        copy = self.out/'source'
        self.assertTrue(all(r['state']=='unchanged' for r in review(origin,copy,self.src)))
        (copy/'new.py').write_text('adapted')
        (self.src/'new.py').write_text('new upstream')
        self.assertEqual(review(origin,copy,self.src)[1]['state'],'manual-merge')

    def test_catalog_binding(self):
        for changes in [dict(paths={'core':'../file.py'}),dict(target='first'),dict(executionAllowed=True),
                        dict(revision='0'*40),dict(key='other'),dict(version=True)]:
            self.assertRaises(ValueError,self.verify,**changes)
        self.assertRaises(ValueError,validate,dict(manifest=self.m,sha256='0'*64,executionAllowed=False),
                          self.root,self.snapshot)
        self.snapshot.write_text(self.snapshot.read_text()+' ')
        self.assertRaises(ValueError,self.verify)

    def test_checkout_change(self):
        (self.src/'new.py').write_text('changed')
        self.commit(self.src)
        self.assertRaises(ValueError,self.run_stage)
        self.assertFalse(self.out.exists())

    def test_boundaries(self):
        self.assertRaises(ValueError,stage,self.m,self.src,self.dst,self.dst/'review')
        (self.dst/'new.py').symlink_to(self.src/'new.py')
        self.assertRaises(ValueError,self.run_stage)
        self.assertRaises(ValueError,stage,dict(self.m,paths={'core':'alias.py'}),self.src,self.dst,self.out)
        self.assertFalse(self.out.exists())

    def test_local_mapping(self):
        local = self.dst/'custom'
        local.mkdir()
        (local/'rules.py').write_text('pass')
        report = stage(self.verify(),self.src,self.dst,self.out,{'new.py':'custom/rules.py'})
        self.assertEqual(report['targetFiles']['new.py']['state'],'identical')
        self.assertEqual(report['targetFiles']['new.py']['targetPath'],'custom/rules.py')
        self.assertTrue((self.out/'source/new.py').is_file())
        self.assertFalse((self.out/'source/custom/rules.py').exists())

    def test_mapping_boundaries(self):
        for mapping in ({'other.py':'rules.py'},{'new.py':'BASE.py'},{'new.py':'../rules.py'},
                        {'new.py':'base.py/nested.py'},{'new.py':'base.py/../no.py'},
                        {'new.py':'.hidden/rules.py'},{'new.py':'base.py/sub.py','base.py':'other.py'}):
            self.assertRaises(ValueError,stage,self.verify(),self.src,self.dst,self.out,mapping)
        self.assertFalse(self.out.exists())

    def test_search_filters_and_rescores(self):
        row=dict(asset_id='a/test',capabilities=['test'],parts=dict(core='.old/demo.py',
                 api='src/api.py',tests='tests/test.py'))
        rows=candidates([row],{'test'})
        self.assertEqual(rows[0]['coverage'],4)
        self.assertEqual(rows[0]['tags'],['api','tests'])
        self.assertIn('core',row['parts'])
        del row['parts']['api']
        self.assertEqual(candidates([row],{'test'}),[])
