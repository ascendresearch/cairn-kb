#!/usr/bin/env python3
"""Extracts Ascend C API reference records from asc-devkit documentation pages at one tag.

Deterministic cleaning only. Every page yields one record; a page that does not clean says which
sections it lacks, so the pages handed to the runtime model are chosen by what is missing rather
than by a guess. Code inside fences is kept verbatim (entities unescaped); tags are stripped only
outside fences, because `template <typename T>` is code, not markup.

usage: extract.py REPO TAG OUT.jsonl
"""
import hashlib, html, json, re, subprocess, sys
from html.parser import HTMLParser

REPO, TAG, OUT = sys.argv[1], sys.argv[2], sys.argv[3]

DOC_ROOTS = ['docs/api/context', 'docs/api', 'docs/zh/api']
SECTION = {
    '产品支持情况': 'products', '功能说明': 'description', '函数原型': 'prototype',
    '参数说明': 'parameters', '约束说明': 'constraints', '返回值说明': 'returns',
    '调用示例': 'example', '注意事项': 'constraints', '模板参数': 'template',
}


def git(*args):
    return subprocess.run(['git', '-C', REPO, *args], capture_output=True, check=True).stdout


def pages():
    # NUL-separated, because git quotes a path holding non-ASCII bytes and a quoted path no longer
    # ends in `.md`: that silently dropped 304 of 2,181 pages at v9.1.0-beta.1 (the basic DataCopy,
    # TQue and TPipe pages among them, whose file names are Chinese).
    listing = [p for p in git('ls-tree', '-r', '-z', '--name-only', TAG, 'docs').decode().split('\0') if p]
    root = next(r for r in DOC_ROOTS if any(p.startswith(r + '/') for p in listing))
    return [p for p in listing if p.startswith(root + '/') and p.endswith('.md')
            and not p.endswith('README.md')]


class Table(HTMLParser):
    """Reads one HTML table into rows of cell text."""
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == 'tr':
            self.row = []
        elif tag in ('td', 'th'):
            self.cell = []
        elif tag == 'br' and self.cell is not None:
            self.cell.append('\n')

    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.row is not None and self.cell is not None:
            self.row.append(clean_inline(''.join(self.cell)))
            self.cell = None
        elif tag == 'tr' and self.row is not None:
            self.rows.append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


def clean_inline(text):
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\n\s*\n+', '\n', text)
    return text.strip()


def unescape_md(text):
    return re.sub(r'\\([\\`*_{}\[\]()#+\-.!<>|])', r'\1', text)


FENCE = re.compile(r'^([ \t]*)```[^\n]*\n(.*?)^[ \t]*```[ \t]*$', re.S | re.M)


def split_fences(text):
    """Yields (is_code, chunk) in order.

    A fence may be indented, because the vendor's pages put each overload inside the list item that
    names its data path; the code is dedented by its fence's own indentation.
    """
    position = 0
    for match in FENCE.finditer(text):
        yield False, text[position:match.start()]
        indent = len(match.group(1).expandtabs())
        code = '\n'.join(line[indent:] if line[:indent].strip() == '' else line.lstrip()
                         for line in match.group(2).splitlines())
        yield True, code
        position = match.end()
    yield False, text[position:]


def prose(text):
    """Markdown prose with tags stripped, tables removed, links reduced to their text."""
    out = []
    for is_code, chunk in split_fences(text):
        if is_code:
            continue
        chunk = re.sub(r'<table.*?</table>', ' ', chunk, flags=re.S)
        chunk = re.sub(r'<[^>]+>', '', chunk)
        chunk = re.sub(r'^\|.*\|\s*$', '', chunk, flags=re.M)
        chunk = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', chunk)
        chunk = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', chunk)
        chunk = unescape_md(html.unescape(chunk))
        out.append(chunk)
    return clean_inline('\n'.join(out))


