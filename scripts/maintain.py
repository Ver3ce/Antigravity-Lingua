"""Offline maintenance. Read installed files, write reports only in the workspace."""
import argparse,collections,json,sys,tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from engine.archive import Asar,digest
from engine.catalog import catalog,load,DIR
from engine.compiler import collect
from engine.transaction import status
parser=argparse.ArgumentParser()
parser.add_argument('command',choices=['validate-dict','extract-diff','audit-coverage'])
parser.add_argument('installation',type=Path,nargs='?')
parser.add_argument('--previous',type=Path)
args=parser.parse_args()
words,allowed,dynamic=catalog()
if args.command=='validate-dict':
    print(len(words),'static entries;',len(allowed),'retentions;',sum(map(len,dynamic.values())),'dynamic pairs')
    sys.exit()
st=status(args.installation or root/'.sandbox/official')
if not st['clean']:raise SystemExit('A verified original is required')
work=root/'.sandbox/work'
work.mkdir(parents=True,exist_ok=True)
def scan(data,blob=None):
    with tempfile.TemporaryDirectory(dir=work) as temp:
        return collect(Asar(data),st['server'],Path(temp),blob)[3]['reported']
before=scan(st['clean'].read_bytes())
keys=lambda rows:{(x['kind'],x['slot'],x.get('context',''),x['word']) for x in rows}
out={'version':st['version'],'sites':before}
if args.command=='extract-diff':
    if args.previous:
        old=keys(load(args.previous)['sites'])
        out.update(added=sorted(keys(before)-old),removed=sorted(old-keys(before)))
    contexts=load(DIR/'contexts.json')
    out['needsReview']=[x for x in before if x['word'] not in allowed and (x['word'] not in words or x.get('context') and x['context'] not in contexts.get(x['word'],[]))]
else:
    if st['state']!='patched':raise SystemExit('Point audit-coverage at a patched sandbox copy')
    info=load(st['store']/('patch-'+st['actual']+'.json'))
    if "bundle" in info:
        from engine.bundles import archive_view
        blob=archive_view(st['store']/info['bundle'])
    else:
        asset=st['store']/('lingua-'+info['zip']+'.zip')
        if digest(asset)!=info['zip']:raise SystemExit('Asset hash mismatch')
        blob=asset.read_bytes()
    after=scan(st['ar'].read_bytes(),blob)
    originals={k[3] for k in keys(before)}
    out['remaining']=[x for x in after if x['word'] in originals and x['word'] not in allowed]
target=work/(args.command+'.json')
target.write_text(json.dumps(out,ensure_ascii=False,indent=2),'utf8')
print(target)

