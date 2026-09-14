#!/usr/bin/env python3
"""The declarations of the types API reference pages use, read from the same tag's headers.

A prototype names types its page does not document: DataCopyPad takes a DataCopyExtParams, Select a
SELMODE, a kernel's entry takes GM_ADDR, and KERNEL_TASK_TYPE_DEFAULT takes a KernelMetaType value.
Without their declarations an explorer greps the installed headers for fields, their order and
enumerators: every one of the 8 evidence experiments of one live run and the 12 of another did.

Only what a kernel sees is recorded: a top-level declaration (inside namespaces, not a member of a
class) in a header the umbrellas reach. A host-side header declares `using half = double` for tiling
code and an int32_t TPosition for matmul tiling; neither is what a kernel compiles against, and a name
whose only declarations are such is skipped and listed rather than described wrongly.

Which types: every identifier in a documented page's prototypes that is not one of the page's own
template parameters or a member reached through a type's `::`, every type a parameter table names, and
for an enumerator a parameter table names (KERNEL_TYPE_AIV_ONLY) the one enumeration that declares it;
less every name that has a page of its own, whose entry is that page. Declarations that differ between
architecture directories (impl/.../dav_3510/) become one entry per architecture; others that differ are
all shown, each with its header.

usage: types.py REPO TAG RECORDS.jsonl UMBRELLAS.json OUT.json
"""
import bisect, collections, hashlib, io, json, re, subprocess, sys, tarfile
from decl import strip_comments, mask_preprocessor, matching_brace, outline

REPO, TAG, RECORDS, UMBRELLAS, OUT = sys.argv[1:6]
IDENT = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
TYPE_OPEN = re.compile(
    r'(?:^|(?<=[;{}]))[ \t\n]*((?:template\s*<[^;{}]*?>\s*)?(struct|class|union|enum\s+class|enum\s+struct|enum)\s+'
    r'(?:__\w+__\s+|\[\[[^\]]*\]\]\s*)*([A-Za-z_]\w*)\s*(?:final\s*)?(?::[^;{}()]*)?\{)', re.M)
ALIAS = re.compile(r'(?:^|(?<=[;{}]))[ \t\n]*((?:template\s*<[^;{}]*?>\s*)?using\s+([A-Za-z_]\w*)\s*=[^;]*;)', re.M)
TYPEDEF = re.compile(r'(?:^|(?<=[;{}]))[ \t\n]*(typedef\b[^;{}]*?\b([A-Za-z_]\w*)\s*(?:\[[^\]]*\]\s*)?;)', re.M)
DEFINE = re.compile(r'^[ \t]*#[ \t]*define[ \t]+([A-Za-z_]\w*)(?:\\\n|[^\n])*', re.M)
NAMESPACE = re.compile(r'\bnamespace\s+([A-Za-z_]\w*)')
ARCH_DIR = re.compile(r'/dav_([0-9]{4}|[a-z][0-9]{3})/')
KIND_WORD = {'struct': 'struct', 'class': 'class', 'union': 'union', 'enum class': 'enum class',
             'enum struct': 'enum class', 'enum': 'enum', 'alias': 'alias', 'typedef': 'typedef', 'macro': 'macro'}


def git(*args):
    return subprocess.run(['git', '-C', REPO, *args], capture_output=True, check=True).stdout


def scopes(masked):
    """Offsets after which every enclosing scope is a namespace (True) or not (False)."""
    stack, marks, flags, last = [], [0], [True], 0
    for match in re.finditer(r'[{};]', masked):
        at = match.start()
        if match.group(0) == '{':
            segment = masked[last:at]
            stack.append('ns' if re.search(r'\bnamespace\b[^;{}]*$', segment)
                         or re.search(r'extern\s*"C(?:\+\+)?"\s*$', segment) else 'other')
        elif match.group(0) == '}' and stack:
            stack.pop()
        last = at + 1
        marks.append(at + 1)
        flags.append(all(kind == 'ns' for kind in stack))
    return marks, flags


def at_top_level(scope, offset):
    marks, flags = scope
    return flags[bisect.bisect_right(marks, offset) - 1]