def fences(text):
    return [html.unescape(chunk).rstrip() for is_code, chunk in split_fences(text) if is_code]


def declarations_in(fence):
    """The individual declarations one prototype fence holds.

    A fence may list many overloads, one after another and each after its comment line:
    asc_float2half's holds 24. A declaration ends at a line ending in `)`, `;` or `{`, or at a type
    declaration's end; a fence that yields none is kept whole when it declares a type or macro.
    """
    found, current = [], []
    for line in fence.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith('//'):
            continue
        current.append(line)
        if re.search(r'(\)|;|\{)\s*(const)?\s*;?\s*$', stripped) and '(' in ' '.join(current):
            found.append('\n'.join(current))
            current = []
    if current and '(' in ' '.join(current):
        found.append('\n'.join(current))
    if not found and re.search(r'\b(class|struct|enum|using|#define)\b', fence):
        found.append(fence)
    return found


def tables(text):
    """Every table in a section with the caption that precedes it: HTML tables and pipe tables."""
    found = []
    for is_code, chunk in split_fences(text):
        if is_code:
            continue
        for match in re.finditer(r'(\*\*表\s*\d+\*\*\s*([^\n]*))?\s*(?:<a name="[^"]*"></a>\s*)?(<table.*?</table>)', chunk, flags=re.S):
            parser = Table()
            parser.feed(match.group(3))
            found.append({'caption': prose(match.group(2) or ''), 'rows': [r for r in parser.rows if r]})
        for block in re.findall(r'((?:^\|.*\|\s*\n)+)', chunk, flags=re.M):
            rows = [[prose(c) for c in line.strip().strip('|').split('|')] for line in block.strip().splitlines()]
            rows = [r for r in rows if not all(re.fullmatch(r':?-+:?', c.strip()) for c in r)]
            found.append({'caption': '', 'rows': rows})
    return found


NAME_COLUMNS = ('参数', '成员', '接口', '名称')
# A type's page heads its table by what the type holds: TPosition's columns are 枚举值 and 具体含义.
TYPE_NAME_COLUMNS = NAME_COLUMNS + ('枚举', '字段')


def parameters(table_list, names=NAME_COLUMNS):
    """Rows of every parameter table: name, direction when stated, meaning."""
    out = []
    for table in table_list:
        if not table['rows']:
            continue
        header = table['rows'][0]
        # The vendor heads the name column 参数名称, 参数, 成员, 接口 or 名称, and the meaning column
        # 含义, 说明, 描述 or 功能; GetSumMaxMinTmpSize uses 接口 and 功能.
        if not any(any(n in cell for n in names) for cell in header):
            continue
        name_col = next(i for i, c in enumerate(header) if any(n in c for n in names))
        dir_col = next((i for i, c in enumerate(header) if '输入' in c and '输出' in c), None)
        meaning_col = next((i for i, c in enumerate(header)
                            if i != name_col and any(m in c for m in ('含义', '说明', '描述', '功能'))), len(header) - 1)
        for row in table['rows'][1:]:
            if len(row) <= max(name_col, meaning_col):
                continue
            out.append({
                'table': table['caption'],
                'name': row[name_col],
                'direction': row[dir_col] if dir_col is not None and dir_col < len(row) else None,
                'meaning': row[meaning_col],
            })
    return out


def declared_names(prototypes):
    """The names a page's declarations define: the function before the first parenthesis, or the
    class or struct a type declaration opens."""
    names = []
    for proto in prototypes:
        typed = re.search(r'\b(?:class|struct)\s+([A-Za-z_]\w*)', proto)
        called = re.search(r'([A-Za-z_]\w*)\s*\(', proto)
        if typed:
            names.append(typed.group(1))
        elif called:
            names.append(called.group(1))
    return names


