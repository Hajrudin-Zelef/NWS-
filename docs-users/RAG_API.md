# RAG_API — API de recherche documentaire

> Voir aussi : [CORPUS](./CORPUS.md), [API](./API.md), [OAUTH](./OAUTH.md)

---

> **UI** : la page admin **RAG** a été retirée (redondante avec
> **Corpus → Recherche**). Cette API reste disponible pour les applications
> clientes ; le moteur de retrieval est le même.

**En bref.** Le corpus est un ensemble de fichiers indexé en **SQLite FTS5**.
La recherche renvoie des *chunks* classés (`hits`) avec `covered`/`quality` ;
l'application cliente injecte les extraits dans son prompt. Le retrieval est
**fail-open** : une erreur interne renvoie un résultat vide, pas une `500`.

---

## 1. Endpoints

| Méthode | Chemin | Auth | Description |
|---|---|---|---|
| `POST` | `/rag/search` | clé client + scope `read` | Recherche dans le corpus |
| `GET` | `/rag/status` | clé client + scope `read` | État de l'index |
| `GET` | `/rag/corpora` | clé client + scope `read` | Collections disponibles |
| `GET` | `/c/{token}` | jeton signé | Contenu public d'un chunk |

L'authentification est **obligatoire** sur `/rag/*`. Le retrieval est **fail-open** : une erreur interne renvoie `200` avec un résultat vide, pas une `500`.

### Accès premium

`/rag/*` exige une **licence d'instance premium** `nws-prem-…` active, en plus
de la clé client et du scope `read`. Sans licence : **`402 Premium requis`**.
Le corpus fourni par l'éditeur est un **add-on payant** livré hors dépôt/image
(voir [CORPUS](./CORPUS.md)).

---

## 2. `POST /rag/search`

### Requête

```json
{
  "query": "Comment fonctionne le cache ?",
  "limit": 3,
  "corpus": "documentation"
}
```

| Champ | Type | Contraintes |
|---|---|---|
| `query` | string | 1 à 2 000 caractères |
| `limit` | int | 1 à 10, défaut 3 |
| `corpus` | string | optionnel, 200 caractères max |

### Réponse

```json
{
  "corpusVersion": "2026.11",
  "covered": true,
  "quality": true,
  "bm25Top": 14.2,
  "rerankTop": null,
  "hits": [
    {
      "path": "guide/cache.md",
      "title": "Cache",
      "score": 14.2,
      "snippet": "...",
      "url": "https://example.com/c/...",
      "type": "corpus"
    }
  ],
  "query": "comment fonctionne le cache",
  "entities": ["v2"],
  "retrievalMs": 180,
  "translationMs": 0,
  "translation": "skipped"
}
```

- `covered` : la porte de couverture est franchie.
- `quality` : `covered` et BM25 au-dessus du seuil. **C'est le bon signal pour décider d'injecter** : un `covered` à BM25 faible ramène souvent du hors-sujet.
- `bm25Top` : score positif du meilleur résultat.
- `retrievalMs` : durée de la recherche locale.
- `translationMs` : durée de l'étape cross-lingue (`0` si ignorée).
- `translation` : `skipped` (fiche FR déjà forte), `ok` ou `none` (échec).
- `rerankTop` : `null` si le reranker n'est pas configuré ou échoue.
- `url` : URL source HTTP ou lien signé `/c/{token}`.
- `type` : toujours `corpus`.
- `is_canonical` : `true` pour une carte sujet canonique.
- `subject` : titre canonique de la carte, sinon vide.
- `keywords` : mots-clés et alias indexés.

Quand une carte canonique correspond à la requête, elle est remontée avant les chunks de preuve. Son extrait commence par la ligne `Réponse courte`, ce qui évite d'injecter un alias isolé ou un titre de navigation.

En mode cross-lingue, la réponse peut ajouter `queryEn` et `queryKw`.

---

## 3. `GET /rag/status`

Retourne notamment :

- version du corpus ;
- nombre de chunks ;
- âge du dernier index ;
- seuils actifs ;
- répartition par couche (`base`, `override`, `add`).

Erreur de lecture : `200` avec un statut minimal, pas de `500`.

---

## 4. `GET /rag/corpora`

Retourne la liste des collections avec leur nombre de chunks.

---

## 5. Seuils

| Variable | Défaut | Effet |
|---|---:|---|
| `RAG_MIN_RATIO` | 0.5 | Ratio minimal de termes retrouvés |
| `RAG_MIN_MATCHED` | 2 | Nombre minimal de termes distincts |
| `RAG_QUALITY_MIN_BM25` | 9.0 | Seuil de qualité |
| `RAG_RERANK_MIN` | 0.2 | Score minimal après rerank |
| `RAG_RERANK_TOP` | — | Nombre de candidats rerankés |
| `RAG_TEMPORAL_CANDIDATES` | 60 | Candidats pour une question temporelle |
| `RAG_STALE_DAYS` | — | Seuil d'ancienneté signalé |
| `RAG_ALLOW_EMPTY_CORPUS` | `0` | Autorise la purge d'un index non vide si le corpus est absent |
| `RAG_TRANSLATE_BUDGET_MS` | 2500 | Budget total de la traduction cross-lingue, tous étages confondus |

---

## 6. Cross-lingue

Activé par `RAG_CROSSLINGUAL=1`.

1. Détection du français par accents ou stopwords.
2. Traduction français → anglais.
3. Recherche élargie à `max(limit, 8)`.
4. Recherche de mots-clés.
5. L'original garde la tête ; une recherche anglaise peut être promue si elle atteint un score de 25 avec des hits.

La traduction utilise un cache de 24 h, des quotas par étage, un disjoncteur et un **budget total** (`RAG_TRANSLATE_BUDGET_MS`, 2 500 ms). L'étape est **ignorée** quand la recherche française est déjà couverte avec un BM25 ≥ `RAG_QUALITY_MIN_BM25`, pour éviter un aller-retour inutile de plusieurs secondes. En cas d'échec ou de budget épuisé, la requête d'origine continue.

---

## 7. Liens de chunk

`/c/{token}` permet de partager un chunk sans clé API.

- Jeton HMAC-SHA256 sur le chemin.
- Signature tronquée.
- Secret persistant dans `settings.corpus.link_secret`.
- Rotation du secret = invalidation de tous les liens.
- Réponse HTML `noindex`, `X-Robots-Tag: noindex`, `Cache-Control: private`.
- Rate limit : 120 requêtes par minute et par IP.
- Corps plafonné à 200 000 caractères.
- SQLite ouvert en lecture seule.

---

## 8. Exemples

```bash
# Recherche RAG
curl -s -X POST http://127.0.0.1:4500/rag/search \
  -H "X-API-Key: ws_votre_cle" \
  -H "Content-Type: application/json" \
  -d '{"query":"politique de retention","limit":5}'

# Statut
curl -s http://127.0.0.1:4500/rag/status \
  -H "X-API-Key: ws_votre_cle"

# Collections
curl -s http://127.0.0.1:4500/rag/corpora \
  -H "X-API-Key: ws_votre_cle"
```

---

## 9. Limites connues

- `RAG_BM25_MIN` (défaut `0.0`, désactivé) borne optionnellement la couverture : un meilleur score BM25 inférieur au seuil rend le corpus non couvrant.
- Le reranker est optionnel et peut être indisponible.
- Le corpus est une recherche lexicale FTS5, pas une recherche vectorielle.
- Les résultats dépendent de la qualité du frontmatter et de la couverture des synonymes.