def index_headers(reached):
    """Every top-level type, alias, typedef and macro declaration in include/ and impl/."""
    archive = git('archive', '--format=tar', TAG, 'include', 'impl')
    found, namespaces = collections.defaultdict(list), set()
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar.getmembers():
            if not member.isfile() or not member.name.endswith(('.h', '.hpp')):
                continue
            data = tar.extractfile(member).read()
            path, original = member.name, data.decode('utf-8', errors='replace')
            text = strip_comments(original)
            masked = mask_preprocessor(text)
            scope = scopes(masked)
            namespaces.update(NAMESPACE.findall(masked))
            digest = hashlib.sha256(data).hexdigest()

            def add(name, kind, start, end, extra=None):
                found[name].append(dict({
                    'kind': kind, 'path': path, 'line': text.count('\n', 0, start) + 1,
                    'raw': original[start:end].strip('\n'), 'outline': outline(text[start:end]),
                    'reached': path in reached, 'include': reached.get(path), 'sha256': digest,
                    'arch': ('dav-' + ARCH_DIR.search('/' + path).group(1)) if ARCH_DIR.search('/' + path) else None,
                }, **(extra or {})))

            for match in TYPE_OPEN.finditer(masked):
                start = match.start(1)
                if not at_top_level(scope, start):
                    continue
                close = matching_brace(masked, match.end(1) - 1)
                if close is None:
                    continue
                end = masked.find(';', close)
                end = close + 1 if end < 0 or masked[close + 1:end].strip() else end + 1
                kind = ' '.join(match.group(2).split())
                extra = None
                if kind.startswith('enum'):
                    inner = masked[match.end(1): close]
                    extra = {'enumerators': [m.group(0) for part in inner.split(',')
                                             for m in [IDENT.match(part.strip())] if m]}
                add(match.group(3), kind, start, end, extra)
            for pattern, kind in ((ALIAS, 'alias'), (TYPEDEF, 'typedef')):
                for match in pattern.finditer(masked):
                    if at_top_level(scope, match.start(1)):
                        add(match.group(2), kind, match.start(1), match.end(1))
            for match in DEFINE.finditer(text):
                add(match.group(1), 'macro', match.start(), match.end())
    return found, namespaces


def template_parameters(prototype):
    """The names a prototype's own `template <...>` lists introduce."""
    names = set()
    for match in re.finditer(r'template\s*<', prototype):
        depth, j = 1, match.end()
        while j < len(prototype) and depth:
            depth += {'<': 1, '>': -1}.get(prototype[j], 0)
            j += 1
        inner, parts, depth, current = prototype[match.end(): j - 1], [], 0, ''
        for ch in inner:
            depth += {'<': 1, '(': 1, '>': -1, ')': -1}.get(ch, 0)
            if ch == ',' and depth == 0:
                parts.append(current)
                current = ''
            else:
                current += ch
        parts.append(current)
        for part in parts:
            ids = IDENT.findall(part.split('=')[0])
            if ids:
                names.add(ids[-1])
    return names


def named_in_prototype(prototype, namespaces):
    """Identifiers a prototype uses as names, less its template parameters and a type's members."""
    own = template_parameters(prototype)
    for match in IDENT.finditer(prototype):
        name, before = match.group(0), prototype[:match.start()].rstrip()
        if before.endswith('::'):
            qualifier = IDENT.findall(before[:-2].rstrip()[-80:])
            if not qualifier or qualifier[-1] not in namespaces:
                continue
        elif before.endswith('.') or before.endswith('->'):
            continue
        if name not in own:
            yield name