def api_of(title, prototypes):
    """The identifier a page is the reference for, or None when it is not one API's reference.

    Most titles are the API's own name, perhaps with an ASCII qualifier such as (ISASI), and keep the
    name they always had. A title written in Chinese carries the identifier with a full-width
    qualifier or a suffix (Adds（灵活标量位置）, Acosh接口, TQue简介, TPipe构造函数, Matmul模板参数), or names only the
    operation (基础数据搬运): then the identifier is the one the page's own declarations define. A
    lookup is by the name the headers spell, so a Chinese title is never a subject.
    """
    name = re.sub(r'\s*\((ISASI|[^)]*)\)$', '', title).strip()
    if name.isascii():
        return name
    names = declared_names(prototypes)
    lead = re.match(r'[A-Za-z_][A-Za-z0-9_]*', re.sub(r'\s*（[^）]*）$', '', name))
    if lead and (lead.group(0) in names or name[lead.end():] in ('简介', '接口', '构造函数', '模板参数')):
        return lead.group(0)
    if names:
        counts = {n: names.count(n) for n in names}
        return max(names, key=lambda n: counts[n])
    return None


def type_declaration(title, raw):
    """(name, fence) when a page with no prototype section declares, in a fence, the type its title
    names; else None.

    TPosition's page is a sentence, an enum in a fence and a table of its values, under no section
    heading at all; UnaryRepeatParams' is the same with a struct. Such a page is its type's reference,
    and skipping it as an overview sent an explorer to the headers for TPosition's values.
    """
    name = re.sub(r'\s*\((ISASI|[^)]*)\)$', '', title).strip()
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name):
        return None
    declares = re.compile(rf'\b(?:class|struct|union|enum(?:\s+class)?)\s+(?:__\w+__\s+)?{name}\b(?!\s*;)'
                          rf'|#\s*define\s+{name}\b|\busing\s+{name}\s*=|\btypedef\b[^;]*\b{name}\s*;')
    return next(((name, fence) for fence in fences(raw) if declares.search(fence)), None)


def type_record(rec, raw, name, fence):
    """A type's page: the fence is its declaration, the prose before the fence its description when no
    section says otherwise, and a table of the type's values or fields its parameters."""
    body = raw.split('\n', 1)[1] if '\n' in raw else ''
    intro = re.sub(r'^#+\s.*$', '', body.split('```', 1)[0], flags=re.M)
    rec['kind'] = 'type'
    rec['api'] = name
    rec['prototypes'] = [fence]
    rec['description'] = rec['description'] or prose(intro)
    rec['parameters'] = parameters(tables(body), TYPE_NAME_COLUMNS)
    rec['parameter_tables'] = len(tables(body))
    rec['missing'] = [] if rec['description'] else ['description']
    rec['status'] = 'clean' if rec['description'] else 'incomplete'
    return rec


def section_text(body):
    """One section the API shape has no name for, as text: its prose, its tables, then its code.

    Its tables are the content on a page like the alignment table, and its fences are the content on
    a page of worked examples, so neither is dropped the way prose cleaning drops them elsewhere.
    """
    parts = [prose(body)]
    for table in tables(body):
        rows = '; '.join(' | '.join(cell for cell in row) for row in table['rows'])
        parts.append((f"{table['caption']}: " if table['caption'] else '') + rows)
    parts += fences(body)
    return '\n'.join(part for part in parts if part and part.strip())


