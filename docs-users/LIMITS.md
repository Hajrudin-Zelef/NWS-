# LIMITS — Limites et valeurs par défaut

> Voir aussi : [CLIENTS_PLANS](./CLIENTS_PLANS.md), [API](./API.md), [CACHING](./CACHING.md)

---

## 1. Corps et validation

| Élément | Limite |
|---|---|
| Corps HTTP | 10 Ko |
| Message `/chat` | 500 caractères |
| Requête `/search` | 500 caractères |
| Requête `/rag/search` | 2 000 caractères |
| Question `/deepsearch` | 500 caractères |
| `thread_id` | 128 caractères |
| Export activity | 10 000 lignes |

Corps trop grand : `413 {"error":"Request body too large."}`.

---

## 2. Débit

| Portée | Limite |
|---|---|
| Client `basic` | 30 req/min |
| Client `standard` | 300 req/min |
| Client `unlimited` | Illimité |
| IP anonyme | 30 req/min |
| `/datasets` | 30 req/min par IP |
| `/oauth/token` | 10 req/min par IP |
| `/c/{token}` | 120 req/min par IP |
| Login admin | 5 tentatives / 5 min |
| Test de source | 1 / 10 s |
| Restart/stop service | 3 / 5 min |

Fenêtre : 60 s, sauf mention contraire.

---

## 3. Concurrence

| Élément | Valeur |
|---|---|
| Global | 32 |
| `basic` | 2 |
| `standard` | 6 |
| `unlimited` | 16 |
| Attente | 2 s |

Saturation : `429` avec `Retry-After: 2`.

---

## 4. Agent

| Élément | Valeur |
|---|---|
| Contexte thread | 16 000 tokens |
| Seuil de résumé | 12 000 tokens |
| Résumé | 900 caractères |
| Workers d'outils | 6 (4 en secours) |
| Sources extraites | 10 |
| Tokens outil | 300 |
| Tokens synthèse | 500 |
| Marge de raisonnement | 1 200 tokens |
| Timeouts modèles | 8 à 15 s × multiplicateur 0,7 à 1,5 |

---

## 5. Recherche

| Élément | Valeur |
|---|---|
| `max_results` `/search` | 1 à 30, défaut 10 |
| `read_top` | 0 à 3 |
| Workers pipeline | 6 |
| Timeout par source | 10 s |
| Timeout global | 12 s |
| Résultats par domaine | 3 |
| Snippet | 500 caractères |
| Contenu | 3 000 caractères |
| Limite de fusion | `max(max_results * 3, 10)` |

---

## 6. RAG

| Élément | Valeur |
|---|---|
| `limit` | 1 à 10, défaut 3 |
| Hits exposés | 10 maximum |
| Candidats FTS | 20 (60 en temporel) |
| `RAG_MIN_RATIO` | 0.5 |
| `RAG_MIN_MATCHED` | 2 |
| `RAG_QUALITY_MIN_BM25` | 9.0 |
| `RAG_RERANK_MIN` | 0.2 |
| Corps public d'un chunk | 200 000 caractères |

---

## 7. Deepsearch

| Élément | Valeur |
|---|---|
| `max_sources` | 3 à 15, plafonné par le plan |
| `corpus_limit` | 1 à 10 |
| Sources finales | `max_sources + corpus_limit` |
| Résultats par domaine | 3 |
| Tentatives de synthèse | 2 500 puis 4 000 tokens |
| Cache | 300 s, 500 entrées |

---

## 8. Caches

| Cache | TTL | Taille |
|---|---:|---:|
| Agent | 300 s | 200 |
| `/search` | 60 s | 1 000 |
| Négatif `/search` | 2 s | — |
| Modèles | 6 h | — |
| Cross-lingue | 24 h | 1 000 |
| Deepsearch | 300 s | 500 |
| Settings | 30 s | — |
| RSS | 10 min | Par flux |

---

## 9. Rétention

| Donnée | Durée |
|---|---|
| Logs | 30 jours |
| Journal d'appels | 30 jours |
| Métriques | 7 jours |
| Conversations | Aucune purge |
| Deepsearch usage | Append-only |

---

## 10. Sources

| Élément | Valeur |
|---|---|
| Sources enregistrées | 14 |
| Groupes | 4 |
| Sources par requête chat/search | 1 / 2 / 3 (basic / standard / unlimited) |
| Sources par deepsearch | Jusqu'à 3 |
| Plafond payant | `sources.paid_daily_cap` |
| Circuit | 3 échecs ou 5 vides, 60 s |
| Santé | `down` après 3 erreurs ou 5 vides, récupération 300 s |

---

## 11. Budget

| Élément | Valeur |
|---|---|
| Budget LLM mensuel | 20 $ par défaut |
| Alerte | 80 % |
| Blocage | 100 % |
| Prix maximal d'un modèle | 1,20 $ / 1M tokens de sortie |
| Paliers | `free`, `eco`, `standard`, `high` |

---

## 12. Notes

- Les valeurs sont codées ou lues dans les réglages ; elles ne sont pas toutes exposées dans l'interface.
- `sources_per_request` est appliqué : 1, 2 ou 3 sources selon le plan.
- `thread_messages` est appliqué : l'historique envoyé au modèle est borné par le plan (20 / 100 / illimité).
- Le rate limit admin refuse `0`, alors que le cœur accepte `0` comme illimité.
