import collections
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "dictionaries"
TOKEN = re.compile(r"\{#\d+\}|\{\{[^\n{}]+\}\}|\$\{[^{}]+\}|\{\d+\}|\{[\w.]+\}|%(?:\d+\$)?[sdif]|</?[\w-]+(?:\s[^<>]*)?/?>|\r\n|\n|\t|https?://[^\s<>)]+|\x60[^·\x60]+\x60")
BRANDS = re.compile(r"(?<![\w])(?:Antigravity|Gemini|GitHub|Google|Ctrl\+[A-Za-z0-9+]+|MCP|API|HTTP|CLI|IDE|JSON|YAML|WSL|SSH|Git|URL)(?![\w])",re.I | re.ASCII)

def unique(pairs):
    out = {}
    for k,v in pairs:
        if k in out:
            raise ValueError("重复键 " + k)
        out[k] = v
    return out

def load(path):
    return json.loads(path.read_text("utf-8"), object_pairs_hook=unique)

def terms(source, glossary):
    # More specific phrases consume their spans before a shorter term can match.
    rest = source
    for key,value in sorted(glossary.items(), key=lambda kv:-len(kv[0])):
        pattern = r"(?<![A-Za-z])" + re.escape(key) + (r"(?:s|es)?" if key[-1:].islower() and not key.endswith("s") else "") + r"(?![A-Za-z])"
        if re.search(pattern, rest, re.I):
            yield key,value
            rest = re.sub(pattern, " ", rest, flags=re.I)

def check_pair(en, zh, glossary):
    if not isinstance(zh,str) or not zh.strip():
        return "空译文"
    if TOKEN.findall(en) != TOKEN.findall(zh):
        return "格式或占位符"
    for key,word in terms(en,glossary):
        if word.casefold() not in zh.casefold():
            return "术语 " + key
    for brand in BRANDS.findall(en):
        if brand.casefold() not in zh.casefold():
            return "品牌或快捷键 " + brand
    return ""

def catalog(directory=None):
    directory = DIR if directory is None else directory
    glossary = load(directory/"glossary.json")
    allow = load(directory/"allowlist-untranslated.json")
    dynamic = load(directory/"dynamic.json")
    entries = {}
    for p in sorted((directory/"ui").glob("*.json")):
        for en,zh in load(p).items():
            if en in entries or en in allow:
                raise ValueError("跨词典重复 " + en)
            issue = check_pair(en,zh,glossary)
            if issue: raise ValueError(f"{p.name} / {en} / {issue}")
            entries[en]=zh
    for field,words in dynamic.items():
        for en,zh in words.items():
            issue=check_pair(en,zh,glossary)
            if issue: raise ValueError(f"{field} / {en} / {issue}")
    if any(not isinstance(reason,str) or not reason.strip() for reason in allow.values()):
        raise ValueError("保留理由不能为空")
    for en,zh in load(directory/"features"/"layout-options.json").items():
        issue=check_pair(en,zh,glossary)
        if issue:raise ValueError(f"layout-options / {en} / {issue}")
    return entries,allow,dynamic
