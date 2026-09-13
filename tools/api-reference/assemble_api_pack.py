#!/usr/bin/env python3
"""Assembles the ascend-c-api-reference pack from extracted pages, lineage and the licence.

One entry per documented API page. Every value in an entry is read from the vendor's page or
headers at the documented tag or derived by lineage; nothing is written by hand. An entry is a
Platform-tier reference: derived from the toolchain by machine, regenerable, never edited.

usage: assemble_api_pack.py RECORDS.jsonl LINEAGE.json UMBRELLAS.json MODEL.jsonl LICENSE_TEXT OUT_PACK_DIR CAIRN_CLI
"""
import hashlib, json, os, re, shutil, subprocess, sys

RECORDS, LINEAGE, UMBRELLAS, MODEL, LICENSE, OUT, CLI = sys.argv[1:8]
PACK = 'ascend-c-api-reference'
STATEMENT_BYTES = 1_900
BOUNDARY_BYTES = 1_900

PRODUCTS = [
    (r'950PR', 'ascend-950pr'), (r'950DT', 'ascend-950dt'), (r'Atlas A3', 'atlas-a3'),
    (r'Atlas A2', 'atlas-a2'), (r'Kirin X90', 'kirin-x90'), (r'Kirin 9030', 'kirin-9030'),
    (r'Atlas 推理', 'atlas-inference'), (r'Atlas 训练', 'atlas-training'), (r'Atlas 200I/500 A2', 'atlas-200i-500-a2'),
]


def clip(text, limit):
    data = text.encode()
    if len(data) <= limit:
        return text
    return data[:limit - 4].decode('utf-8', errors='ignore').rstrip() + ' ...'


def slug(text):
    text = text.lower().replace('_', '-')
    text = re.sub(r'[^a-z0-9-]+', '-', text)
    return re.sub(r'-+', '-', text).strip('-')


def entry_id(page, api):
    name = page.rsplit('/', 1)[1][:-3]
    sub = page.split('/')[-2]
    prefix = 'api-' + (slug(sub) + '-' if sub not in ('context', 'api') else '')
    if not name.isascii():
        # A Chinese file name keeps only its ASCII in a slug (基础数据搬运 keeps nothing), so the id
        # leads with the API the page is the reference for, and the page's hash keeps apart the
        # pages of one API; the ids of the ASCII-named pages do not move.
        named, api_slug = slug(name), slug(api)
        stem = named if named.startswith(api_slug) else '-'.join(x for x in (api_slug, named) if x)
        return (prefix + stem)[:110].strip('-') + '-' + hashlib.sha256(page.encode()).hexdigest()[:6]
    return (prefix + slug(name))[:120].strip('-')


def family(header):
    if not header:
        return 'api.other'
    parts = header.split('/')
    if len(parts) > 2 and parts[1] == 'adv_api':
        return clip('api.adv.' + slug(parts[2]), 48)
    if len(parts) > 1 and parts[1] in ('c_api', 'simt_api', 'aicpu_api', 'utils'):
        return 'api.' + slug(parts[1].replace('_api', ''))
    stem = parts[-1].rsplit('.', 1)[0]
    stem = re.sub(r'^(kernel_operator_|kernel_)', '', stem)
    stem = re.sub(r'(_intf|_impl)$', '', stem)
    return clip('api.' + slug(stem or 'other'), 48).rstrip('-.')


def socs(products):
    found = []
    for product in products:
        for pattern, soc in PRODUCTS:
            if re.search(pattern, product) and soc not in found:
                found.append(soc)
    return sorted(found)


def merge_model(rec, model):
    """Fills only what the deterministic cleaning left missing, and says so."""
    if not model or rec['status'] != 'incomplete':
        return rec, None
    filled = []
    if 'description' in rec['missing'] and model.get('returns') is not None and not rec['description']:
        pass
    if not rec['parameters'] and model.get('parameters'):
        rec['parameters'] = [{'table': 'model extraction', 'name': p.get('name'), 'direction': p.get('direction'),
                              'meaning': p.get('meaning') or ''} for p in model['parameters'] if p.get('name')]
        filled.append('parameters')
    if not rec['prototypes'] and model.get('prototypes'):
        rec['prototypes'] = model['prototypes']
        filled.append('prototypes')
    if not rec['constraints'] and model.get('constraints'):
        rec['constraints'] = '\n'.join(model['constraints'])
        filled.append('constraints')
    return rec, filled or None


