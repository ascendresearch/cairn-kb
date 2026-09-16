#!/usr/bin/env python3
"""Assembles the ascend-c-api-reference pack from extracted pages, lineage and the licence.

One entry per documented API page. Every value in an entry is read from the vendor's page or
headers at the documented tag or derived by lineage; nothing is written by hand. An entry is a
Platform-tier reference: derived from the toolchain by machine, regenerable, never edited.

Besides the pages, one entry per type a page uses and the vendor does not document (TYPES.json, from
types.py): its declaration as a kernel reaches it, what to include, the field meanings when a page's
table gives them, and which APIs use it.

And one entry per ACL runtime call or type a kernel's host code uses (ACL_HOST.json, from acl_host.py): the
host side, read from the pinned build image's headers because asc-devkit does not carry them.

And two entries per product family from the image's platform files (PLATFORM.json, from platform.py): its
SKUs with their core counts, clocks, L2 and memory, and the per-core buffer sizes, UB banks and register widths.

usage: assemble_api_pack.py RECORDS.jsonl LINEAGE.json UMBRELLAS.json TYPES.json ACL_HOST.json PLATFORM.json MODEL.jsonl LICENSE_TEXT OUT_PACK_DIR CAIRN_CLI
"""
import collections, hashlib, json, os, re, shutil, subprocess, sys
from decl import outline, clip_lines

RECORDS, LINEAGE, UMBRELLAS, TYPES, ACL_HOST, PLATFORM, MODEL, LICENSE, OUT, CLI = sys.argv[1:11]
PACK = 'ascend-c-api-reference'
STATEMENT_BYTES = 1_900
# Fewest bytes a section the API shape has no name for needs before it is an entry. Below it a
# heading carries a sentence of navigation; above it, the page's own material.
GENERAL_SECTION_BYTES = 300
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


def parameter_types(prototype):
    """What a declaration takes, as the vendor wrote it: `Init(const TCubeTiling* __restrict, TPipe*)`.

    What tells apart the pages that share a name. The vendor documents one page per class method, so
    the library holds twelve `Init` pages and nine `GetTiling` pages, each the reference for a
    different class, and their titles are all the bare method name. The parameter list is copied
    rather than reduced to types, because reducing it means guessing which word is a name.
    """
    if '(' not in prototype:
        return ''
    inside = prototype[prototype.find('(') + 1:prototype.rfind(')')]
    return ' '.join(inside.split())


def general_topic(page):
    """Where a page of general material is filed: by the API directory it sits in, else api.general."""
    parts = page.split('/')
    for directory in ('c_api', 'simt_api', 'tensor_api', 'aicpu_api'):
        if directory in parts:
            return 'api.' + slug(directory.replace('_api', ''))
    return 'api.general'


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
    lines += ['## 定义' if rec.get('kind') == 'type' else '## 函数原型'] + [f"```\n{p}\n```" for p in rec['prototypes']] + ['']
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


# A product family's platform files: the prefix of their SoC_version, the soc a task resolves, and how
# npu-smi names a card of it (its 'NPU Name' is the SoC_version's suffix, 9579 for Ascend950PR_9579).
PLATFORM_FAMILIES = [
    ('Ascend950PR', 'ascend-950pr', 'Ascend 950PR', '3510'), ('Ascend950DT', 'ascend-950dt', 'Ascend 950DT', '3510'),
    ('Ascend910B', 'atlas-a2', 'Atlas A2 (Ascend 910B)', '2201'), ('Ascend910_93', 'atlas-a3', 'Atlas A3 (Ascend 910_93)', '2201'),
]


