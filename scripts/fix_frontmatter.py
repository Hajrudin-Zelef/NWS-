#!/usr/bin/env python3
import argparse, json, os, re, sys, time, urllib.request, urllib.error
from urllib.parse import quote

ap = argparse.ArgumentParser()
ap.add_argument('--root', default='./corpus/Collect RAG')
ap.add_argument('--dir', default='02_mindstudio')
ap.add_argument('--domain', default='ia-llm')
ap.add_argument('--role', default='reference')
ap.add_argument('--base', default='')
ap.add_argument('--header', action='append', default=[])
ap.add_argument('--limit', type=int, default=0)
ap.add_argument('--apply', action='store_true')
a = ap.parse_args()


def call(method, url, body=None):
    h = {'Content-Type': 'application/json'}
    for x in a.header:
        k, v = x.split(':', 1)
        h[k.strip()] = v.strip()
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode() or '{}')
    except urllib.error.HTTPError as e:
        return e.code, {'detail': e.read().decode()[:200]}


def find_base():
    cands = [a.base] if a.base else [
        'http://localhost:8000', 'http://localhost:8080', 'http://localhost:80',
        'http://localhost:8001', 'http://localhost:5000']
    for b in cands:
        try:
            s, _ = call('GET', b + '/admin/api/corpus/stats')
        except Exception:
            continue
        if s == 200:
            return b
        if s in (401, 403):
            sys.exit(f'{b} répond {s} : auth requise. Relance avec --header "Cookie: ..." ou "X-API-Key: ..."')
    sys.exit('API introuvable : passe --base http://localhost:PORT')


def build(rel, content):
    m = re.search(r'^#\s+(.+?)\s*$', content, re.M)
    title = m.group(1) if m else os.path.splitext(os.path.basename(rel))[0]
    sm = re.search(r'\*\*Source\*\*\s*:\s*(\S+)', content)
    new = {
        'id': re.sub(r'[^a-zA-Z0-9/_-]+', '-', rel[:-3]),
        'title': title,
        'domain': a.domain,
        'role': a.role,
        'task': 'reference',
    }
    if sm:
        new['source'] = sm.group(1)
    lines = content.split('\n')
    if lines and lines[0].strip() == '---':
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == '---'), None)
        if end is None:
            return None
        fm = lines[1:end]
        have = {}
        for i, l in enumerate(fm):
            mm = re.match(r'^([A-Za-z_][\w-]*)\s*:\s*(.*)$', l)
            if mm:
                have[mm.group(1)] = (i, mm.group(2).strip().strip('"\''))
        changed, add = False, []
        for k, v in new.items():
            line = f'{k}: {json.dumps(v, ensure_ascii=False)}'
            if k in have:
                i, val = have[k]
                if val == '':
                    fm[i] = line
                    changed = True
            else:
                add.append(line)
                changed = True
        if not changed:
            return None
        return '\n'.join(['---'] + fm + add + ['---'] + lines[end + 1:])
    block = ['---'] + [f'{k}: {json.dumps(v, ensure_ascii=False)}' for k, v in new.items()] + ['---', '']
    return '\n'.join(block) + content


base = find_base()
d = os.path.join(a.root, a.dir)
prefix = os.path.basename(a.root)
files = sorted(f for f in os.listdir(d) if f.endswith('.md'))
if a.limit:
    files = files[:a.limit]
mode = 'APPLY' if a.apply else 'DRY-RUN'
print(f'API: {base} | {prefix}/{a.dir} | {len(files)} fichiers | domaine={a.domain} role={a.role} | {mode}')

todo = ok = err = shown = 0
for f in files:
    rel = f'{prefix}/{a.dir}/{f}'
    s, data = call('GET', f'{base}/admin/api/corpus/chunks/{quote(rel, safe="/")}')
    if s != 200:
        err += 1
        print('LECTURE KO', rel, s)
        continue
    new = build(rel, data.get('content', ''))
    if new is None:
        ok += 1
        continue
    todo += 1
    if not a.apply:
        if shown < 2:
            shown += 1
            print('\n---', rel)
            print('\n'.join(new.split('\n')[:12]))
        continue
    s, r = call('POST', f'{base}/admin/api/corpus/chunks', {
        'path': rel, 'content': new, 'sha256': data.get('sha256'),
        'message': 'frontmatter: title/domain/role'})
    if s == 200:
        print('OK', rel)
    else:
        err += 1
        print('ECRITURE KO', rel, s, r.get('detail'))
    time.sleep(0.05)

print(f'\nà corriger: {todo} | déjà bon: {ok} | erreurs: {err}')
if not a.apply and todo:
    print('→ relance avec --apply pour écrire')
