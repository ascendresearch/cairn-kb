#!/usr/bin/env python3
"""Extracts one API page into a structured record with the runtime model, for pages that do not clean.

Also run over a fixed sample of pages that did clean, so the model's error rate is measured against
the deterministic result rather than assumed. The key is read from its file and never printed.

usage: model_extract.py REPO TAG RECORDS.jsonl OUT.jsonl [--sample N] [--pages TITLE...]
"""
import json, random, subprocess, sys, urllib.request

REPO, TAG, RECORDS, OUT = sys.argv[1:5]
ARGS = sys.argv[5:]
ENDPOINT = 'https://api.deepseek.com/v1/responses'
MODEL = 'deepseek-v4-pro'
KEY_FILE = '/opt/cairn/server/.cairn/secrets/deepseek-api-key'

SCHEMA = {
    'api': 'the API name as the page title names it, without any (ISASI) suffix',
    'prototypes': ['each function prototype or type declaration exactly as the page states it'],
    'parameters': [{'name': 'parameter or template parameter name', 'direction': '输入, 输出, 输入/输出, or null when the page does not say',
                    'meaning': 'the page\'s description of it, in the page\'s language', 'unit': 'the unit the page states (bytes, elements, blocks...), or null'}],
    'constraints': ['each constraint the page states'],
    'returns': 'what the page says the call returns, or null',
    'products': ['each product the page marks as supported'],
}
INSTRUCTION = (
    'You extract one Ascend C API documentation page into JSON. The page is Markdown with embedded HTML '
    'tables. Copy what the page states; do not add, infer or correct anything, and use null or an empty '
    'list where the page says nothing. Reply with exactly one JSON object of this shape and nothing else:\n'
    + json.dumps(SCHEMA, ensure_ascii=False, indent=1))


def key():
    return subprocess.run(['sudo', 'cat', KEY_FILE], capture_output=True, check=True).stdout.decode().strip()


def page(path):
    return subprocess.run(['git', '-C', REPO, 'show', f'{TAG}:{path}'], capture_output=True, check=True).stdout.decode('utf-8', errors='replace')


def ask(token, text):
    body = json.dumps({
        'model': MODEL,
        'instructions': INSTRUCTION,
        'input': text,
        'max_output_tokens': 16384,
        'reasoning': {'effort': 'low'},
        'store': False,
    }).encode()
    request = urllib.request.Request(ENDPOINT, data=body, headers={
        'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=600) as response:
        answer = json.load(response)
    texts = [part.get('text', '') for item in answer.get('output', []) if item.get('type') == 'message'
             for part in item.get('content', []) if part.get('type') in ('output_text', 'text')]
    raw = ''.join(texts).strip()
    if raw.startswith('```'):
        raw = raw.strip('`').split('\n', 1)[1].rsplit('```', 1)[0]
    usage = answer.get('usage', {})
    return json.loads(raw), usage


def main():
    records = [json.loads(line) for line in open(RECORDS)]
    chosen = []
    if '--pages' in ARGS:
        titles = set(ARGS[ARGS.index('--pages') + 1:])
        chosen = [r for r in records if r['title'] in titles]
    else:
        chosen = [r for r in records if r['status'] == 'incomplete']
        if '--sample' in ARGS:
            clean = [r for r in records if r['status'] == 'clean']
            random.seed(20260913)
            chosen += random.sample(clean, int(ARGS[ARGS.index('--sample') + 1]))
    token = key()

    def one(rec):
        try:
            extracted, usage = ask(token, page(rec['page']))
            return {'page': rec['page'], 'title': rec['title'], 'deterministic_status': rec['status'],
                    'model': extracted, 'usage': usage}
        except Exception as error:
            return {'page': rec['page'], 'title': rec['title'], 'error': str(error)[:300]}

    from concurrent.futures import ThreadPoolExecutor
    with open(OUT, 'a') as out, ThreadPoolExecutor(max_workers=6) as pool:
        for row in pool.map(one, chosen):
            out.write(json.dumps(row, ensure_ascii=False) + '\n')
            out.flush()
            print(row['title'], 'ok' if 'model' in row else row['error'][:120], flush=True)


main()
