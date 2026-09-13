#!/usr/bin/env python3
"""Records every public Ascend C declaration at every asc-devkit tag, from the headers themselves.

For each tag: `include/` is exported once (not `impl/`, which is implementation), and every
declared function, class, struct, enum and macro is recorded by name with its normalised
declaration text and the header that declares it, and every header's sha256 is recorded so an
installed toolchain can be matched to a tag by content rather than by name. Tags whose names are
not versions (the `.pre` snapshots) are skipped and listed.

usage: headers.py REPO OUT.json
"""
import hashlib, io, json, re, subprocess, sys, tarfile

REPO, OUT = sys.argv[1], sys.argv[2]
VERSION = re.compile(r'^v(\d+(?:\.\d+)*)(?:-([0-9A-Za-z.-]+))?$')

NAME_OPEN = re.compile(r'\b((?:[A-Za-z_]\w*\s*::\s*)*)([A-Za-z_]\w*)\s*\(')
NOT_A_DECLARATION = re.compile(r'(?:\breturn|\bif|\bwhile|\bfor|\bswitch|\bcase|\bnew|\bdelete|\bthrow|'
                               r'\bsizeof|\belse|\bdo|\bgoto|->|\.|=|,|\(|\[|!|\?|:|&&|\|\||[-+/%^~])\s*$')
KEYWORDS = {'if', 'for', 'while', 'switch', 'return', 'sizeof', 'static_assert', 'decltype',
            'alignof', 'alignas', 'defined', 'catch', 'noexcept', 'typeid', 'operator'}
TYPE = re.compile(r'^\s*(?:template\s*<[^>]*>\s*)?(class|struct|enum class|enum|union)\s+(?:__\w+__\s+)?([A-Za-z_]\w*)\b(?!\s*;)', re.M)
MACRO = re.compile(r'^\s*#define\s+([A-Za-z_]\w*)', re.M)
ALIAS = re.compile(r'^\s*(?:template\s*<[^>]*>\s*)?using\s+([A-Za-z_]\w*)\s*=', re.M)


def git(*args):
    return subprocess.run(['git', '-C', REPO, *args], capture_output=True, check=True).stdout


def normalise(text):
    text = re.sub(r'//[^\n]*', '', text)
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    return re.sub(r'\s+', ' ', text).strip()


def declarations(code):
    """Every declaration or definition of a named function in one file: (name, text).

    A name followed by a balanced parameter list, then qualifiers and `;` or `{`, whose preceding
    text ends in a type rather than in an operator, a keyword or a member access. Calls in function
    bodies are excluded by that prefix test: `foo(x);` has no type before it, `x = foo(y)` ends in
    `=`, `obj.foo(` in `.`, `return foo(` in `return`.
    """
    for match in NAME_OPEN.finditer(code):
        name = match.group(2)
        if name in KEYWORDS:
            continue
        depth, j = 0, match.end() - 1
        while j < len(code):
            if code[j] == '(':
                depth += 1
            elif code[j] == ')':
                depth -= 1
                if depth == 0:
                    break
            j += 1
        if depth != 0:
            continue
        if not re.match(r'\s*(?:const\s*)?(?:noexcept\s*(?:\([^)]*\))?\s*)?(?:override\s*)?(?:final\s*)?'
                        r'(?:->\s*[^;{]*)?(?:=\s*(?:default|delete|0)\s*)?[;{]', code[j + 1: j + 200]):
            continue
        start = max(code.rfind(';', 0, match.start()), code.rfind('}', 0, match.start()),
                    code.rfind('{', 0, match.start()), code.rfind('\n#', 0, match.start()))
        prefix = code[start + 1: match.start()]
        prefix = re.sub(r'^\s*#[^\n]*\n', '', prefix)
        if not prefix.strip() or NOT_A_DECLARATION.search(prefix) or not re.search(r'[A-Za-z_>&*]\s*$', prefix):
            continue
        yield name, normalise(prefix + code[match.start(): j + 1])


def scan(tag):
    archive = git('archive', '--format=tar', tag, 'include', 'impl')
    names, hashes = {}, {}
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar.getmembers():
            if not member.isfile() or not member.name.endswith(('.h', '.hpp', '.cpp', '.cc')):
                continue
            data = tar.extractfile(member).read()
            path = member.name
            public = path.startswith('include/')
            if public:
                hashes[path] = hashlib.sha256(data).hexdigest()
            text = data.decode('utf-8', errors='replace')
            code = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
            code = re.sub(r'//[^\n]*', '', code)
            where = 'public' if public else 'implementation'
            for name, decl in declarations(code):
                entry = names.setdefault(name, {'kind': 'function', 'decls': set(), 'headers': set(), 'where': set()})
                if public:
                    entry['decls'].add(decl)
                    entry['headers'].add(path)
                entry['where'].add(where)
            for kind, name in TYPE.findall(code):
                entry = names.setdefault(name, {'kind': kind, 'decls': set(), 'headers': set(), 'where': set()})
                if public:
                    entry['headers'].add(path)
                entry['where'].add(where)
            for name in MACRO.findall(code) + ALIAS.findall(code):
                entry = names.setdefault(name, {'kind': 'macro-or-alias', 'decls': set(), 'headers': set(), 'where': set()})
                if public:
                    entry['headers'].add(path)
                entry['where'].add(where)
    return {
        'names': {n: {'kind': e['kind'], 'decls': sorted(e['decls']), 'headers': sorted(e['headers']),
                      'where': sorted(e['where'])}
                  for n, e in names.items()},
        'header_sha256': hashes,
    }


def main():
    tags = git('tag').decode().split()
    kept, skipped = [], []
    for tag in tags:
        (kept if VERSION.match(tag) else skipped).append(tag)
    out = {'skipped': skipped, 'tags': {}}
    for tag in kept:
        out['tags'][tag] = scan(tag)
        print(tag, len(out['tags'][tag]['names']), 'names', len(out['tags'][tag]['header_sha256']), 'headers', flush=True)
    json.dump(out, open(OUT, 'w'))
    print('skipped', skipped)


main()
