"""Publish an immutable frontend directory before switching the local launcher."""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import zipfile
from .archive import digest, sha

BUNDLE = re.compile(r'bundle-[0-9a-f]{64}')
LEGACY = re.compile(r'lingua-[0-9a-f]{64}\.zip')


def regular(path):
    if path.is_symlink() or path.is_junction() or path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError('资源含重定向路径：'+path.name)


def files(root):
    regular(root)
    def raise_error(error):
        raise error
    for directory,dirs,names in root.walk(on_error=raise_error):
        for name in dirs+names:
            path=directory/name
            regular(path)
            if name in names:
                if not path.is_file():raise ValueError('异常资源文件')
                yield path


def tree_hash(root):
    entries={p.relative_to(root).as_posix():digest(p) for p in files(root)}
    return sha(json.dumps(entries,sort_keys=True).encode())


def archive_view(root):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        for p in files(root):z.write(p,p.relative_to(root).as_posix())
    return buf.getvalue()


def extract(blob,root):
    expected={}
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for item in z.infolist():
            name=item.filename.rstrip('/')
            parts=name.split('/')
            if any(not p or p in ('.','..') or os.path.isreserved(p) or '\\' in p or ':' in p for p in parts):
                raise ValueError('非法资源路径：'+name)
            path=root.joinpath(*parts)
            if item.is_dir():
                path.mkdir(parents=True,exist_ok=True)
                continue
            data=z.read(item)
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('xb') as f:f.write(data)
            expected[name]=sha(data)
    fingerprint=sha(json.dumps(expected,sort_keys=True).encode())
    if 'index.html' not in expected or tree_hash(root)!=fingerprint:
        raise ValueError('解压后的前端目录校验失败')
    return fingerprint


@contextlib.contextmanager
def publish(store,name,blob):
    if not BUNDLE.fullmatch(name) or name!='bundle-'+sha(blob):raise ValueError('目录指纹不匹配')
    target=store/name
    with tempfile.TemporaryDirectory(prefix='.bundle-stage-',dir=store) as tmp:
        stage=Path(tmp)/'new';stage.mkdir()
        fingerprint=extract(blob,stage)
        previous=Path(tmp)/'previous'
        if target.exists():
            if tree_hash(target)==fingerprint:
                yield fingerprint
                return
            os.rename(target,previous)
        try:
            os.rename(stage,target)
            try:yield fingerprint
            except BaseException:
                os.rename(target,stage)
                raise
        except BaseException:
            if previous.exists():os.rename(previous,target)
            raise


def cleanup(store,keep):
    for p in store.iterdir():
        if p.name==keep:continue
        if LEGACY.fullmatch(p.name):
            regular(p)
            if p.is_file():p.unlink()
        elif BUNDLE.fullmatch(p.name):
            if p.resolve().parent!=store.resolve():raise ValueError('资源目录越界')
            list(files(p))  # reject reparse points before recursive removal
            shutil.rmtree(p)