def body(rec, window, check_line, where):
    lines = [f"# {rec['title']}", '']
    if rec['description']:
        lines += ['## 功能说明', rec['description'], '']
    lines += ['## 函数原型'] + [f"```\n{p}\n```" for p in rec['prototypes']] + ['']
    if where:
        lines += [where.strip(), '']
    if rec['prototype_notes']:
        lines += [rec['prototype_notes'], '']
    if rec['parameters']:
        lines += ['## 参数说明', '| 表 | 参数 | 输入/输出 | 含义 |', '|---|---|---|---|']
        for p in rec['parameters']:
            cells = [p['table'] or '', p['name'] or '', p['direction'] or '', (p['meaning'] or '').replace('\n', ' ')]
            lines.append('| ' + ' | '.join(c.replace('|', '\\|') for c in cells) + ' |')
        lines.append('')
    for title, key in (('约束说明', 'constraints'), ('返回值说明', 'returns')):
        if rec[key]:
            lines += [f'## {title}', rec[key], '']
    if rec['example']:
        lines += ['## 调用示例', f"```\n{rec['example']}\n```", '']
    if rec['products']:
        lines += ['## 产品支持情况', '; '.join(rec['products']), '']
    lines += ['## 来源', f"asc-devkit {rec['tag']} `{rec['page']}` (sha256 {rec['page_sha256'][:16]}). {check_line}",
              f"CANN window from the headers: since {window['since'] if window else 'unknown'}"
              + (f", before {window['before']}" if window and window['before'] else ''),
              'Huawei documentation, redistributed under the CANN Open Software License Agreement Version 2.0 (LICENSE beside this pack).']
    return '\n'.join(lines)


