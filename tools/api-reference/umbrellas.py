#!/usr/bin/env python3
"""Which header a kernel includes to reach each header, at one tag.

A lookup is asked for a signature and then for what to include: the declaring header is often an
internal one (basic_api/kernel_operator_data_copy_intf.h) that a kernel reaches through an umbrella
(kernel_operator.h), and SIMT math is not reached through kernel_operator.h at all. This follows the
tag's own `#include` lines from each umbrella through include/ and impl/: an installed toolchain puts
both under one include directory (impl/basic_api/utils/kernel_utils_mode.h is installed as
asc/include/basic_api/utils/kernel_utils_mode.h), so `#include "utils/kernel_utils_macros.h"` in
include/basic_api/kernel_common.h reaches the implementation header that defines GM_ADDR. A quoted
include resolves beside the including file under either root, then from either root, then to the one
header whose path ends with it; an include that resolves to none or to several is not followed.

usage: umbrellas.py REPO TAG OUT.json
"""
import json, posixpath, re, subprocess, sys

REPO, TAG, OUT = sys.argv[1:4]
UMBRELLAS = ['include/kernel_operator.h', 'include/simt_api/asc_simt.h']
ROOTS = ('include/', 'impl/')


def git(*args):
    return subprocess.run(['git', '-C', REPO, *args], capture_output=True, check=True).stdout


files = [p for p in git('ls-tree', '-r', '-z', '--name-only', TAG, 'include', 'impl').decode().split('\0') if p]
headers = [p for p in files if p.endswith(('.h', '.hpp'))]
known = set(headers)


def resolve(name, including):
    beside = posixpath.dirname(including.split('/', 1)[1])
    for root in ROOTS:
        candidate = posixpath.normpath(posixpath.join(root, beside, name))
        if candidate in known:
            return candidate
    for root in ROOTS:
        if root + name in known:
            return root + name
    hits = [p for p in headers if p.endswith('/' + name)]
    return hits[0] if len(hits) == 1 else None


reached = {}
for umbrella in UMBRELLAS:
    seen, stack = set(), [umbrella]
    while stack:
        path = stack.pop()
        if path in seen:
            continue
        seen.add(path)
        text = git('show', f'{TAG}:{path}').decode('utf-8', errors='replace')
        for name in re.findall(r'^\s*#\s*include\s+"([^"]+)"', text, re.M):
            target = resolve(name, path)
            if target:
                stack.append(target)
    for path in seen:
        reached.setdefault(path, umbrella[len('include/'):])
json.dump({'tag': TAG, 'umbrellas': [u[len('include/'):] for u in UMBRELLAS], 'reached': reached},
          open(OUT, 'w'), indent=1, sort_keys=True)
print(f"{len(reached)} of {len(headers)} headers under include/ and impl/ reached "
      f"({sum(p.startswith('include/') for p in reached)} under include/): " + ', '.join(
      f"{u[len('include/'):]} {sum(v == u[len('include/'):] for v in reached.values())}" for u in UMBRELLAS))