def main():
    reached = json.load(open(UMBRELLAS))['reached']
    found, namespaces = index_headers(reached)
    records = [json.loads(line) for line in open(RECORDS)]
    documented = [r for r in records if r['status'] not in ('overview', 'guide')]
    has_page = {r['api'] for r in documented}

    def seen_by_kernel(name):
        return [d for d in found.get(name, []) if d['reached']]

    enum_of = collections.defaultdict(set)
    for name, decls in found.items():
        for d in decls:
            if d['reached'] and d['kind'].startswith('enum'):
                for enumerator in d.get('enumerators', []):
                    enum_of[enumerator].add(name)

    wanted, why, used_by = set(), collections.defaultdict(set), collections.defaultdict(collections.Counter)
    for rec in documented:
        for proto in rec['prototypes']:
            for name in named_in_prototype(proto, namespaces):
                if name in found and len(name) > 1:
                    wanted.add(name)
                    why[name].add('prototype')
                    used_by[name][rec['api']] += 1
        for param in rec['parameters']:
            for name in IDENT.findall(f"{param['name']} {param['meaning']}"):
                if len(name) > 2 and seen_by_kernel(name) and seen_by_kernel(name)[0]['kind'] != 'macro':
                    wanted.add(name)
                    why[name].add('parameter table')
                    used_by[name][rec['api']] += 1
                elif len(enum_of.get(name, ())) == 1:
                    enum = next(iter(enum_of[name]))
                    wanted.add(enum)
                    why[enum].add(f'enumerator {name} in a parameter table')
                    used_by[enum][rec['api']] += 1

    fields = {}
    for rec in documented:
        for param in rec['parameters']:
            m = re.match(r'([A-Za-z_]\w*)\s*(结构体|枚举|类)', param['table'] or '')
            if m:
                table = fields.setdefault(m.group(1), {'page': rec['page'], 'title': rec['title'], 'rows': []})
                if table['page'] == rec['page']:
                    table['rows'].append({'name': param['name'], 'meaning': param['meaning']})

    out, skipped = {}, {'own_page': [], 'not_seen_by_a_kernel': [], 'macro_without_type': []}
    for name in sorted(wanted):
        if name in has_page:
            skipped['own_page'].append(name)
            continue
        decls = seen_by_kernel(name)
        if not decls:
            skipped['not_seen_by_a_kernel'].append(name)
            continue
        distinct = {}
        for d in decls:
            distinct.setdefault(d['outline'], d)
        variants = list(distinct.values())
        if len(variants) > 1 and all(v['arch'] for v in variants) and len({v['arch'] for v in variants}) == len(variants):
            groups = [{'arch': v['arch'], 'variants': [v]} for v in sorted(variants, key=lambda v: v['arch'])]
        else:
            groups = [{'arch': None, 'variants': sorted(variants, key=lambda v: (v['arch'] or '', v['path']))}]
        out[name] = {
            'kind': KIND_WORD[variants[0]['kind']],
            'groups': [{'arch': g['arch'], 'variants': [{k: v[k] for k in ('kind', 'path', 'line', 'raw', 'outline', 'include', 'sha256', 'arch')}
                                                        for v in g['variants']]} for g in groups],
            'include': next((v['include'] for v in variants if v['include']), None),
            'why': sorted(why[name]),
            'used_by': [api for api, _ in sorted(used_by[name].items(), key=lambda kv: (-kv[1], kv[0]))],
            'fields': fields.get(name),
        }
    pages = {}
    for rec in documented:
        if rec.get('kind') == 'type':
            decls = seen_by_kernel(rec['api'])
            pages[rec['api']] = ({'path': decls[0]['path'], 'line': decls[0]['line'], 'include': decls[0]['include']}
                                 if decls else None)
    json.dump({'tag': TAG, 'types': out, 'pages': pages, 'skipped': skipped}, open(OUT, 'w'), ensure_ascii=False, indent=1)
    kinds = collections.Counter(t['kind'] for t in out.values())
    print(json.dumps({'types': len(out), 'kinds': kinds, 'per_architecture': sum(len(t['groups']) > 1 for t in out.values()),
                      'several_declarations': sum(len(t['groups']) == 1 and len(t['groups'][0]['variants']) > 1 for t in out.values()),
                      'with_vendor_fields': sum(bool(t['fields']) for t in out.values()),
                      'type_pages': len(pages), 'type_pages_unseen': sorted(k for k, v in pages.items() if not v)}))
    print('skipped:', {k: (len(v), v[:25]) for k, v in skipped.items()})


main()
