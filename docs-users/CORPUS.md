# CORPUS — Base documentaire et index RAG

> Voir aussi : [RAG_API](./RAG_API.md), [CORPUS_ADMIN](./CORPUS_ADMIN.md), [DEEPSEARCH](./DEEPSEARCH.md)

---

## 1. Principe

> **Gratuit / Premium** : la page **Corpus** gratuite affiche l'état de l'index
> et l'offre add-on ; l'administration (collections, explorateur, recherche,
> santé, édition) est **Premium**. Le corpus lui-même est un **add-on payant**.

Le corpus est une base documentaire locale indexée pour la recherche plein texte. Il combine :

- une **base en lecture seule** (`CORPUS_DIR`) ;
- un **overlay mutable** (`CORPUS_OVERLAY_DIR`) pour les ajouts, surcharges et suppressions ;
- un **index SQLite FTS5** (`CORPUS_INDEX_PATH`).

La base n'est jamais écrite. Toute modification passe par l'overlay.

**Parcours** : synchronisation/overlay → index FTS5 → `/rag/search` (ou
enrichissement de `/search`) → chunks classés. L'accès `/rag` est **premium**
(licence d'instance) ; le corpus fourni est un **add-on payant** séparé.

---

## 2. Résolution d'un fichier

Priorité :

1. **tombstone** : le fichier est masqué, même s'il existe en base ;
2. **overlay** : ajout ou surcharge ;
3. **base** : fichier d'origine.

Un fichier présent uniquement en base est de couche `base`. Le même chemin dans l'overlay devient `override`. Un chemin uniquement dans l'overlay est `add`.

Une surcharge stocke le `base_sha` d'origine : si la base change, l'overlay est signalé comme obsolète (`stale_override`).

---

## 3. Format d'un chunk

Un chunk est un fichier Markdown avec frontmatter YAML.

```markdown
---
id: exemple-001
title: Titre du chunk
keywords: [mot1, mot2]
domain: technique
task: documentation
role: reference
section: installation
actors: [admin]
dates: [2026-01]
source: https://example.com
source_anchor: section-2
source_lines: [10, 42]
---

Corps du chunk en Markdown.
```

Champs lus par l'indexeur :

`id`, `title`, `keywords`, `domain`, `task`, `role`, `section`, `actors`, `dates`, `source`, `source_anchor`, `source_lines`.

Les champs inconnus ne sont pas conservés dans l'index. Les listes peuvent être écrites `[a, b]`. `source_lines` est converti en liste d'entiers.

### Fichiers ignorés

- `INDEX.md`, `NOTES.md` ;
- fichiers à la racine du corpus ;
- `.vectors`, `.git` ;
- corps de moins de 200 caractères ;
- artefacts de collecte.

---

## 4. Collections

Les métadonnées viennent de :

- `manifest.json` à la racine ;
- `<collection>/manifest.json` ;
- `_overlay/collections.json` pour les surcharges.

Une collection porte un titre, une description, une version, une source, une relation, un delta, des tags et un compteur de chunks.

---

## 5. Index SQLite

### Version

Le schéma courant est **v2**. Si `PRAGMA user_version` est inférieur à 2, les tables v1 sont supprimées et recréées.

### Table `chunks`

Colonnes principales :

`id`, `path`, `corpus`, `doc_id`, `title`, `keywords`, `domain`, `task`, `role`, `section`, `actors`, `dates`, `source`, `source_anchor`, `source_lines`, `sha256`, `base_sha`, `layer`, `body`, `body_len`, `tokens_est`, `created_at`, `updated_at`.

Tables annexes : `collections`, `index_runs`, `chunk_issues`.

### FTS5

`chunks_fts` est une table FTS5 à contenu externe sur :

`title`, `keywords`, `body`, `domain`, `actors`, `section`.

Tokenisation `unicode61 remove_diacritics 2`. Trois triggers synchronisent les insertions, mises à jour et suppressions.

Le score BM25 est pondéré :

| Champ | Poids |
|---|---|
| titre | 3.0 |
| mots-clés | 2.0 |
| autres | 1.0 |

---

## 6. Recherche

La requête FTS est un `OR` de termes, enrichi de :

- phrases de version (`v2`, `2026`, etc.) ;
- synonymes français/anglais ;
- stopwords français et anglais ;
- normalisation des accents.

Paramètres :

- 20 candidats par défaut ;
- 60 si la question est temporelle et contient une entité versionnée ;
- limite finale de 10 hits exposés.

### Porte de couverture

Un résultat est `covered` si :

- le titre ou les mots-clés sont ancrés, ou une entité versionnée exacte est trouvée ;
- le ratio de termes retrouvés est ≥ `RAG_MIN_RATIO` (0.5 par défaut) ;
- au moins `RAG_MIN_MATCHED` termes distincts sont retrouvés (2 par défaut).

Une version explicitement demandée mais absente du corpus produit un résultat vide, plutôt qu'une version antérieure.

### Qualité

`quality = covered && bm25Top >= RAG_QUALITY_MIN_BM25` (9.0 par défaut).

Le rerank est optionnel. Un score inférieur à `RAG_RERANK_MIN` (0.2) annule `covered`.

---

## 7. Indexation

- `build_index(force=False)` construit ou met à jour l'index.
- L'indexation est incrémentale : clé `(sha256, layer, base_sha)`.
- `index_path()` met à jour un seul chunk après une mutation admin.
- `ensure_index()` construit l'index au premier usage.
- `status()` relit la base pour éviter les compteurs périmés.

### Garde-fou anti-effacement

Si l'index contient des chunks de base mais que `CORPUS_DIR` est vide ou absent, la purge est refusée par défaut. `RAG_ALLOW_EMPTY_CORPUS=1` force l'opération.

---

## 8. Mutations

Les mutations sont réservées à l'admin :

- ajout ou surcharge d'un chunk ;
- suppression d'un chunk de base (tombstone) ;
- suppression d'un chunk d'overlay (fichier) ;
- restauration d'un tombstone, d'une surcharge ou d'un ajout historique ;
- réindexation.

L'historique natif est dans `_overlay/history/` :

- `index.jsonl` append-only ;
- `meta.json` ;
- snapshot `before.md` éventuel.

Git est utilisé en complément, de manière best-effort : une erreur git ne fait pas échouer l'écriture.

---

## 9. Couche sujets et alias

Le corpus public peut inclure une couche additive de navigation :

- `_subjects/<sujet>.md` : cartes canoniques (réponse courte, alias, preuves) ;
- `INDEX.md` racine : sujets et collections ;
- `ALIASES.md` et `aliases.json` : alias normalisés vers les cartes ;
- `INDEX.md` par collection : domaines, acteurs, mots-clés et sujets liés.

Une carte sujet utilise le frontmatter standard avec :

- `domain: subject`, `role: canonical`, `task: routing` ;
- `aliases: [...]` : variantes, identifiants et noms alternatifs ;
- `keywords: [...]` : alias dupliqués pour le FTS actuel, plus formes de questions ;
- `evidence: [...]` : chemins des chunks qui prouvent la réponse.

Les alias sont fusionnés dans les mots-clés à l'indexation. Les cartes sont additives : aucun chunk existant n'est réécrit. Pour les régénérer :

```bash
python _tools/build_subject_index.py
```

Le générateur est déterministe et ne crée pas de secret.

## 10. Version et synchronisation

La version du corpus est lue dans :

1. `VERSION` ;
2. `.version` ;
3. date de modification de `manifest.json` ;
4. `"local"`.

Elle est exposée dans `/rag/status`, `/rag/search` et `corpus.status()`.

L'export et la synchronisation sont décrits dans [CORPUS_ADMIN](./CORPUS_ADMIN.md).

---

## 11. Corpus versionné et add-on

### Dépôt versionné

Le corpus peut être distribué comme un **dépôt versionné** (privé le cas
échéant). Contenu typique :

- `VERSION` : étiquette de version (ex. `vYYYY-MM-DD`) ;
- `MANIFEST.sha256` : empreintes des fichiers ;
- `INDEX.md`, `ALIASES.md`, `aliases.json` : navigation ;
- `_subjects/` : cartes canoniques ;
- `_tools/` : outils de maintenance (cartes, réparation).

### Synchroniser depuis un dépôt

```bash
python scripts/corpus_sync.py --repo <depot> --corpus <base> --apply
```

- `git pull --ff-only` puis recopie vers la base et **réindexation** ;
- **fail-open** : tant que le pull n'a pas réussi, la base courante n'est pas
  touchée ;
- **aucun push, aucune suppression** ;
- option `--no-reindex` pour ne pas réindexer immédiatement.

### Exporter une version

```bash
python scripts/corpus_repo_export.py --source /corpus --out <depot> --version vYYYY-MM-DD
```

Utilisez `--dry-run`, puis `--effective` (overlay appliqué, tombstones exclus) si
besoin. Ensuite : `git init && git add && git commit && git tag && git push`.

### Corpus fourni (add-on)

Le corpus fourni par l'éditeur est **optionnel et payant** (sur devis). Il est
livré par un **canal privé** (artefact signé ou dépôt privé) et **n'est jamais
inclus** dans le dépôt public ni dans l'image Docker. Les mises à jour sont des
versions datées, resynchronisées pendant la durée de l'abonnement.

Le dossier `corpus/` (`CORPUS_DIR` par défaut) est **ignoré par git et par
Docker** (`/corpus/` dans `.gitignore` et `.dockerignore`) : ne le commitez
jamais et ne le copiez pas dans l'image. L'index et l'overlay
(`data/corpus.sqlite`, `data/corpus-overlay/`) sont aussi exclus via `data/`.

L'accès `/rag` est **premium** : une licence d'instance `nws-prem-…` est requise
en plus de la clé client. Sans licence, `/rag/*` renvoie `402 Premium requis`.

### Mode Échelle

- Le corpus de base + l'index sont un **artefact read-only partagé** par toutes
  les instances (volume partagé, image, ou objet).
- L'**overlay** est **read-only par défaut** (v1). Pour l'édition multi-instance,
  utiliser un volume partagé et un **leader lock** (un seul écrivain).
- La reconstruction de l'index est faite **hors ligne** ou par l'instance
  **leader**.

### Dépannage

- **Corpus vide / RAG sans résultat** : vérifier `CORPUS_DIR` (montage), puis
  reconstruire l'index.
- **Index refusant de se vider** : garde-fou anti-effacement ;
  `RAG_ALLOW_EMPTY_CORPUS=1` uniquement si c'est volontaire.
- **Encodage** : la base PostgreSQL éventuelle doit être en UTF-8 (l'index corpus
  reste un fichier SQLite local).
