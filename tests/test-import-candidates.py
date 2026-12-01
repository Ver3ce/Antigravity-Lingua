"""CLI and rollback regressions, confined to temporary repository copies."""

import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('importer', ROOT/'scripts/import-candidates.py')
imp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(imp)


class ImportTests(unittest.TestCase):
    def setUp(self):
        work = ROOT/'.sandbox/work'
        work.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=work)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ('engine','dictionaries'):
            shutil.copytree(ROOT/name, self.root/name)
        self.directory = self.root/'dictionaries'
        (self.root/'scripts').mkdir()
        self.cli = shutil.copy(spec.origin, self.root/'scripts')
        self.input = self.root/'input.json'
        self.output = self.root/'review.json'

    def command(self, *args, success=True):
        result = subprocess.run([sys.executable,'-X','utf8',self.cli,*args],capture_output=True)
        self.assertEqual(result.returncode==0, success, result.stderr)

    def snapshot(self):
        return {p.relative_to(self.directory):p.read_bytes() for p in self.directory.rglob('*.json')}

    def test_workflow(self):
        known,allowed,_=imp.catalog(self.directory)
        def ui(text):return dict(text=text,tag='button',attr='text',role='',count=1)
        sample=dict(schemaVersion=1,ui=list(map(ui,[next(iter(known)),next(iter(allowed)),'Check 42','Check 42','Keep literal','Synthetic discarded sample'])),
                    dynamic=[dict(field='model.badge',text='Default',count=3),dict(field='model.badge',text='Future option',count=2)])
        work=self.root/'.sandbox/work'
        work.mkdir(parents=True)
        context='web|title|component'
        (work/'extract-diff.json').write_bytes(imp.encode({'sites':[dict(word='Check 42',context=context)]}))
        self.input.write_bytes(imp.encode(sample))
        self.command('triage',self.input,'--out',self.output)
        review=imp.load(self.output)
        dynamic,button,keep,discard=review['candidates']
        self.assertTrue(button['possibleInterpolation'])
        self.assertEqual(button['locations'][0]['count'],2)
        dynamic['zh']='未来选项'
        self.assertEqual(button['suggestedContexts'],[context])
        button.update(zh='检查 42',approvedContexts=[context])
        keep.update(action='allowlist',reason='保留官方名称')
        discard['action']='ignore'
        self.output.write_bytes(imp.encode(review))
        before=self.snapshot()
        self.command('apply',self.output,'--dry-run')
        self.assertEqual(before,self.snapshot())
        self.command('apply',self.output)
        words,allowed,fields=imp.catalog(self.directory)
        self.assertEqual(words['Check 42'],'检查 42')
        self.assertEqual(imp.load(self.directory/'contexts.json')['Check 42'],[context])
        self.assertIn('Keep literal',allowed)
        self.assertEqual(fields['model.badge']['Future option'],'未来选项')
        self.assertNotIn('Synthetic discarded sample',words)
        self.command('apply',self.output,success=False)

    def test_rejections(self):
        row=dict(source='ui',module='additional.json',text='Workspace trial {#0}',zh='工作区试用 {#0}',action='translate')
        before=self.snapshot()
        for rows in [[dict(row,zh='试用 {#0}')],[dict(row,zh='工作区试用')],[row,dict(row,module='settings.json')],
                     [dict(row,action='allowlist',reason=' ')],[dict(row,module='../dynamic.json')],[dict(row,approvedContexts=['unverified'])]]:
            with self.assertRaises(ValueError):imp.apply(dict(candidates=rows),self.directory)
            self.assertEqual(before,self.snapshot())
        self.output.write_text('{"schemaVersion":1,"candidates":[],"candidates":[]}')
        self.command('apply',self.output,success=False)

    def test_rollback(self):
        rows=[dict(source='ui',text='Probe '+m.split('.')[0],zh='测试',module=m,action='translate') for m in ('additional.json','settings.json')]
        original=imp.os.replace
        calls=[]
        def fail(src,dst):
            calls.append(dst)
            if len(calls)==2: raise OSError('simulated replace failure')
            original(src,dst)
        before=self.snapshot()
        with patch.object(imp.os,'replace',side_effect=fail), self.assertRaises(OSError):
            imp.apply(dict(candidates=rows),self.directory)
        self.assertEqual(len(calls),3)
        self.assertEqual(self.snapshot(),before)


if __name__=='__main__': unittest.main()


