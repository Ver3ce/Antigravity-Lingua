from pathlib import Path
import argparse,os,shutil,subprocess,sys
root=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser()
parser.add_argument('--distpath',type=Path,default=root)
opts=parser.parse_args()
os.chdir(root)
work=root/'.sandbox/build'
work.mkdir(parents=True,exist_ok=True)
os.environ['PYINSTALLER_CONFIG_DIR']=str(work)
node=shutil.which('node')
if not node:raise RuntimeError('Node.js required on build machine')
args=['--paths',str(root),'--icon',str(root/'assets/app.ico'),'--windowed','--onefile','--noupx','--noconfirm','--name','Antigravity-Lingua','--specpath',str(work),'--workpath',str(work/'temp'),'--distpath',str(opts.distpath.resolve())]
for src,dst in [(root/'assets/app.ico','assets'),(node,'runtime'),(root/'dictionaries','dictionaries'),(root/'licenses','licenses'),(Path(sys.base_prefix)/'LICENSE.txt','licenses'),*((p,'engine') for p in (root/'engine').glob('*.cjs'))]:
    args+=['--add-data',str(src)+';'+dst]
subprocess.run([sys.executable,'-m','PyInstaller',*args,str(root/'app/gui.py')],check=True)
