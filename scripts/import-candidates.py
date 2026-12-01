"""Review offline renderer samples before publishing dictionary changes."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine.catalog import DIR, catalog, check_pair, load, unique

ATTRS = {'text', 'placeholder', 'title', 'aria-label', 'alt'}


def read_export(path):
    data = json.loads(path.read_text('utf-8-sig'), object_pairs_hook=unique)
    if not isinstance(data, dict) or type(data.get('schemaVersion')) is not int or data['schemaVersion'] != 1:
        raise ValueError('不支持的采集或审核格式')
    return data


def encode(data):
    return (json.dumps(data, indent=2, ensure_ascii=False) + '\n').encode('utf8')


def observed_sites(path):
    by_word = {}
    if path.is_file():
        for row in load(path)['sites']:
            if row.get('context'):
                by_word.setdefault(row['word'],set()).add(row['context'])
    return by_word


def triage(data, directory, sites=None):
    words, allowed, dynamic = catalog(directory)
    candidates = {}
    locations = {}
    total = skipped = 0
    for source in ('dynamic', 'ui'):
        for sample in data.get(source, []):
            text = sample['text']
            count = sample['count']
            if not isinstance(text, str) or type(count) is not int or count < 1:
                raise ValueError('样本格式错误')
            field = sample['field'] if source == 'dynamic' else ''
            if source == 'dynamic' and field not in dynamic:
                raise ValueError('未知动态字段')
            total += 1
            if not text.strip() or text in allowed or text in (dynamic[field] if field else words):
                skipped += 1
                continue
            key = source, field, text
            if key not in candidates:
                row = dict(source=source, text=text, count=0, zh='', action='translate', reason='')
                if field:
                    row['field'] = field
                else:
                    row.update(module='additional.json', locations=[], approvedContexts=[],
                               suggestedContexts=sorted((sites or {}).get(text, [])),
                               possibleInterpolation=bool(re.search(r'\d|\{.+?\}|\.\.\.|…', text)))
                    locations[key] = Counter()
                candidates[key] = row
            candidates[key]['count'] += count
            if not field:
                loc = sample['attr'], sample['tag'], sample.get('role', '')
                if loc[0] not in ATTRS or not all(isinstance(v, str) for v in loc):
                    raise ValueError('UI 位置格式错误')
                locations[key][loc] += count
    for key, counts in locations.items():
        candidates[key]['locations'] = [dict(attr=a, tag=t, role=r, count=n) for (a,t,r),n in counts.items()]
    print(f'总计 {total}，已收录或脱敏跳过 {skipped}，新增动态 {len(candidates)-len(locations)}，新增 UI {len(locations)}')
    return dict(schemaVersion=1, candidates=list(candidates.values()))


def prepare(review, stage, sites):
    contexts = load(stage/'contexts.json')
    words, allowed, dynamic = catalog(stage)
    glossary = load(stage/'glossary.json')
    modules = {p.name: load(p) for p in (stage/'ui').glob('*.json')}
    dynamic_texts = set().union(*dynamic.values())
    touched = {}
    seen = set()
    for item in review['candidates']:
        source, text, action = item['source'], item['text'], item['action']
        field = item.get('field') if source == 'dynamic' else None
        if source not in {'dynamic','ui'} or (source == 'dynamic' and field not in dynamic):
            raise ValueError('无效来源或动态字段')
        if not isinstance(text, str) or not text.strip():
            raise ValueError('原文不能为空')
        identity = source, field, text
        if identity in seen:
            raise ValueError('审核清单重复键 ' + text)
        seen.add(identity)
        if action == 'ignore':
            continue
        if action == 'allowlist':
            reason = item.get('reason')
            if not isinstance(reason,str) or not reason.strip():
                raise ValueError('保留理由不能为空')
            if text in allowed or text in words or text in dynamic_texts:
                raise ValueError('白名单与已有条目冲突 ' + text)
            allowed[text] = reason
            touched[Path('allowlist-untranslated.json')] = allowed
            continue
        if action != 'translate':
            raise ValueError('未知审核操作')
        issue = check_pair(text, item.get('zh'), glossary)
        if issue:
            raise ValueError(text+' / '+issue)
        if text in allowed or text in (dynamic[field] if field else words):
            raise ValueError('词典重复键 ' + text)
        if field:
            dynamic[field][text] = item['zh']
            dynamic_texts.add(text)
            touched[Path('dynamic.json')] = dynamic
        else:
            module = item.get('module')
            if module not in modules:
                raise ValueError('请指定已有 UI 词典文件名')
            approved = item.get('approvedContexts', [])
            if not isinstance(approved,list) or any(c not in sites.get(text,()) for c in approved):
                raise ValueError('上下文须来自同一原文的官方 AST 快照')
            if approved:
                contexts[text] = sorted(set(contexts.get(text,[])).union(approved))
                touched[Path('contexts.json')] = contexts
            elif not contexts.get(text):
                print('尚待确认静态 AST 位置：',text)
            words[text] = modules[module][text] = item['zh']
            touched[Path('ui')/module] = modules[module]
    for rel, value in touched.items():
        (stage/rel).write_bytes(encode(value))
    catalog(stage)
    return list(touched)


def apply(review, directory, dry_run=False):
    import msvcrt
    # Cooperating importers share one Windows byte-range lock, released on exit.
    work = directory.parent/'.sandbox/work'
    work.mkdir(parents=True, exist_ok=True)
    with (work/'import-candidates.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        with tempfile.TemporaryDirectory(dir=directory.parent) as temp:
            stage = Path(temp)/'stage'
            backup = Path(temp)/'before'
            shutil.copytree(directory, backup)
            shutil.copytree(backup, stage)
            touched = prepare(review, stage, observed_sites(work/'extract-diff.json'))
            if dry_run:
                return touched
            published = []
            try:
                for rel in touched:
                    if (directory/rel).read_bytes() != (backup/rel).read_bytes():
                        raise ValueError('词典在审核期间被其他编辑器修改')
                    os.replace(stage/rel, directory/rel)
                    published.append(rel)
                catalog(directory)
            except BaseException:
                for rel in reversed(published):
                    os.replace(backup/rel, directory/rel)
                raise
            return touched


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    extract = commands.add_parser('triage')
    extract.add_argument('input', type=Path)
    extract.add_argument('--out', type=Path, default=ROOT/'.sandbox/work/pending-translations.json')
    publish = commands.add_parser('apply')
    publish.add_argument('input', type=Path)
    publish.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    data = read_export(args.input)
    if args.command == 'apply':
        touched = apply(data, DIR, args.dry_run)
        print('预检通过' if args.dry_run else '入库完成', *map(str,touched))
    else:
        result = triage(data, DIR, observed_sites(ROOT/'.sandbox/work/extract-diff.json'))
        if args.out.resolve().is_relative_to(DIR.resolve()) or args.out.resolve()==args.input.resolve():
            raise ValueError('审核清单须与词典和采集文件分开保存')
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(encode(result))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, TypeError, OSError, KeyError) as error:
        sys.exit(str(error))
