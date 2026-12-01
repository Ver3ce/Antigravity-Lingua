"""Transform disposable staged JS. Read both client payloads afresh on every apply."""
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import zipfile
from html.parser import HTMLParser
from .archive import Asar, sha, frontend_zip
from .catalog import ROOT, DIR, catalog, load
from .htmltext import DisplayHTML


def repair_icon_theme(data):
    theme=json.loads(data)
    changed=False
    for group,key,related in (('fileExtensions','less','css'),('languageIds','yml','yaml')):
        mapping=theme.get(group,{})
        replacement=theme.get('fileExtensions',{}).get(related)
        icons=theme.get('iconDefinitions',{})
        if mapping.get(key)==key and key not in icons and replacement in icons:
            mapping[key]=replacement
            changed=True
    return json.dumps(theme,ensure_ascii=False,indent=2).encode() if changed else data


class Scripts(HTMLParser):
    def __init__(self,page):
        super().__init__();self.urls=[];self.feed(page)
    def handle_starttag(self,name,attrs):
        if name=="script":
            src=dict(attrs).get("src","")
            if src and ":" not in src and not src.startswith("//"):
                self.urls.append(src.split("?")[0].lstrip("/"))


def invoke(stage,files,**opts):
    node=ROOT/"runtime"/"node.exe" if getattr(sys,"frozen",False) else shutil.which("node")
    if not node:raise RuntimeError("找不到构建工具 Node.js")
    job=stage/"job.json"; report=stage/"scan.json"
    job.write_text(json.dumps(dict(files=files,report=str(report),**opts),ensure_ascii=False),"utf8")
    env={k:v for k,v in os.environ.items() if k.upper() not in {"NODE_OPTIONS","NODE_PATH","NODE_V8_COVERAGE","NODE_EXTRA_CA_CERTS","NODE_COMPILE_CACHE"}}
    proc=subprocess.run([str(node),"--expose-internals",str(ROOT/"engine"/"ast.cjs"),str(job)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,cwd=stage,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if proc.returncode:
        err=proc.stderr.decode("utf8","replace")
        raise ValueError("AST 自检未通过。"+next((l[:280] for l in err.splitlines() if l.startswith(("Error:","SyntaxError:","TypeError:"))),"请导出诊断日志。"))
    return load(report)


def prepare(archive,server,stage,blob=None):
    stage=stage.resolve();stage.mkdir(exist_ok=True,parents=True)
    if blob is None:blob=frontend_zip(server)
    files=[];original={}
    def save(kind,key,raw):
        path=stage/(str(len(files))+".js")
        path.write_bytes(raw)
        original[kind,key]=raw
        files.append(dict(kind=kind,id=key,path=str(path)))
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        entry=Scripts(z.read("index.html").decode()).urls
        for key in z.namelist():
            if not key.endswith((".js",".mjs",".cjs")) or key.startswith(("prism/","workers/")):continue
            raw=z.read(key)
            # Entry or lazy app bundles must have UI constructors. Isolate workers,
            # syntax grammars and page automation helpers from renderer transforms.
            if (key in entry or "chunk" in key or "/assets/" in "/"+key) and (b".createElement(" in raw or b".jsx(" in raw or b".jsxs(" in raw):
                save("web",key,raw)
    if not any(f["kind"]=="web" for f in files):raise ValueError("新版前端结构未识别，已保留原版")
    for key,entry in archive.entries.items():
        parts=PurePosixPath(key).parts
        if key.endswith((".js",".mjs",".cjs")) and "offset" in entry and not set(parts)&{"node_modules","test","tests","vendor","__mocks__","proto"}:
            save("shell",key,archive.read(key))
    return blob,files,original


def collect(archive,server,stage,blob=None):
    blob,files,raw=prepare(archive,server,stage,blob)
    scan=invoke(stage,files,extractLabels=True)
    for frame in scan["frames"]:
        html=DisplayHTML(frame["word"],{})
        scan["reported"].extend({"kind":"shell","file":frame["file"],"slot":"native.html","word":w} for w in html.entries)
    return blob,files,raw,scan


def compile_local(archive,server,stage,progress):
    words,allow,dynamic=catalog()
    from .user_data import user_call
    overrides=user_call("read")["overrides"]
    words.update(overrides["ui"])
    for field,entries in overrides["dynamic"].items():
        dynamic[field].update(entries)
    native=load(DIR/"features"/"native-menu.json")
    blob,files,raw,scan=collect(archive,server,stage)
    if len(scan["launchSites"])!=1:raise ValueError("本版启动结构尚未适配，已安全跳过")
    frame_map={}
    for frame in scan["frames"]:
        source=frame["word"]
        h=DisplayHTML(source,words)
        if h.edits:frame_map[source]=h.render()
    progress("汉化本地 Web 界面",50)
    web=[f for f in files if f["kind"]=="web"]
    contexts=load(DIR/"contexts.json")
    for site in scan["reported"]:
        if site["word"] in overrides["ui"] and site.get("context"):
            contexts.setdefault(site["word"],[]).append(site["context"])
    layout=load(DIR/"features"/"layout-options.json")
    for en in layout:
        layout[en]=overrides["ui"].get(en,layout[en])
    web_report=invoke(stage,web,words=words,dynamic=dynamic,contexts=contexts,layout=layout,home=load(DIR/"features"/"home-actions.json"),feedback=load(DIR/"features"/"feedback-form.json"),appearance=load(DIR/"features"/"appearance-options.json"),projectControls=load(DIR/"features"/"project-controls.json"))
    # Revisit nested display alternatives exposed by translating the outer template.
    invoke(stage,web,words=words,contexts=contexts,onlySlot="ui.interpolation")
    changed={f["id"]:Path(f["path"]).read_bytes() for f in web if Path(f["path"]).read_bytes()!=raw["web",f["id"]]}
    if not changed:raise ValueError("此版本没有匹配的界面，已保留原版")
    buffer=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(blob)) as src,zipfile.ZipFile(buffer,"w") as dest:
        dest.comment=src.comment
        for info in src.infolist():
            data=changed.get(info.filename)
            if data is None:data=src.read(info)
            if info.filename=='symbols-icons/symbol-icon-theme.json':data=repair_icon_theme(data)
            dest.writestr(info,data)
    zipped=buffer.getvalue()
    with zipfile.ZipFile(io.BytesIO(zipped)) as z:
        if z.testzip():raise ValueError("汉化 ZIP 的 CRC 自检失败")
    name="bundle-"+sha(zipped)
    progress("汉化原生界面并校验语法",65)
    shell=[f for f in files if f["kind"]=="shell"]
    native_report=invoke(stage,shell,words=words,htmlMap=frame_map,nativeMenu=native,bundleName=name,contexts=contexts,swarm=load(DIR/"features"/"swarm-view.json"),pick=dict(labels=sorted(set(scan["publicLabels"])|set(layout)|{n["word"] for n in scan["reported"]}),overrides=overrides,glossary=load(DIR/"glossary.json")))
    if any(sum(h["field"]==f for h in native_report["hooks"])!=1 for f in ("picker.main","picker.preload","picker.tray")):raise ValueError("本版补译入口结构变化，已停止切换")
    edits={f["id"]:Path(f["path"]).read_bytes() for f in shell if Path(f["path"]).read_bytes()!=raw["shell",f["id"]]}
    rebuilt=archive.rebuild(edits)
    active=Asar(rebuilt)
    if set(active.entries)!=set(archive.entries) or any(active.read(k)!=v for k,v in edits.items()):
        raise ValueError("归档回读自检失败")
    # The rescan sees the actual final JS after reparsing. Native HTML texts are
    # accounted separately. Never report arbitrary skipped text in the user log.
    after=invoke(stage,files)
    for frame in after["frames"]:
        after["reported"].extend({"kind":"shell","file":frame["file"],"slot":"native.html","word":w} for w in DisplayHTML(frame["word"],{}).entries)
    info=dict(translated=sum(n["word"] in words for n in scan["reported"]),retained=sum(n["word"] in allow for n in scan["reported"]),unknown=sum(n["word"] not in words and n["word"] not in allow for n in scan["reported"]),files=len(changed)+len(edits),hooks=web_report["hooks"]+native_report["hooks"],after=after["reported"],before=scan["reported"],bundle=name)
    return rebuilt,zipped,info