def platform_entries(platform, ids):
    """Two platform references per family: the SKU table, and what every SKU of it shares per core.

    Every value is copied from the platform files; the only arithmetic is a unit conversion stated
    beside it. A per-core value that differs between SKUs is listed per SKU rather than as one."""
    made = 0
    for prefix, soc, label, npu_arch in PLATFORM_FAMILIES:
        v = lambda s, sec, k: s['values'].get(sec, {}).get(k)
        named = [s for s in platform['skus'] if s['file'].startswith(prefix)]
        # A file named for the family that declares another architecture (Ascend910B.ini says NpuArch
        # 1001) describes no SKU of it; it is left out by name rather than averaged into the table.
        skus = [s for s in named if v(s, 'version', 'NpuArch') == npu_arch]
        left_out = [f"{s['file']} declares NpuArch {v(s, 'version', 'NpuArch')}" for s in named if s not in skus]
        if not skus:
            continue
        files = ', '.join(f"{s['file']} (sha256 {s['sha256'][:16]})" for s in skus)
        arch = sorted({v(s, 'version', 'NpuArch') for s in skus})

        def row(s):
            # A file that leaves a value out is shown as leaving it out, never as zero.
            mem, l2 = v(s, 'SoCInfo', 'memory_size'), v(s, 'SoCInfo', 'l2_size')
            freq = v(s, 'AICoreSpec', 'cube_freq') or v(s, 'VectorCoreSpec', 'vec_freq')
            stated = lambda value, text: text if value is not None else 'not stated'
            return (f"{v(s, 'version', 'SoC_version')}: {stated(v(s, 'SoCInfo', 'ai_core_cnt'), str(v(s, 'SoCInfo', 'ai_core_cnt')))} AI cores, "
                    f"{stated(v(s, 'SoCInfo', 'vector_core_cnt'), str(v(s, 'SoCInfo', 'vector_core_cnt')))} vector cores, "
                    f"{stated(v(s, 'SoCInfo', 'cube_core_cnt'), str(v(s, 'SoCInfo', 'cube_core_cnt')))} cube cores, "
                    f"clock {stated(freq, f'{freq} MHz')}, L2 {stated(l2, f'{int(l2) // 2**20} MiB' if l2 else '')}, "
                    f"memory {stated(mem, f'{int(mem) / 2**30:.0f} GiB' if mem else '')}, "
                    f"ddr_rate {stated(v(s, 'AICoreMemoryRates', 'ddr_rate'), str(v(s, 'AICoreMemoryRates', 'ddr_rate')))}")
        rows = [row(s) for s in skus]
        counts = sorted({int(v(s, 'SoCInfo', 'ai_core_cnt')) for s in skus if v(s, 'SoCInfo', 'ai_core_cnt') is not None})
        statement = (f"{label} platform files: {len(skus)} SKUs, NpuArch {', '.join(arch)}. One product name covers SKUs from "
                     f"{counts[0]} to {counts[-1]} AI cores, so read core counts at run time (GetCoreNumAiv/GetCoreNumAic in a kernel, "
                     "aclrtGetDeviceInfo with ACL_DEV_ATTR_VECTOR_CORE_NUM or ACL_DEV_ATTR_AICORE_CORE_NUM on the host); npu-smi info "
                     f"-t board -i N names a card's SKU as its NPU Name, the SoC_version's suffix. Per SKU: " + '; '.join(rows) + '.')
        common_keys = [('AICoreSpec', k) for k in FIELDS_PER_CORE] + [('AICoreMemoryRates', k) for k in RATE_KEYS]
        shared, varying = [], []
        for sec, k in common_keys:
            values = {v(s, sec, k) for s in skus}
            if values == {None}:
                continue
            if len(values) == 1:
                shared.append(f"{k} {values.pop()}")
            else:
                varying.append(f"{k} " + ', '.join(f"{v(s, 'version', 'SoC_version')}={v(s, sec, k)}" for s in skus))
        mkn = {json.dumps(s['values'].get('DtypeMKN', {}), sort_keys=True) for s in skus}
        mkn_text = ''
        if len(mkn) == 1 and mkn != {'{}'}:
            table = json.loads(mkn.pop())
            mkn_text = ' Cube fractal M,K,N by dtype (DtypeMKN): ' + '; '.join(f"{k} {val}" for k, val in table.items()) + '.'
        per_core = (f"{label} per-core parameters shared by every SKU in its platform files (sizes in bytes, widths in bytes, "
                    "rates as the files declare them): " + ', '.join(shared) + '.'
                    + (' Differing by SKU: ' + '; '.join(varying) + '.' if varying else '') + mkn_text
                    + " ub_size is the UB a kernel may use; the physical UB is larger by the reserved stack and internal areas.")
        boundary = (f"Read by machine from x86_64-linux/data/platform_config in the pinned build image {platform['image']} (CANN {platform['cann']}): "
                    f"{files}. Other CANN releases were not read, so the window starts at this one. These are the vendor's declared "
                    "parameters for its compilers and tiling; the rates' unit is not stated in the files, and none of this is a measured "
                    "bandwidth or throughput, which only a probe on the card establishes."
                    + (f" Left out as another architecture: {'; '.join(left_out)}." if left_out else ''))
        for suffix, subject, attribute, text in (
                ('skus', f"{prefix} platform files", 'reference: SKUs, core counts, clocks, L2 and memory size', statement),
                ('per-core', f"{prefix} per-core buffers and registers", 'reference: UB, L1, L0, fixpipe and bias-table sizes, UB banks, register widths', per_core)):
            eid = f"api-platform-{slug(prefix)}-{suffix}"
            assert eid not in ids, eid
            ids.add(eid)
            entry = {
                'anchors': [],
                'applies_to': [{'dimension': 'cann', 'comparator': {'kind': 'version-range', 'since': platform['cann'], 'before': None}},
                               {'dimension': 'soc', 'comparator': {'kind': 'is', 'value': soc}}],
                'body': None,
                'boundary': clip(boundary, BOUNDARY_BYTES),
                'claim': {'kind': 'capability', 'reference': 'authority'},
                'id': eid,
                'key': {'subject': clip(subject, 120), 'attribute': clip(attribute, 120)},
                'lineage': None,
                'provenance': clip(f"CANN {platform['cann']} in image {platform['image']}: x86_64-linux/data/platform_config/{prefix}*.ini, "
                                   f"{len(skus)} files; read by machine from the image's own platform files", 480),
                'stages': [],
                'statement': clip(text, STATEMENT_BYTES),
                'symptoms': [],
                'tier': 'platform',
                'topics': ['api.platform'],
            }
            lines = [f"# {subject}", '', text, '', '## 来源'] + [
                f"- x86_64-linux/data/platform_config/{s['file']} sha256 {s['sha256']}" for s in skus] + [
                f"CANN {platform['cann']} in the pinned build image {platform['image']}.",
                'Huawei source, redistributed under the CANN Open Software License Agreement Version 2.0 (LICENSE beside this pack).']
            json.dump(entry, open(f"{OUT}/entries/{eid}.json", 'w'), ensure_ascii=False, indent=1)
            open(f"{OUT}/bodies/{eid}", 'w').write('\n'.join(lines))
            made += 1
    return made


