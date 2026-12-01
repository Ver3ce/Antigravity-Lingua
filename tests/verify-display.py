"""Regression for display-only transforms and interpolation order."""
import sys,tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from engine.compiler import invoke
from engine.catalog import check_pair
source="""const state={Workspace:"Workspace"};
switch(input){case "Workspace": break;}
if (input==="Workspace") emit("/plan");
React.createElement("code",null,"Workspace");
React.createElement("pre",null,message);
React.createElement("button",{title:"Workspace"},`From ${first()} to ${second()}`);
"""
words={'Workspace':'工作区','From {#0} to {#1}':'从 {#0} 到 {#1}'}
assert check_pair('From {#0} to {#1}','从 {#1} 到 {#0}',{})=='格式或占位符'
with tempfile.TemporaryDirectory(dir=root/'.sandbox/work') as tmp:
    stage=Path(tmp)
    script=stage/'fixture.js'
    script.write_text(source,'utf8')
    invoke(stage,[dict(path=str(script),id='fixture.js',kind='web')],words=words)
    expected=source.replace('title:"Workspace"','title:"工作区"').replace('From ${first()} to ${second()}','从 ${first()} 到 ${second()}')
    assert script.read_text('utf8')==expected
print('Template order and display isolation passed')
