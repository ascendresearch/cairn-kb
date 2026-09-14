#!/usr/bin/env python3
"""Per-API version windows from the headers, and a mechanical check of the extracted pages.

Tags are ordered by version, not by date: beta.3 was tagged before beta.2. A name's window is the
run of versions whose public headers declare it; `since` is its first version, `before` the first
later version that lacks it (null while it is still declared). `.pre` snapshots are not versions.

The check does not compare a page with itself: every prototype on a page at the documented tag is
matched, by name and by parameter count, against the declarations the same tag's headers make.

usage: lineage.py headers.json records.jsonl DOC_TAG OUT.json
"""
import json, re, sys

HEADERS, RECORDS, DOC_TAG, OUT = sys.argv[1:5]


def version_key(tag):
    m = re.match(r'^v(\d+(?:\.\d+)*)(?:-([0-9A-Za-z.-]+))?$', tag)
    release = tuple(int(x) for x in m.group(1).split('.'))
    pre = m.group(2)
    if pre is None:
        return (release, 1, ())
    ids = tuple((0, int(x), '') if x.isdigit() else (1, 0, x) for x in pre.split('.'))
    return (release, 0, ids)


def cann(tag):
    return tag[1:]


def top_level_params(signature):
    """Counts the parameters of the last parenthesised list in a declaration."""
    start = signature.rfind('(', 0, signature.rfind(')') + 1)
    inner = signature[start + 1: signature.rfind(')')]
    depth, count, seen = 0, 0, False
    for ch in inner:
        if ch in '<([{':
            depth += 1
        elif ch in '>)]}':
            depth -= 1
        elif ch == ',' and depth == 0:
            count += 1
        if not ch.isspace():
            seen = True
    if not seen or inner.strip() == 'void':
        return 0
    return count + 1


def function_name(prototype):
    code = ' '.join(prototype.split())
    m = re.search(r'([A-Za-z_]\w*)\s*\([^()]*(?:\([^()]*\)[^()]*)*\)\s*(?:const)?\s*;?\s*$', code)
    return m.group(1) if m else None


headers = json.load(open(HEADERS))
tags = sorted((t for t in headers['tags'] if '.pre' not in t), key=version_key)
records = [json.loads(line) for line in open(RECORDS)]

windows = {}
for name in set(n for t in tags for n in headers['tags'][t]['names']):
    present = [t for t in tags if name in headers['tags'][t]['names']]
    first = present[0]
    after = tags[tags.index(first):]
    gap = next((t for t in after if name not in headers['tags'][t]['names']), None)
    windows[name] = {'since': cann(first), 'before': cann(gap) if gap else None,
                     'present_in': [cann(t) for t in present]}

doc_names = headers['tags'][DOC_TAG]['names']
out, stats = [], {'api_pages': 0, 'prototypes': 0, 'declared': 0, 'count_matches': 0,
                  'undeclared': [], 'count_mismatch': []}
for rec in records:
    if rec['status'] == 'overview':
        continue
    stats['api_pages'] += 1
    if rec.get('kind') == 'type':
        # A type's page is checked by its name: a declaration has no parameter list to count. Where
        # a kernel reaches it, and so what to include, is types.py's to say, not this index's, which
        # also holds the host-side tiling headers.
        declared = doc_names.get(rec['api'])
        found = bool(declared) and declared['kind'] != 'function'
        stats['types'] = stats.get('types', 0) + 1
        if not found:
            stats['undeclared'].append(f"{rec['title']}: {rec['api']} (type)")
        out.append({'page': rec['page'], 'title': rec['title'], 'api': rec['api'],
                    'checks': [{'name': rec['api'], 'declared': found, 'type': True}],
                    'windows': {rec['api']: windows.get(rec['api'])}, 'declaring_headers': [], 'header_sha256': {}})
        continue
    checks = []
    for proto in rec['prototypes']:
        name = function_name(proto)
        if name is None:
            checks.append({'prototype': proto[:200], 'name': None, 'declared': None})
            continue
        stats['prototypes'] += 1
        declared = doc_names.get(name)
        if declared and not declared['decls'] and 'implementation' in declared.get('where', []):
            checks.append({'name': name, 'declared': True, 'public': False, 'headers': []})
            stats['declared'] += 1
            stats['count_matches'] += 1
            stats.setdefault('implementation_only', 0)
            stats['implementation_only'] += 1
            continue
        if not declared:
            checks.append({'name': name, 'declared': False})
            stats['undeclared'].append(f"{rec['title']}: {name}")
            continue
        stats['declared'] += 1
        want = top_level_params(proto)
        counts = sorted({top_level_params(d) for d in declared['decls']})
        match = want in counts or not declared['decls']
        stats['count_matches'] += match
        if not match:
            stats['count_mismatch'].append(f"{rec['title']}: {name} page {want} headers {counts}")
        checks.append({'name': name, 'declared': True, 'params_page': want,
                       'params_headers': counts, 'headers': declared['headers']})
    names = sorted({c['name'] for c in checks if c.get('name')})
    out.append({
        'page': rec['page'], 'title': rec['title'], 'api': rec['api'],
        'checks': checks,
        'windows': {n: windows.get(n) for n in names},
        'declaring_headers': sorted({h for c in checks for h in c.get('headers', [])}),
        'header_sha256': {h: headers['tags'][DOC_TAG]['header_sha256'][h]
                          for c in checks for h in c.get('headers', [])},
    })
json.dump({'doc_tag': DOC_TAG, 'tags': [cann(t) for t in tags], 'pages': out, 'windows': windows},
          open(OUT, 'w'), ensure_ascii=False)
short = dict(stats, undeclared=len(stats['undeclared']), count_mismatch=len(stats['count_mismatch']))
print(json.dumps(short))
print('undeclared sample:', stats['undeclared'][:10])
print('count mismatch sample:', stats['count_mismatch'][:10])
for probe in ('GetWithOffset', 'UpdateMask', 'DataCopyPad', 'Select', 'PipeBarrier'):
    print(probe, windows.get(probe))