FIELDS_PER_CORE = ['ub_size', 'ubblock_size', 'ubbank_num', 'ubbank_size', 'ubbank_group_num', 'ubsubbank_num', 'ubburst_in_one_block',
                   'l1_size', 'l0_a_size', 'l0_b_size', 'l0_c_size', 'fb0_size', 'fb1_size', 'fb2_size', 'fb3_size', 'bt_size',
                   'vec_calc_size', 'vector_reg_width', 'predicate_reg_width', 'wide_reg_width', 'cube_m_size', 'cube_n_size', 'cube_k_size']
RATE_KEYS = ['l2_rate', 'l2_read_rate', 'l2_write_rate', 'l1_to_l0_a_rate', 'l1_to_l0_b_rate', 'l1_to_ub_rate', 'l0_c_to_ub_rate',
             'ub_to_l2_rate', 'ub_to_ddr_rate', 'ub_to_l1_rate']


def main():
    lineage = json.load(open(LINEAGE))
    reached = json.load(open(UMBRELLAS))['reached']
    types = json.load(open(TYPES))
    host = json.load(open(ACL_HOST))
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
    # Subjects several pages share: their attribute says which declaration each page documents, so a
    # lookup of Init does not answer with twelve entries that read alike.
    shared = {name for name, count in collections.Counter(
        r['api'] for r in records if r['status'] != 'guide').items() if count > 1}
    # The vendor documents some APIs at two or three paths with the same text (SetGradOutput at
    # three, GetTiling's Conv3DBackpropInput overload at two). A page whose entry would repeat one
    # already written, in every field a reader sees, is left out rather than shown again.
    page_written = {}
    stats['page_repeats'] = 0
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
            # A page with no prototype section still documents its API when it carries the sections
            # that describe one. Twenty-four pages do, Gather, Scatter, Reduce and MatmulPolicy
            # among them, and dropping them dropped 15 KB of Gather's constraints with them.
            if not (rec['description'] or rec['parameters'] or rec['constraints']
                    or rec['returns'] or rec['example']):
                stats['skipped_overview'] += 1
                continue
            stats['prototype_less'] = stats.get('prototype_less', 0) + 1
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
        seen = types['pages'].get(rec['api']) if rec.get('kind') == 'type' else None
        if rec.get('kind') == 'type':
            check_line = (f"Header check at the same tag: {rec['api']} is declared in {seen['path']}"
                          + (f", which {seen['include']} reaches" if seen['include'] else ", which no umbrella header reaches")
                          if seen else f"Header check at the same tag: no declaration of {rec['api']} is reached from the umbrella headers")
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
        if rec.get('kind') == 'type':
            where = f"Include: {seen['include']}. " if seen and seen['include'] else ''
            umbrella = seen['include'] if seen else None
            stats['type_pages'] = stats.get('type_pages', 0) + 1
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
        if rec.get('kind') == 'type':
            # A type's page is asked for its members or values, in order: the declaration is outlined
            # line by line and gets most of the room, then the page's table of what each one means.
            head = f"{rec['api']}: {where}Declaration:\n"
            room = int((STATEMENT_BYTES - len(head.encode())) * 0.6)
            statement = clip(head + clip_lines(outline(rec['prototypes'][0]), room)
                             + (f"\nValues or fields: {params}" if params else '')
                             + f" Description: {' '.join(rec['description'].split())[:500]}", STATEMENT_BYTES)
        else:
            statement = clip(f"{rec['api']}: {note}{where}"
                             + (f"Prototypes: {protos}" if protos
                                else "The vendor's page for it states no prototype.")
                             + (f" Parameters: {params}" if params else '')
                             + f" Description: {' '.join(rec['description'].split())[:500]}", STATEMENT_BYTES)
        constraints = ' '.join(rec['constraints'].split())
        boundary = clip(
            f"Vendor documentation of asc-devkit {rec['tag']}, applicable where its CANN window and product list say. "
            f"{check_line}. Products: {'; '.join(rec['products']) or 'not stated'}."
            + (f" Constraints: {constraints}" if constraints else '')
            + (f" Filled by model extraction: {', '.join(filled)}." if filled else ''), BOUNDARY_BYTES)
        header = checked['declaring_headers'][0] if checked['declaring_headers'] else None
        attribute = 'reference: ' + rec['title']
        if rec['api'] in shared:
            takes = parameter_types(rec['prototypes'][0]) if rec['prototypes'] else ''
            attribute += f" ({takes})" if takes else ' (no parameters)'
        entry = {
            'anchors': [],
            'applies_to': applies,
            'body': None,
            'boundary': boundary,
            'claim': {'kind': 'capability', 'reference': 'authority'},
            'id': eid,
            'key': {'subject': clip(rec['api'], 120), 'attribute': clip(attribute, 120)},
            'lineage': None,
            'provenance': clip(f"asc-devkit {rec['tag']} {rec['page']} sha256:{rec['page_sha256'][:16]}; declarations checked against the same tag's include/ and impl/", 480),
            'stages': [],
            'statement': statement,
            'symptoms': [],
            'tier': 'platform',
            'topics': [family(header)],
        }
        repeated = hashlib.sha256(json.dumps(
            [entry['key'], entry['statement'], entry['boundary'], entry['topics'], entry['applies_to']],
            ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        if repeated in page_written:
            stats['page_repeats'] += 1
            ids.discard(eid)
            print(f"page repeated at another path, left out: {rec['page']} (already {page_written[repeated]})")
            continue
        page_written[repeated] = eid
        json.dump(entry, open(f"{OUT}/entries/{eid}.json", 'w'), ensure_ascii=False, indent=1)
        open(f"{OUT}/bodies/{eid}", 'w').write(body(rec, window, check_line, where))
        stats['entries'] += 1
    # One entry per section of a page the API shape has no name for: the alignment table, the
    # address-overlap rule, the pipeline types, the built-in types, the worked examples. Hundreds of
    # API pages point at this material by its heading ("通用地址重叠约束" is named by 140 entries and
    # "通用地址对齐约束" by 213), and until now the heading led nowhere.
    stats['general_sections'] = 0
    stats['general_repeats'] = 0
    # The vendor ships some general material at two paths (更多样例-27.md and 更多样例-84.md are the
    # same four examples). A section whose heading and text repeat one already written is the same
    # material at another path, and is left out rather than shown twice.
    written = {}
    for rec in records:
        if rec['status'] != 'overview':
            continue
        for section in rec.get('sections', []):
            if section['bytes'] < GENERAL_SECTION_BYTES:
                continue
            repeated = hashlib.sha256((section['heading'] + section['text']).encode()).hexdigest()
            if repeated in written:
                stats['general_repeats'] += 1
                print(f"section repeated at another path, left out: {rec['page']} {section['heading']} "
                      f"(already {written[repeated]})")
                continue
            named = slug(section['heading']) or hashlib.sha256(section['heading'].encode()).hexdigest()[:6]
            eid = (entry_id(rec['page'], rec['api'] or rec['title']) + '-' + named)[:120].strip('-')
            while eid in ids:
                eid = eid[:110] + '-' + hashlib.sha256((rec['page'] + section['heading']).encode()).hexdigest()[:6]
            ids.add(eid)
            supported = socs(rec['products'])
            applies = [{'dimension': 'cann', 'comparator': {'kind': 'version-range', 'since': rec['tag'][1:], 'before': None}}]
            if supported:
                applies.append({'dimension': 'soc', 'comparator': {'kind': 'one-of', 'values': supported} if len(supported) > 1 else {'kind': 'is', 'value': supported[0]}})
            entry = {
                'anchors': [],
                'applies_to': applies,
                'body': None,
                'boundary': clip(
                    f"Vendor documentation of asc-devkit {rec['tag']}: the section {section['heading']} of {rec['title']}. "
                    f"The page states no API prototype; it is the general material the API pages refer to by this "
                    f"heading, and where an API page states its own rule that page's rule governs. "
                    f"Products: {'; '.join(rec['products']) or 'not stated'}.", BOUNDARY_BYTES),
                'claim': {'kind': 'capability', 'reference': 'authority'},
                'id': eid,
                'key': {'subject': clip(section['heading'], 120), 'attribute': clip('reference: ' + rec['title'], 120)},
                'lineage': None,
                'provenance': clip(f"asc-devkit {rec['tag']} {rec['page']} sha256:{rec['page_sha256'][:16]}; the section "
                                   f"{section['heading']}, which the page's API shape has no name for", 480),
                'stages': [],
                'statement': clip(f"{section['heading']} ({rec['title']}): {section['text']}", STATEMENT_BYTES),
                'symptoms': [],
                'tier': 'platform',
                'topics': [general_topic(rec['page'])],
            }
            json.dump(entry, open(f"{OUT}/entries/{eid}.json", 'w'), ensure_ascii=False, indent=1)
            open(f"{OUT}/bodies/{eid}", 'w').write(
                f"{section['heading']} — {rec['title']}\nasc-devkit {rec['tag']} {rec['page']}\n\n{section['text']}\n")
            written[repeated] = eid
            stats['general_sections'] += 1
            stats['entries'] += 1

    stats['header_types'] = 0
    for name, t in sorted(types['types'].items()):
        for group in t['groups']:
            arch, variants = group['arch'], group['variants']
            first = variants[0]
            eid = ('api-type-' + slug(name) + (f"-{slug(arch)}" if arch else ''))[:120].strip('-')
            while eid in ids:
                eid = eid[:110] + '-' + hashlib.sha256((name + (arch or '')).encode()).hexdigest()[:6]
            ids.add(eid)
            where = f"Include: {t['include']}. " if t['include'] else f"Declared in: {first['path']}. "
            used = (f"Used by: {', '.join(t['used_by'][:8])}{' and others' if len(t['used_by']) > 8 else ''}. "
                    if t['used_by'] else '')
            head = (f"{name}: {'an' if t['kind'][0] in 'aeiou' else 'a'} {t['kind']} the headers declare{' for ' + arch if arch else ''}; the vendor has no page "
                    f"for it. {where}{used}")
            table = t['fields']
            tail = clip(f"\nFields, from the vendor's table on the {table['title']} page: " + '; '.join(
                f"{r['name']}: {' '.join(r['meaning'].split())[:100]}" for r in table['rows'][:10]), 700) if table else ''
            room = STATEMENT_BYTES - len(head.encode()) - len(tail.encode()) - 40
            if len(variants) == 1:
                declared_text = 'Declaration:\n' + clip_lines(first['outline'], room)
            else:
                share = room // len(variants) - 40
                declared_text = (f"Declarations ({len(variants)} differ at this tag, each with its header):\n"
                                 + '\n'.join(f"[{v['path']}]\n" + clip_lines(v['outline'], share) for v in variants))
            statement = clip(head + declared_text + tail, STATEMENT_BYTES)
            boundary = clip(
                f"Read by machine from the headers of asc-devkit {types['tag']}: the top-level declaration"
                f"{'s' if len(variants) > 1 else ''} a kernel reaches through {t['include'] or 'no umbrella header'}"
                f"{' in the ' + arch + ' implementation directory' if arch else ''}. The vendor documents no page for {name}"
                + (f"; the field meanings are the vendor's table on the {table['title']} page" if table else '')
                + ". Preprocessor conditions inside a declaration are kept as written: which branch a kernel compiles "
                "depends on its target. Found by: " + ', '.join(t['why']) + '.', BOUNDARY_BYTES)
            window = lineage['windows'].get(name)
            applies = [{'dimension': 'cann', 'comparator': {
                'kind': 'version-range', 'since': window['since'] if window else types['tag'][1:],
                'before': window['before'] if window else None}}]
            if arch:
                applies.append({'dimension': 'architecture', 'comparator': {'kind': 'is', 'value': arch}})
            entry = {
                'anchors': [],
                'applies_to': applies,
                'body': None,
                'boundary': boundary,
                'claim': {'kind': 'capability', 'reference': 'authority'},
                'id': eid,
                'key': {'subject': clip(name, 120),
                        'attribute': clip(f"declaration: {t['kind']} {name}" + (f" on {arch}" if arch else ''), 120)},
                'lineage': None,
                'provenance': clip(f"asc-devkit {types['tag']} {first['path']}:{first['line']} sha256:{first['sha256'][:16]}; "
                                   "a top-level declaration read by machine from the tag's include/ and impl/", 480),
                'stages': [],
                'statement': statement,
                'symptoms': [],
                'tier': 'platform',
                'topics': [family(first['path'])],
            }
            lines = [f"# {name}", '']
            for v in variants:
                lines += [f"## 声明：`{v['path']}` 第 {v['line']} 行", f"```\n{v['raw']}\n```", '']
            if table:
                lines += [f"## 字段（{table['title']} 页面上的表）", '| 字段 | 含义 |', '|---|---|']
                lines += ['| ' + ' | '.join(c.replace('|', '\\|') for c in (r['name'], ' '.join(r['meaning'].split()))) + ' |'
                          for r in table['rows']]
                lines.append('')
            if t['used_by']:
                lines += ['## 在原型或参数表里用到它的接口', ', '.join(t['used_by']), '']
            lines += ['## 来源', f"asc-devkit {types['tag']}: " + '; '.join(
                          f"{v['path']} line {v['line']} (sha256 {v['sha256'][:16]})" for v in variants) + '.',
                      'Huawei source, redistributed under the CANN Open Software License Agreement Version 2.0 (LICENSE beside this pack).']
            json.dump(entry, open(f"{OUT}/entries/{eid}.json", 'w'), ensure_ascii=False, indent=1)
            open(f"{OUT}/bodies/{eid}", 'w').write('\n'.join(lines))
            stats['entries'] += 1
            stats['header_types'] += 1
    stats['acl_host'] = 0
    enums = {e['name']: e for e in host['entries'] if e['kind'] == 'enum'}
    for e in host['entries']:
        name, kind = e['name'], e['kind']
        eid = ('api-acl-' + slug(name))[:120].strip('-')
        while eid in ids:
            eid = eid[:110] + '-' + hashlib.sha256(name.encode()).hexdigest()[:6]
        ids.add(eid)
        used_by = [f['name'] for f in host['entries']
                   if f['kind'] == 'function' and f is not e and re.search(r'\b' + re.escape(name) + r'\b', f['declaration'])]
        head = (f"{name}: {'an ACL runtime call made from host code' if kind == 'function' else 'an ACL runtime ' + kind}"
                f", not an Ascend C kernel API. Include: {e['include']}. ")
        if kind == 'function':
            params = '; '.join(f"{p['name']} ({p['direction']}): {p['meaning']}" for p in e['params'])
            # A parameter whose type is an enumeration read here is shown with its values, so the one
            # lookup answers which value to pass.
            values = ''.join(
                f" Values of {enum} (current ones): " + '; '.join(
                    f"{v['name']} = {v['value']}: {v['meaning']}" for v in enums[enum]['values'] if not v['deprecated']) + '.'
                for enum in enums if re.search(r'\b' + re.escape(enum) + r'\b', e['declaration']))
            returns = '; '.join(r.rstrip('.') for r in e['returns'])
            brief = e['brief'].rstrip('.')
            statement = (head + f"Prototype: {e['declaration']} Parameters: {params}. Returns: {returns}."
                         + (f" Description: {brief}." if brief else '') + values)
        elif kind == 'enum':
            statement = (head + f"Declaration: {e['declaration']} Values: " + '; '.join(
                f"{v['name']} = {v['value']}: {v['meaning']}" + (' (deprecated)' if v['deprecated'] else '') for v in e['values'])
                + '.' + (f" Used by: {', '.join(used_by)}." if used_by else ''))
        else:
            statement = head + f"Declaration: {e['declaration']}" + (f" Used by: {', '.join(used_by)}." if used_by else '')
        header_hash = host['headers'][e['header']]
        entry = {
            'anchors': [],
            'applies_to': [{'dimension': 'cann', 'comparator': {'kind': 'version-range', 'since': host['cann'], 'before': None}}],
            'body': None,
            'boundary': clip(
                f"Read by machine from the ACL headers of the pinned build image {host['image']} (CANN {host['cann']}): "
                f"{e['header']} line {e['line']}, sha256 {header_hash[:16]}. Other CANN releases were not read, so the window "
                "starts at this one. The ACL runtime is the host side of a kernel; device code cannot call it.", BOUNDARY_BYTES),
            'claim': {'kind': 'capability', 'reference': 'authority'},
            'id': eid,
            'key': {'subject': clip(name, 120), 'attribute': clip(f"reference: ACL runtime {kind}", 120)},
            'lineage': None,
            'provenance': clip(f"CANN {host['cann']} in image {host['image']}: include/acl/{e['header']}:{e['line']} "
                               f"sha256:{header_hash[:16]}; read by machine from the image's own headers", 480),
            'stages': [],
            'statement': clip(statement, STATEMENT_BYTES),
            'symptoms': [],
            'tier': 'platform',
            'topics': ['api.acl'],
        }
        lines = [f"# {name}", '', f"## 声明：`include/acl/{e['header']}` 第 {e['line']} 行", f"```\n{e['declaration']}\n```", '']
        if e.get('brief'):
            lines += ['## 功能说明', e['brief'], '']
        if e.get('params'):
            lines += ['## 参数说明', '| 参数 | 输入/输出 | 含义 |', '|---|---|---|']
            lines += [f"| {p['name']} | {p['direction']} | {p['meaning']} |" for p in e['params']] + ['']
        if e.get('returns'):
            lines += ['## 返回值说明'] + e['returns'] + ['']
        if e.get('values'):
            lines += ['## 取值', '| 名称 | 值 | 含义 |', '|---|---|---|']
            lines += [f"| {v['name']} | {v['value']} | {v['meaning']}{' (deprecated)' if v['deprecated'] else ''} |" for v in e['values']] + ['']
        lines += ['## 来源', f"CANN {host['cann']} in the pinned build image {host['image']}, include/acl/{e['header']} (sha256 {header_hash}).",
                  'Huawei source, redistributed under the CANN Open Software License Agreement Version 2.0 (LICENSE beside this pack).']
        json.dump(entry, open(f"{OUT}/entries/{eid}.json", 'w'), ensure_ascii=False, indent=1)
        open(f"{OUT}/bodies/{eid}", 'w').write('\n'.join(lines))
        stats['entries'] += 1
        stats['acl_host'] += 1
    platform = json.load(open(PLATFORM))
    stats['platform'] = platform_entries(platform, ids)
    pack = {
        'schema_version': 1,
        'pack': PACK,
        'version': lineage['doc_tag'].lstrip('v'),
        'provenance': {
            'author': 'the Cairn builder, extracting vendor documentation and headers by machine',
            'upstream': f"gitcode.com/cann/asc-devkit tag {lineage['doc_tag']} docs and include/, impl/ at {len(lineage['tags'])} tags for per-API CANN windows; "
                        f"ACL host headers and platform files from the pinned build image {host['image']} (CANN {host['cann']})",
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
