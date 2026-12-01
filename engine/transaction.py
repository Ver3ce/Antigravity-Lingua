import contextlib
import json
import msvcrt
import os
from pathlib import Path
import re
import tempfile
import uuid
import psutil
from .archive import Asar, sha, digest, inspect_launcher
from .compiler import compile_local

from . import bundles

VERSION="1.3.0"
KNOWN={"89fa276c657e387f9689efb3f9b261f05651d0f54915b4f0e22cca58535adc54":"d2bc25eab00f2ff6f14395e45f13347eef605af5a63f28db7edbfd2ab42a7571"}
HEX=re.compile("[0-9a-f]{64}")

def clean_identity(data,header):
    if header in KNOWN:return sha(data)==KNOWN[header]
    try:
        a=Asar(data)
        if sha(a.raw_header)!=header:return False
        # Signed PE header references all packed entries. Refuse gaps, extra
        # trailing bytes or nonzero Pickle padding in an unknown-version backup.
        if any(data[16+len(a.raw_header):a.start]):return False
        end=0
        for e in sorted((e for e in a.entries.values() if "offset" in e),key=lambda e:(int(e["offset"]),e["size"])):
            if int(e["offset"])!=end:return False
            end+=e["size"]
        return a.start+end==len(data)
    except (ValueError,KeyError,TypeError,OverflowError):return False

def safe_child(parent,name):
    p=parent/name
    if p.is_symlink() or p.is_junction() or p.resolve().parent!=parent.resolve():
        raise ValueError("目标路径含有重定向，已停止")
    return p

def status(root):
    root=Path(root).resolve()
    if root.name.lower()=="resources":root=root.parent
    exe=safe_child(root,"Antigravity.exe");res=safe_child(root,"resources")
    ar=safe_child(res,"app.asar"); external=safe_child(res,"app.asar.unpacked")
    server=safe_child(safe_child(res,"bin"),"language_server.exe")
    if not all(x.is_file() for x in (exe,ar,server)):raise ValueError("请选择含 Antigravity.exe 和 resources 的安装目录")
    _,header=inspect_launcher(exe)
    store=safe_child(res,".antigravity-lingua");own=safe_child(store,"original-"+header+".asar")
    legacy=safe_child(res,"app.asar.bak")
    current=ar.read_bytes();actual=sha(current);is_original=clean_identity(current,header)
    clean=ar if is_original else None
    backup=None
    for p in [own,legacy]:
        if p.is_file() and clean_identity(p.read_bytes(),header):
            backup=p;clean=clean or p;break
    record=safe_child(store,"patch-"+actual+".json")
    state="original" if is_original else "foreign"
    entry={}
    if record.is_file() and clean and not is_original:
        try:
            entry=json.loads(record.read_text("utf8"))
            if entry["header"]==header and entry["patched"]==actual:
                if "bundle" in entry and bundles.BUNDLE.fullmatch(entry["bundle"]):
                    asset=safe_child(store,entry["bundle"])
                    state="damaged"
                    if asset.is_dir() and bundles.tree_hash(asset)==entry["tree"]:state="patched"
                elif HEX.fullmatch(entry["zip"]):
                    asset=safe_child(store,"lingua-"+entry["zip"]+".zip")
                    state="patched" if asset.is_file() and digest(asset)==entry["zip"] else "damaged"
        except (OSError,ValueError,KeyError,TypeError):pass
    if is_original and store.is_dir() and not own.exists() and any(store.glob("original-*.asar")):state="upgraded"
    ver="未知"
    if clean:ver=json.loads(Asar(clean.read_bytes()).read("package.json"))["version"]
    return dict(root=root,res=res,ar=ar,external=external,exe=exe,store=store,own=own,server=server,clean=clean,backup=backup,header=header,actual=actual,state=state,version=ver,patch=entry.get("version",""))

def occupied(root):
    wanted={"antigravity.exe","language_server.exe"}
    root=Path(root).resolve()
    for proc in psutil.process_iter(["name","exe"]):
        if (proc.info["name"] or "").lower() not in wanted:continue
        path=proc.info["exe"]
        if not path or Path(path).resolve().is_relative_to(root):return True
    return False

