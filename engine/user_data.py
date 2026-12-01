"""Shared offline dictionary operations for Tk and the patch compiler."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from .catalog import ROOT, DIR, check_pair, load, unique


def user_call(op, arg=None):
    if op == "import":
        validate_import(arg)
    node = ROOT/"runtime/node.exe" if getattr(sys, "frozen", False) else shutil.which("node")
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith("NODE_")}
    p = subprocess.run([str(node), str(ROOT/"engine/user-store.cjs")], env=env,
                       input=json.dumps([op,arg]).encode(), capture_output=True,
                       creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),timeout=20)
    if p.returncode:
        raise ValueError(p.stderr.decode("utf8","replace")[:500])
    return json.loads(p.stdout)


def validate_import(data):
    if not isinstance(data,dict) or set(data)!={"ui","dynamic"} or not all(isinstance(v,dict) for v in data.values()):
        raise ValueError('补译包需要 ui 和 dynamic 两个对象')
    glossary=load(DIR/"glossary.json")
    fields=load(DIR/"dynamic.json")
    for key in data["dynamic"]:
        if key not in fields:raise ValueError("未知动态字段 "+key)
    for mapping in [data["ui"],*data["dynamic"].values()]:
        if not isinstance(mapping,dict):raise ValueError("翻译映射格式错误")
        for en,zh in mapping.items():
            issue=check_pair(en,zh,glossary)
            if issue:raise ValueError(en+" · "+issue)


def parse_import(text):
    data=json.loads(text.strip(),object_pairs_hook=unique)
    validate_import(data)
    return data