def record(path):
    raw = git('show', f'{TAG}:{path}').decode('utf-8', errors='replace')
    lines = raw.splitlines()
    title_line = next((l for l in lines if l.startswith('# ')), '# ')
    title = unescape_md(re.sub(r'<a name="[^"]*"></a>', '', title_line[2:])).strip()
    topic = re.search(r'ZH-CN_TOPIC_\d+', title_line)
    sections, current = {}, None
    # Sections the API shape has no name for. A page of general material (the alignment table, the
    # address-overlap rule, the pipeline types, the built-in types) has nothing but these, and the
    # API pages refer to them by heading, so a page whose headings are all unnamed used to be read
    # as an empty overview and dropped whole.
    general, unnamed = [], None
    for line in lines:
        heading = re.match(r'^##\s+([^<#]+)', line)
        if heading and not line.startswith('###'):
            named = heading.group(1).strip()
            current = SECTION.get(named)
            unnamed = None if current else named
            if current and current not in sections:
                sections[current] = []
            if unnamed:
                general.append((unnamed, []))
            continue
        if current:
            sections[current].append(line)
        elif unnamed:
            general[-1][1].append(line)
    text = {name: '\n'.join(body) for name, body in sections.items()}
    # A class is documented by its template parameters (TQue简介 declares
    # `template <TPosition pos, int32_t depth, auto mask = 0> class TQue`), not by a function
    # prototype; that declaration is its prototype when the page has no function prototype.
    from_template = 'prototype' not in text and re.search(r'\b(class|struct)\b', text.get('template', ''))
    if from_template:
        text['prototype'] = text['template']
    proto = text.get('prototype', '')
    product_rows = [r for t in tables(text.get('products', '')) for r in t['rows'][1:]]
    rec = {
        'tag': TAG,
        'page': path,
        'page_sha256': hashlib.sha256(raw.encode()).hexdigest(),
        'topic_anchor': topic.group(0) if topic else None,
        'title': title,
        'api': None,
        'description': prose(text.get('description', '')),
        'prototypes': [d for f in fences(proto) for d in declarations_in(f)],
        'prototype_notes': prose(proto),
        # A class page describes its template parameters in the same section that declares it, and
        # has no 参数说明 of its own: TQue's pos, depth and mask are its parameters.
        'parameters': parameters(tables(text.get('parameters') or (text['template'] if from_template else ''))),
        'parameter_tables': len(tables(text.get('parameters') or (text['template'] if from_template else ''))),
        'constraints': prose(text.get('constraints', '')),
        'returns': prose(text.get('returns', '')),
        'example': (fences(text.get('example', '')) or [None])[0],
        'products': [r[0] for r in product_rows if len(r) > 1 and '√' in r[1]],
        'sections': [{'heading': heading, 'text': section_text(body), 'bytes': len(body.encode())}
                     for heading, body in ((h, '\n'.join(b)) for h, b in general)],
        'bytes': len(raw.encode()),
    }
    if 'prototype' not in text:
        declared = type_declaration(title, raw)
        if declared:
            return type_record(rec, raw, *declared)
        rec['api'] = re.sub(r'\s*\((ISASI|[^)]*)\)$', '', title).strip()
        rec['missing'] = []
        rec['status'] = 'overview'
        return rec
    rec['api'] = api_of(title, rec['prototypes'])
    if rec['api'] is None:
        # A page with a prototype section but no identifier in its title or its declarations is a
        # guide, not one API's reference; it is counted and named, not keyed by its title.
        rec['api'] = title
        rec['missing'] = []
        rec['status'] = 'guide'
        return rec
    missing = [name for name in ('prototypes', 'description') if not rec[name]]
    if 'parameters' in text and not rec['parameters'] and rec['parameter_tables'] == 0 and '无' not in prose(text['parameters'])[:20]:
        missing.append('parameters')
    rec['missing'] = missing
    rec['status'] = 'clean' if not missing else 'incomplete'
    return rec


def main():
    listed = pages()
    with open(OUT, 'w') as out:
        stats = {'pages': 0, 'clean': 0, 'incomplete': 0, 'overview': 0, 'guide': 0, 'types': 0, 'missing': {}}
        for path in listed:
            rec = record(path)
            out.write(json.dumps(rec, ensure_ascii=False) + '\n')
            stats['pages'] += 1
            stats[rec['status']] += 1
            stats['types'] += rec.get('kind') == 'type'
            for m in rec['missing']:
                stats['missing'][m] = stats['missing'].get(m, 0) + 1
    print(json.dumps(stats, ensure_ascii=False))


main()