def ready(root):
    if occupied(root):raise ValueError("Antigravity 仍在运行。请保存工作、退出客户端后重新检测。")

@contextlib.contextmanager
def lock(store):
    store.mkdir(exist_ok=True)
    p=safe_child(store,"operation.lock")
    with p.open("a+b") as f:
        f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as err:raise ValueError("另一个补丁工具正在操作此目录") from err
        try:yield
        finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def durable(path,data,clobber):
    # On Windows os.rename refuses an existing destination. Source and
    # destination share a volume. The published bytes are always complete.
    tmp=path.with_name(".lingua-"+uuid.uuid4().hex+".tmp")
    try:
        with tmp.open("xb") as f:f.write(data);f.flush();os.fsync(f.fileno())
        if digest(tmp)!=sha(data):raise IOError("暂存文件哈希校验失败")
        if clobber:os.replace(tmp,path)
        else:os.rename(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def immutable(path,data):
    if path.is_file():
        if digest(path)!=sha(data):raise ValueError("已有备份或资源哈希不符，已停止")
        return
    durable(path,data,False)

def operate(root,action,progress=lambda *_:None,approved=None,fault=lambda *_:None,detail=None):
    if action not in {"apply","restore"}:raise ValueError("操作无效")
    st=status(root);ready(st["root"])
    if st["state"]=="foreign" and approved!=st["actual"]:raise ValueError("检测到第三方修改，需要先确认当前文件指纹")
    if not st["clean"]:raise ValueError("找不到与本版启动器匹配的干净备份，请先用官方安装器修复")
    with lock(st["store"]), contextlib.ExitStack() as publication:
        fresh=status(st["root"])
        if fresh["actual"]!=st["actual"] or fresh["header"]!=st["header"]:raise ValueError("检测到客户端刚刚发生变化，请重新检测")
        before=st["ar"].read_bytes();original=st["clean"].read_bytes()
        if sha(before)!=st["actual"] or not clean_identity(original,st["header"]):raise ValueError("输入已变化，请重试")
        progress("验证官方原包与外置资源",12)
        a=Asar(original);a.check(st["external"])
        progress("保存不可覆盖的官方备份",24)
        immutable(st["own"],original)
        if st["state"]=="foreign":immutable(safe_child(st["store"],"preexisting-"+st["actual"]+".asar"),before)
        fault("backup")
        summary={"translated":0,"retained":0,"unknown":0,"files":0}
        keep=None
        target=original
        if action=="apply":
            exe_hash=digest(st["exe"]);server_hash=digest(st["server"])
            with tempfile.TemporaryDirectory(prefix="antigravity-lingua-") as stage:
                target,web,info=compile_local(a,st["server"],Path(stage),progress)
            Asar(target).check(st["external"])
            if (exe_hash,server_hash)!=(digest(st["exe"]),digest(st["server"])):raise ValueError("编译期间客户端已更新")
            keep=info["bundle"]
            tree=publication.enter_context(bundles.publish(st["store"],keep,web))
            record=dict(header=st["header"],original=sha(original),patched=sha(target),bundle=keep,tree=tree,version=VERSION)
            immutable(safe_child(st["store"],"patch-"+sha(target)+".json"),json.dumps(record,sort_keys=True).encode())
            summary={k:info[k] for k in summary}
            if detail is not None:detail.update(info)
        progress("校验文件并原子切换",90)
        fault("staged");ready(st["root"])
        if digest(st["ar"])!=sha(before) or inspect_launcher(st["exe"])[1]!=st["header"]:raise ValueError("操作期间安装文件已变化，已取消切换")
        if before!=target:
            durable(st["ar"],target,True)
            try:
                fault("swapped")
                if digest(st["ar"])!=sha(target):raise IOError("替换后哈希校验失败")
            except BaseException:
                durable(st["ar"],before,True)
                if digest(st["ar"])!=sha(before):raise IOError("回滚校验失败")
                raise
        publication.close()
        try:bundles.cleanup(st["store"],keep)
        except (OSError,ValueError) as err:raise ValueError("切换已完成，旧资源清理失败。关闭占用后可重试："+str(err)) from err
        progress("完成",100)
        return summary
