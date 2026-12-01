"""Validate GUI clipboard input against a disposable user profile."""
import os
from pathlib import Path
import sys
import tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from engine.user_data import parse_import,user_call

with tempfile.TemporaryDirectory(dir=ROOT/'.sandbox/work') as tmp:
    os.environ['LOCALAPPDATA']=tmp
    user_call('read')
    p=Path(tmp)/'Antigravity-Lingua/user-overrides.json'
    original=p.read_bytes()
    for text in ['{','{"ui":{"Try {#0}":"试用"},"dynamic":{}}','{"ui":{"Workspace":"空间"},"dynamic":{}}']:
        try:user_call('import',parse_import(text))
        except ValueError:pass
        else:raise AssertionError('Invalid clipboard input accepted')
        assert p.read_bytes()==original
    user_call('import',parse_import('{"ui":{"Workspace":"我的工作区"},"dynamic":{}}'))
    assert user_call('read')['overrides']['ui']['Workspace']=='我的工作区'
print('GUI clipboard and unchanged-on-error checks passed')

