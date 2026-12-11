#!/usr/bin/env python3
"""Ajoute/complète le frontmatter des chunks. Tourne DANS le conteneur."""
import argparse, json, os, re
from sources import corpus_store

ap = argparse.ArgumentParser()
ap.add_argument('--dir', default='Collect RAG/02_mindstudio')
ap.add_argument('--domain', default='mindstudio')
ap.add_argument('--role', default='reference')
ap.add_argument('--limit', type=int, default=0)
ap.add_argument('--apply', action='store_true')
a = ap.parse_args()


def build(rel, content):
    m = re.search(r'^#\s+(.+?)\s*$', content, re.M)
    title = m.group(1) if m else os.path.splitext(os.path.basename(rel))[0]
    sm = re.search(r'\*\*Source\*\*\s*:\s*(\S+)', content)
    new = {'id': re.sub(r'[^a-zA-Z0-9/_-]+', '-', rel[:-3]), 'title': title,
           'domain': a.domain, 'role': a.role, 'task': 'reference'}
    if sm:
        new['source'] = sm.group(1)
    lines = content.split('\n')
    if lines and lines[0].strip() == '---':
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == '---'), None)
        if end is None:
            # Frontmatter ouvert mais jamais ferme : on reconstruit un bloc
            # valide et on retire le --- parasite (4 fichiers de 02_mindstudio).
            block = ['---'] + [f'{k}: {json.dumps(v, ensure_ascii=False)}' for k, v in new.items()] + ['---']
            return '\n'.join(block + lines[1:])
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
                if val == '' or val == '[]':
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


base = corpus_store._base_root()
d = base / a.dir
if not d.is_dir():
    raise SystemExit(f'Dossier introuvable: {d}')
files = sorted(p.name for p in d.iterdir() if p.suffix == '.md')
print(f'base={base} | {a.dir} | {len(files)} fichiers | domaine={a.domain} role={a.role} | {"APPLY" if a.apply else "DRY-RUN"}')

todo = ok = tomb = err = shown = 0
for f in files:
    rel = f'{a.dir}/{f}'
    try:
        text, _ = corpus_store.read_effective(rel)
    except Exception as e:
        err += 1
        print('LECTURE KO', rel, e)
        continue
    if text is None:
        tomb += 1
        print('TOMBSTONE', rel)
        continue
    new = build(rel, text)
    if new is None:
        ok += 1
        continue
    # --limit borne le nombre de fichiers A CORRIGER (pas les tombstones).
    if a.limit and todo >= a.limit:
        break
    todo += 1
    if not a.apply:
        if shown < 2:
            shown += 1
            print('\n---', rel)
            print('\n'.join(new.split('\n')[:12]))
        continue
    try:
        corpus_store.write_chunk(rel, new, message='frontmatter: title/domain/role')
        print('OK', rel)
    except Exception as e:
        err += 1
        print('ECRITURE KO', rel, e)

print(f'\nà corriger: {todo} | déjà bons: {ok} | tombstones: {tomb} | erreurs: {err}')
if not a.apply and todo:
    print('→ relance avec --apply pour écrire')
