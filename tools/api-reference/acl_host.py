#!/usr/bin/env python3
"""Reference entries for the host runtime (ACL) calls a kernel's host code makes, read from the
pinned build image's own headers.

The API reference is asc-devkit, the device side. A kernel's host entry point also calls the ACL
runtime: it launches on an aclrtStream, and it may read the device's properties (aclrtGetDevice,
aclrtGetDeviceInfo and the aclrtDevAttr values such as ACL_DEV_ATTR_VECTOR_CORE_NUM) to choose its
launch parameters. Explorers looked these up four times on 2026-09-15 and got nothing. The headers
are not in asc-devkit; they come from the CANN package inside the pinned image, so the image digest
and each header's sha256 are recorded, and the CANN window starts at the image's version: other
releases were not read.

usage: acl_host.py HEADER_DIR IMAGE_DIGEST CANN_VERSION OUT.json NAME...
"""
import hashlib, json, os, re, sys

HEADER_DIR, IMAGE, CANN, OUT, *NAMES = sys.argv[1:]
UMBRELLA = 'acl.h'


def read(name):
    return open(os.path.join(HEADER_DIR, name), encoding='utf-8', errors='replace').read()


headers = sorted(f for f in os.listdir(HEADER_DIR) if f.endswith('.h'))
texts = {f: read(f) for f in headers}

# What acl/acl.h reaches, following the directory's own quoted includes.
reached, stack = set(), [UMBRELLA]
while stack:
    name = stack.pop()
    if name in reached or name not in texts:
        continue
    reached.add(name)
    # An include may name a path under the include root (acl/acl_base_rt.h); the headers here are one
    # directory, so it resolves by file name.
    stack.extend(os.path.basename(included) for included in
                 re.findall(r'^\s*#\s*include\s+[<"]([^">]+)[">]', texts[name], re.M))


def doc_before(text, at):
    """The /** ... */ block that ends just before offset `at`, if only whitespace lies between."""
    end = text.rfind('*/', 0, at)
    if end < 0 or text[end + 2:at].strip():
        return ''
    start = text.rfind('/**', 0, end)
    return text[start:end + 2] if start >= 0 else ''


def parse_doc(block):
    lines = [re.sub(r'^\s*\*\s?', '', line).strip() for line in block.strip('/*').splitlines()]
    brief, params, returns = '', [], []
    for line in lines:
        if line.startswith('@brief'):
            brief = line[len('@brief'):].strip()
        elif line.startswith('@param'):
            rest = line[len('@param'):].strip()
            # Two spellings: "@param name [OUT] meaning" and "@param [in] name meaning".
            m = re.match(r'\[(\w+)\]\s+(\w+)\s*(.*)', rest) or None
            if m:
                direction, name, meaning = m.group(1), m.group(2), m.group(3)
            else:
                m = re.match(r'(\w+)\s*(?:\[(\w+)\])?\s*(.*)', rest)
                name, direction, meaning = m.group(1), m.group(2) or '', m.group(3)
            params.append({'name': name, 'direction': direction.lower(), 'meaning': meaning.strip()})
        elif line.startswith('@retval'):
            returns.append(line[len('@retval'):].strip())
    return brief, params, returns


def line_of(text, at):
    return text.count('\n', 0, at) + 1


found, missing = [], []
for name in NAMES:
    hit = None
    for header in headers:
        text = texts[header]
        function = re.search(r'ACL_FUNC_VISIBILITY\s+([\w\s\*]+?)\b' + re.escape(name) + r'\s*\(([^;]*?)\)\s*;', text)
        if function:
            brief, params, returns = parse_doc(doc_before(text, function.start()))
            declaration = ' '.join(text[function.start():function.end()].replace('ACL_FUNC_VISIBILITY', '').split())
            hit = {'kind': 'function', 'declaration': declaration, 'brief': brief, 'params': params,
                   'returns': returns, 'at': function.start()}
        # The body is the one between the typedef nearest before `} NAME;` and that brace: a lazy match
        # from the first `typedef enum` in the file would swallow every enum in between.
        enum_body, enum_start = None, None
        close = re.search(r'\}\s*' + re.escape(name) + r'\s*;', text)
        if close:
            openers = list(re.finditer(r'typedef\s+enum\s*\w*\s*\{', text[:close.start()]))
            if openers and '}' not in text[openers[-1].end():close.start()]:
                enum_body, enum_start = text[openers[-1].end():close.start()], openers[-1].start()
        if not hit and enum_body is not None:
            values = []
            for m in re.finditer(r'\b(ACL_\w+)\s*(?:ACL_DEPRECATED_MESSAGE\("([^"]*)"\))?\s*=\s*([0-9A-Fa-fxX]+)[uU]?\s*,?[ \t]*(?://[ \t]*([^\n]*))?', enum_body):
                meaning = (m.group(4) or '').strip()
                values.append({'name': m.group(1), 'value': m.group(3), 'meaning': meaning,
                               'deprecated': m.group(2) or (meaning if meaning.startswith('DEPRECATED') else None)})
            hit = {'kind': 'enum', 'declaration': f'typedef enum {{ ... }} {name};', 'values': values,
                   'brief': '', 'at': enum_start}
        alias = re.search(r'typedef\s+([^;{}()]*?)\b' + re.escape(name) + r'\s*;', text)
        if not hit and alias:
            hit = {'kind': 'typedef', 'declaration': ' '.join(alias.group(0).split()), 'brief': '', 'at': alias.start()}
        if hit:
            hit.update({'name': name, 'header': header, 'line': line_of(text, hit.pop('at')),
                        'include': 'acl/acl.h' if header in reached else f'acl/{header}'})
            break
    (found if hit else missing).append(hit or name)

json.dump({'image': IMAGE, 'cann': CANN,
           'headers': {h: hashlib.sha256(texts[h].encode()).hexdigest() for h in headers},
           'reached_from_acl_h': sorted(reached), 'entries': found, 'missing': missing},
          open(OUT, 'w'), ensure_ascii=False, indent=1)
print(json.dumps({'entries': [(e['name'], e['kind'], e['header'], e['line']) for e in found], 'missing': missing}))
