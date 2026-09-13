#!/usr/bin/env python3
"""Which header a kernel includes to reach each declaring header, at one tag.

A lookup is asked for a signature and then for what to include: the declaring header is often an
internal one (basic_api/kernel_operator_data_copy_intf.h) that a kernel reaches through an umbrella
(kernel_operator.h), and SIMT math is not reached through kernel_operator.h at all. This follows the
tag's own `#include` lines from each umbrella; a quoted include resolves to the one file under
include/ whose path ends with it, and an include that resolves to none or to several is not followed.

usage: umbrellas.py REPO TAG OUT.json
"""
import json, re, subprocess, sys

REPO, TAG, OUT = sys.argv[1:4]
UMBRELLAS = ['include/kernel_operator.h', 'include/simt_api/asc_simt.h']


def git(*args):
    return subprocess.run(['git', '-C', REPO, *args], capture_output=True, check=True).stdout


files = [p for p in git('ls-tree', '-r', '-z', '--name-only', TAG, 'include').decode().split('\0') if p]
headers = [p for p in files if p.endswith(('.h', '.hpp'))]


def resolve(name):
    hits = [p for p in headers if p == 'include/' + name or p.endswith('/' + name)]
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
            target = resolve(name)
            if target:
                stack.append(target)
    for path in seen:
        reached.setdefault(path, umbrella[len('include/'):])
json.dump({'tag': TAG, 'umbrellas': [u[len('include/'):] for u in UMBRELLAS], 'reached': reached},
          open(OUT, 'w'), indent=1, sort_keys=True)
print(f"{len(reached)} of {len(headers)} headers reached: " + ', '.join(
    f"{u[len('include/'):]} {sum(v == u[len('include/'):] for v in reached.values())}" for u in UMBRELLAS))
