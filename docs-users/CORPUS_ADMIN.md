# CORPUS_ADMIN — Administration du corpus

> Voir aussi : [CORPUS](./CORPUS.md), [ADMIN_UI](./ADMIN_UI.md), [SCRIPTS](./SCRIPTS.md)

---

## 1. Surface d'administration

> **UI Premium** : l'administration complète est dans la sidebar Premium. La page
> **Corpus** gratuite affiche seulement l'état de l'index et l'offre add-on.
> Le corpus reste un **add-on payant** (artefact privé, non inclus).

Toutes les routes sont sous `/admin/api/corpus/*` et exigent une session admin. Les mutations exigent en plus `X-CSRF-Token`.

### Lecture

| Méthode | Chemin | Usage |
|---|---|---|
| `GET` | `/stats` | Statistiques et nombre de collections |
| `GET` | `/collections` | Liste des collections |
| `GET` | `/collections/{name}` | Détail d'une collection |
| `GET` | `/chunks` | Liste paginée et filtrable |
| `GET` | `/chunks/{path}` | Contenu et frontmatter d'un chunk |
| `GET` | `/search` | Recherche FTS |
| `GET` | `/verify` | Rapport de vérification |
| `GET` | `/duplicates` | Doublons exacts et proches |
| `GET` | `/history` | Historique d'un chemin |

### Écriture

| Méthode | Chemin | Usage |
|---|---|---|
| `POST` | `/chunks` | Ajouter ou surcharger un chunk |
| `DELETE` | `/chunks/{path}` | Supprimer (tombstone ou fichier overlay) |
| `POST` | `/chunks/{path}/restore` | Restaurer |
| `POST` | `/history/{entry_id}/restore` | Rejouer une version historique |
| `POST` | `/reindex` | Reconstruire l'index |
| `POST` | `/verify` | Vérifier et corriger |
| `POST` | `/dedup/apply` | Appliquer un plan de dédoublonnage |

---

## 2. Filtres de la liste des chunks

`collection`, `domain`, `task`, `role`, `layer`, `q`, `page`, `size`.

- `page` et `size` sont bornés.
- La recherche `q` porte sur le titre, le corps et les mots-clés.
- Le filtre spécial `__none__` cible les champs vides.

---

## 3. Édition

### Ajouter ou surcharger

```json
{
  "path": "guide/nouveau-chunk.md",
  "content": "---\nid: ...\n---\n\nCorps",
  "sha256": "hash-attendu",
  "message": "mise à jour"
}
```

- `sha256` est un verrou optimiste : si le contenu a changé entre-temps, la requête échoue en `409`.
- Un chemin existant en base crée une **surcharge**.
- Un chemin absent crée un **ajout**.
- L'ancienne version est sauvegardée et journalisée.
- Un commit git est tenté en best-effort.
- L'index du chunk est mis à jour après l'écriture.

### Supprimer

- Chunk de base : tombstone réversible.
- Chunk d'overlay : suppression du fichier.
- Un motif peut être fourni.

### Restaurer

- Un tombstone est retiré.
- Une surcharge est retirée (retour à la base).
- Un ajout supprimé peut être restauré depuis l'historique.

---

## 4. Vérification

`GET /admin/api/corpus/verify` produit un rapport persistant dans `chunk_issues`.

Contrôles :

- corps trop court ;
- frontmatter ou titre absent ;
- `doc_id` dupliqué ;
- fichier non indexé ;
- tombstone orphelin ;
- override obsolète ;
- compteur de collection incohérent ;
- dépôt git sale.

`POST /verify` avec `fix=true` corrige uniquement :

- les tombstones orphelins ;
- les compteurs de collection.

Les autres anomalies sont signalées, pas corrigées automatiquement.

---

## 5. Doublons

### Rapport

`GET /admin/api/corpus/duplicates?near_threshold=3&limit=200`

- **Exact** : même `sha256`.
- **Proche** : simhash 32 bits, shingles de 4 tokens, LSH 4×8 bits, Hamming ≤ seuil et Jaccard ≥ 0.75.

Le rapport est en lecture seule, mis en cache 300 s.

### Application

`POST /admin/api/corpus/dedup/apply` avec un `token` de plan.

- Le plan exact garde le premier chemin lexicographique.
- Les autres sont supprimés par tombstone.
- Un seul rebuild d'index est effectué.
- Un token périmé renvoie `409`.
- Les quasi-doublons ne sont **pas** appliqués par cet endpoint.

---

## 6. Historique

Journal natif :

```text
data/corpus-overlay/history/
├── index.jsonl
├── meta.json
└── <id>/before.md
```

Chaque entrée contient `id`, `action`, `path`, `at`, `reason`, `before_state`, `before_sha`.

La restauration ajoute une entrée `restore`. La route admin réindexe le chunk restauré.

---

## 7. Export

```bash
./venv/bin/python scripts/corpus_repo_export.py \
  --source /corpus \
  --out <repo> \
  --version <version>
```

Options :

- `--dry-run` : compte sans écrire ;
- `--effective` : applique l'overlay et exclut les tombstones ;
- `--overlay <dir>` : chemin de l'overlay ;
- `--force` : autorise une destination non vide.

Sorties :

- fichiers `.md` ;
- `manifest.json` ;
- `VERSION` ;
- `CHANGELOG.md` ;
- `MANIFEST.sha256` trié.

En mode effectif, les manifestes de collection sont réécrits pour ne garder que les chunks exportés.

---

## 8. Synchronisation

```bash
./venv/bin/python scripts/corpus_sync.py \
  --repo <repo> \
  --corpus /corpus \
  --apply
```

Comportement :

- `git pull --ff-only` uniquement ;
- pas de push ;
- pas de suppression ;
- tant que le pull échoue, la base courante n'est pas touchée ;
- `--apply` recopie les fichiers du plan d'export puis `VERSION` ;
- réindexation forcée sauf `--no-reindex`.

Résultat : `ok`, `pulled`, `applied`, `reindexed`, `version`.

---

## 9. Couche sujets et alias

Le corpus public peut contenir une couche additive :

- `_subjects/` : cartes canoniques par sujet ;
- `INDEX.md` racine et `INDEX.md` par collection ;
- `ALIASES.md` et `aliases.json`.

Régénération :

```bash
python _tools/build_subject_index.py
```

Le script ne modifie pas les chunks existants. Il met à jour `manifest.json`, `MANIFEST.sha256` et `CHANGELOG.md`.

## 10. Bonnes pratiques

1. Toujours vérifier avant d'appliquer un dédoublonnage.
2. Utiliser `sha256` pour éviter d'écraser une modification concurrente.
3. Sauvegarder `data/corpus-overlay` avant une opération de masse.
4. Ne pas éditer les fichiers générés de l'index.
5. Documenter le motif de suppression.
6. Tester sur un petit corpus avant un export complet.
