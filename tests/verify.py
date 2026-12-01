"""Run against a fresh private copy of the signed installer's extracted payload."""
import re,json,shutil,sys,tempfile,os,zipfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from engine.transaction import operate,status
from engine.archive import digest
from engine.catalog import catalog
base=ROOT/'.sandbox/official'
work=Path(tempfile.mkdtemp(dir=ROOT/'.sandbox/work',prefix='verification-'))
os.environ['LOCALAPPDATA']=str(work/'profile')
from engine.user_data import user_call
user_call('import',{'ui':{'Workspace':'我的工作区'},'dynamic':{'model.badge':{'Recommended':'优先推荐'}}})
client=work/'client' 
shutil.copytree(base,client)
tempfile.tempdir=str(work)
st=status(client)
ar=st['ar'];bak=ar.with_suffix('.asar.bak')
assert st['state']=='original' and st['actual']=='d2bc25eab00f2ff6f14395e45f13347eef605af5a63f28db7edbfd2ab42a7571'
original=ar.read_bytes()
def progress(step,n):print(n,step,flush=True)
def require_error(fn):
    try:fn()
    except ValueError:return
    raise AssertionError('operation unexpectedly succeeded')
with patch('engine.transaction.occupied',return_value=True):require_error(lambda:operate(client,'apply'))
detail={}
operate(client,'apply',progress,detail=detail)
patched=digest(ar)
assert all(sum(h["field"]==k for h in detail["hooks"])==1 for k in ("picker.tray","picker.main","picker.preload","settings.layout.project4k","settings.layout.default"))
mounted=st['store']/detail['bundle']
assert mounted.is_dir() and not list(st['store'].glob('lingua-*.zip'))
bundle=next(p.read_bytes() for p in mounted.glob('*.js') if b'__agLinguaDisplay' in p.read_bytes())
assert "我的工作区".encode() in bundle and "优先推荐".encode() in bundle
for label in ("问题报告","请列出复现此问题的步骤","搜索快捷键……","默认浅色","在项目中新建对话","当前对话","此计算机的设置"):
    assert label.encode() in bundle,label
assert b'??"This Computer"' not in bundle
assert 'case "standalone":return"无项目"'.encode() in bundle
from engine.archive import Asar, frontend_zip, sha
import io
launcher=Asar(ar.read_bytes()).read('dist/languageServer.js').decode()
assert detail['bundle'] in launcher and 'wslpath -u "$1"' in json.loads(re.search(r'("lingua_dir=.*?; ") \+',launcher)[1])
with zipfile.ZipFile(io.BytesIO(frontend_zip(st['server']))) as archive:
    names={i.filename for i in archive.infolist() if not i.is_dir()}
    assert names=={p.relative_to(mounted).as_posix() for p in mounted.rglob('*') if p.is_file()}
    theme='symbols-icons/symbol-icon-theme.json'
    assert all((mounted/n).read_bytes()==archive.read(n) for n in names if '/' in n and n!=theme)
    expected=json.loads(archive.read(theme))
    expected['fileExtensions']['less']=expected['fileExtensions']['css']
    expected['languageIds']['yml']=expected['fileExtensions']['yaml']
    assert json.loads((mounted/theme).read_bytes())==expected
from check_assets import check_assets
check_assets(client,mounted,work)
legacy=st['store']/('lingua-'+sha(b'old archive')+'.zip');legacy.write_bytes(b'old archive')
assert status(client)['state']=='patched' and digest(st['own'])==st['actual']
operate(client,'apply',progress)
assert digest(ar)==patched and mounted.is_dir() and not legacy.exists()
def fail(step):
    if step=='swapped':raise ValueError('simulated failure')
require_error(lambda:operate(client,'restore',fault=fail))
assert digest(ar)==patched
operate(client,'restore',progress)
assert ar.read_bytes()==original and not mounted.exists()
bak.write_bytes(original)
ar.write_bytes(original+b'synthetic unrelated change')
foreign=digest(ar)
require_error(lambda:operate(client,'apply'))
assert digest(ar)==foreign and digest(bak)==st['actual']
operate(client,'apply',progress,approved=foreign)
assert digest(ar)==patched and digest(bak)==st['actual']
operate(client,'restore',progress)
assert ar.read_bytes()==original and bak.read_bytes()==original
print('PASSED',work,flush=True)
(ROOT/'.sandbox/work/verified.json').write_text(json.dumps(dict(details=detail,root=str(client),original=st['actual'],patched=patched),ensure_ascii=False),'utf8')