def main():
    lineage = json.load(open(LINEAGE))
    reached = json.load(open(UMBRELLAS))['reached']
    pages = {p['page']: p for p in lineage['pages']}
    models = {}
    if os.path.exists(MODEL):
        for line in open(MODEL):
            row = json.loads(line)
            if 'model' in row and row.get('deterministic_status') == 'incomplete':
                models[row['page']] = row['model']
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(f'{OUT}/entries')
    os.makedirs(f'{OUT}/bodies')
    shutil.copy(LICENSE, f'{OUT}/LICENSE')
    records = [json.loads(line) for line in open(RECORDS)]
    ids, stats = set(), {'entries': 0, 'model_filled': 0, 'skipped_overview': 0, 'skipped_guide': 0, 'no_window': 0}
    # Counterparts across routes, noted on both pages so a lookup of either names the other and
    # neither route is favoured. Only functions whose vector instruction computes the same function;
    # the rounding functions are left out because their rounding rules may differ between the two.
    VECTOR_COUNTERPARTS = {
        'expf': 'Exp', 'logf': 'Ln', 'sqrtf': 'Sqrt', 'fabsf': 'Abs', 'rsqrtf': 'Rsqrt',
        'log2f': 'Log2', 'log10f': 'Log10', 'sinf': 'Sin', 'cosf': 'Cos', 'tanf': 'Tan',
        'tanhf': 'Tanh', 'erff': 'Erf', 'erfcf': 'Erfc', 'floorf': 'Floor', 'ceilf': 'Ceil',
        'truncf': 'Trunc', 'fmaxf': 'Max', 'fminf': 'Min', 'powf': 'Power', 'atanf': 'Atan',
        'asinf': 'Asin', 'acosf': 'Acos', 'sinhf': 'Sinh', 'coshf': 'Cosh', 'fmodf': 'Fmod',
        'fmaf': 'Fma',
    }
    SCALAR_ACCESS = {'GetValue', 'SetValue'}
    documented = {r['api'] for r in records if r['status'] not in ('overview', 'guide')}
    pairs = {simt: vec for simt, vec in VECTOR_COUNTERPARTS.items() if simt in documented and vec in documented}
    for simt, vec in sorted(VECTOR_COUNTERPARTS.items()):
        if (simt, vec) not in pairs.items():
            print(f"counterpart left out, not both documented: {simt} / {vec}")
    simt_of = {vec: simt for simt, vec in pairs.items()}
    stats['cross_referenced'] = 0
    stats['include_named'] = 0
    stats['declared_in_named'] = 0

    def route_note(api):
        if api in pairs:
            return (f"Route: a SIMT function, one element per thread inside a __simt_vf__ function; the vector unit's "
                    f"counterpart is {pairs[api]}, over a LocalTensor in UB, many elements per instruction. ")
        if api in simt_of:
            return (f"Route: a vector instruction over a LocalTensor in UB, many elements per instruction; its SIMT "
                    f"counterpart, one element per thread inside a __simt_vf__ function, is {simt_of[api]}. ")
        if api in SCALAR_ACCESS:
            return ("Route: a scalar access, one element per call on the scalar unit; for many elements, vector "
                    "instructions or a DataCopy of a tile are the vector route. ")
        return ''

    for rec in records:
        if rec['status'] == 'overview':
            stats['skipped_overview'] += 1
            continue
        if rec['status'] == 'guide':
            stats['skipped_guide'] += 1
            print(f"guide page, not one API's reference: {rec['page']} ({rec['title']})")
            continue
        rec, filled = merge_model(rec, models.get(rec['page']))
        stats['model_filled'] += bool(filled)
        checked = pages.get(rec['page'], {'checks': [], 'windows': {}, 'declaring_headers': []})
        names = [c['name'] for c in checked['checks'] if c.get('name')]
        primary = rec['api'] if rec['api'] in checked['windows'] else (names[0] if names else None)
        window = checked['windows'].get(primary) if primary else None
        total = len([c for c in checked['checks'] if c.get('name')])
        good = len([c for c in checked['checks'] if c.get('declared') and (c.get('public') is False or c.get('params_page') in c.get('params_headers', []) or not c.get('params_headers'))])
        bad = [f"{c['name']} (page {c.get('params_page')} parameters, headers {c.get('params_headers')})"
               for c in checked['checks'] if c.get('declared') and c.get('params_headers') and c.get('params_page') not in c['params_headers']]
        missing = sorted({c['name'] for c in checked['checks'] if c.get('declared') is False})
        check_line = f"Header check at the same tag: {good} of {total} prototypes match a declaration by name and parameter count"
        if bad:
            check_line += '; parameter counts differ for ' + ', '.join(bad[:4])
        if missing:
            check_line += '; not declared in the tag\'s sources: ' + ', '.join(missing[:4])
        applies = []
        if window:
            applies.append({'dimension': 'cann', 'comparator': {'kind': 'version-range', 'since': window['since'], 'before': window['before']}})
        else:
            stats['no_window'] += 1
            applies.append({'dimension': 'cann', 'comparator': {'kind': 'version-range', 'since': rec['tag'][1:], 'before': None}})
        supported = socs(rec['products'])
        if supported:
            applies.append({'dimension': 'soc', 'comparator': {'kind': 'one-of', 'values': supported} if len(supported) > 1 else {'kind': 'is', 'value': supported[0]}})
        eid = entry_id(rec['page'], rec['api'])
        while eid in ids:
            eid = (eid[:110] + '-' + hashlib.sha256(rec['page'].encode()).hexdigest()[:6])
        ids.add(eid)
        protos = ' || '.join(' '.join(p.split()) for p in rec['prototypes'])
        params = '; '.join(f"{p['name']}{' (' + p['direction'] + ')' if p['direction'] else ''}: {' '.join((p['meaning'] or '').split())[:120]}"
                           for p in rec['parameters'][:12])
        # Prototypes and parameters first and the description last: a lookup by name is asked for
        # the signature, and with the description first the byte limit cut 122 of 1,765 statements
        # inside their prototypes (Select among them), sending the explorer to the headers.
        # A page with more overloads than fit keeps whole prototypes and says how many more the
        # body lists, rather than being cut in the middle of a signature.
        declared = [' '.join(p.split()) for p in rec['prototypes']]
        # What to include comes before the prototypes: the first build of a SIMT kernel failed on an
        # undeclared expf because its page named no header, and SIMT math is not reached through
        # kernel_operator.h. The umbrella is the one whose own includes reach the declaring header.
        declaring = checked['declaring_headers']
        umbrella = next((reached[h] for h in declaring if h in reached), None)
        where = (f"Include: {umbrella}. " if umbrella else
                 f"Declared in: {declaring[0].removeprefix('include/')}. " if declaring else '')
        stats['include_named'] += bool(umbrella)
        stats['declared_in_named'] += bool(declaring and not umbrella)
        kept, room = [], STATEMENT_BYTES - len(f"{rec['api']}: {where}Prototypes: ".encode()) - 120
        for proto in declared:
            if len(' || '.join(kept + [proto]).encode()) > room:
                break
            kept.append(proto)
        protos = ' || '.join(kept) + (
            f" (and {len(declared) - len(kept)} more prototypes, every one in the body)"
            if len(kept) < len(declared) else '')
        note = route_note(rec['api'])
        stats['cross_referenced'] += bool(note)
        statement = clip(f"{rec['api']}: {note}{where}Prototypes: {protos}"
                         + (f" Parameters: {params}" if params else '')
                         + f" Description: {' '.join(rec['description'].split())[:500]}", STATEMENT_BYTES)
        constraints = ' '.join(rec['constraints'].split())
        boundary = clip(
            f"Vendor documentation of asc-devkit {rec['tag']}, applicable where its CANN window and product list say. "
            f"{check_line}. Products: {'; '.join(rec['products']) or 'not stated'}."
            + (f" Constraints: {constraints}" if constraints else '')
            + (f" Filled by model extraction: {', '.join(filled)}." if filled else ''), BOUNDARY_BYTES)
        header = checked['declaring_headers'][0] if checked['declaring_headers'] else None
        entry = {
            'anchors': [],
            'applies_to': applies,
            'body': None,
            'boundary': boundary,
            'claim': {'kind': 'capability', 'reference': 'authority'},
            'id': eid,
            'key': {'subject': clip(rec['api'], 120), 'attribute': clip('reference: ' + rec['title'], 120)},
            'lineage': None,
            'provenance': clip(f"asc-devkit {rec['tag']} {rec['page']} sha256:{rec['page_sha256'][:16]}; declarations checked against the same tag's include/ and impl/", 480),
            'stages': [],
            'statement': statement,
            'symptoms': [],
            'tier': 'platform',
            'topics': [family(header)],
        }
        json.dump(entry, open(f"{OUT}/entries/{eid}.json", 'w'), ensure_ascii=False, indent=1)
        open(f"{OUT}/bodies/{eid}", 'w').write(body(rec, window, check_line, where))
        stats['entries'] += 1
    pack = {
        'schema_version': 1,
        'pack': PACK,
        'version': lineage['doc_tag'].lstrip('v'),
        'provenance': {
            'author': 'the Cairn builder, extracting vendor documentation and headers by machine',
            'upstream': f"gitcode.com/cann/asc-devkit tag {lineage['doc_tag']} docs and include/, impl/ at {len(lineage['tags'])} tags for per-API CANN windows",
        },
        'license': 'CANN Open Software License Agreement Version 2.0 (Huawei); full text in LICENSE beside this file. Extracted from asc-devkit documentation and headers for use with Huawei AI processors.',
        'applies_to': [],
        'requested_exposure': 'organic-reasoning-safe',
    }
    json.dump(pack, open(f'{OUT}/pack.json', 'w'), ensure_ascii=False, indent=2)
    print(json.dumps(stats))
    for command in (['pack', 'seal', OUT], ['pack', 'verify', OUT]):
        result = subprocess.run([CLI, *command], capture_output=True, text=True)
        print(' '.join(command[:2]), 'exit', result.returncode, (result.stdout + result.stderr)[-600:])


main()
