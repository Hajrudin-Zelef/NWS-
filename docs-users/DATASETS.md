# DATASETS — Jeux de données et flux d'actualités

> Voir aussi : [SEARCH_SOURCES](./SEARCH_SOURCES.md), [API](./API.md)

---

## 1. Datasets

### Source

Le catalogue de datasets provient d'un index local :

```text
sources/datasets_index.json
```

Il agrège deux annuaires publics :

- `awesome-public-datasets` (statique) ;
- `awesome-public-real-time-datasets` (temps réel).

L'index contient environ **992 entrées**. Aucun appel réseau n'est fait à la recherche.

### Recherche

- Entrée vide : un dataset par catégorie.
- Score : nombre de mots-clés trouvés dans le titre, la description et la catégorie, avec bonus de titre.
- La sémantique est un **OR** : au moins un mot suffit.
- `time_range` est ignoré.
- Sortie standard : `title`, `url`, `snippet` avec des tags `[catégorie | temps réel]`.

### Endpoint

`GET /datasets?query=...&max_results=...`

- `query` : 500 caractères maximum.
- `max_results` : 1 à 100.
- En production : admin ou scope `read`.
- Rate limit : 30 requêtes par minute et par IP.

### Reconstruction de l'index

```bash
./venv/bin/python scripts/build_datasets_index.py
```

Le script parse les README Markdown/RST, classe les entrées (`static`, `realtime`, `free`, `paid`) et réécrit `sources/datasets_index.json`. Il n'est pas lié au corpus RAG.

---

## 2. Flux RSS

### Couverture

**112 flux** répartis en :

- francophone ;
- international ;
- technologie ;
- intelligence artificielle ;
- cybersécurité ;
- programmation et langages ;
- newsletters ;
- frontend ;
- sciences ;
- ingénierie.

### Fonctionnement

- Cache par flux : **10 minutes**.
- Fetch parallèle avec un pool de **30 threads**.
- Retry : 2 tentatives, backoff court, statuts `502`, `503`, `504`.
- Filtrage par sous-chaîne de la requête dans le titre et le snippet.
- `max_results_per_feed` : 1 par défaut.
- `max_results` global : 5.
- Si le filtre ne renvoie rien, fallback non filtré depuis le cache.
- `time_range` est ignoré.
- Pas de dédoublonnage inter-flux.
- Un flux mort est isolé.

### Limites

Le cache froid lance les 112 flux. Le pipeline coupe à 10 s par source et 12 s au total : la recherche d'actualités peut donc être tronquée au premier appel.

---

## 3. Bonnes pratiques

1. Utiliser des requêtes courtes pour les datasets : la recherche est lexicale.
2. Ne pas attendre une recherche temporelle précise : `time_range` n'est pas appliqué.
3. Pour les actualités, privilégier des mots présents dans les titres.
4. Reconstruire l'index datasets après modification des annuaires sources.
5. Vérifier la santé de `news_search` si les résultats sont vides.
