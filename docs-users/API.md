# API — Guide d'intégration

> Voir aussi : [OAUTH](./OAUTH.md), [CLIENTS_PLANS](./CLIENTS_PLANS.md), [RAG_API](./RAG_API.md), [DEEPSEARCH](./DEEPSEARCH.md)

---

## 1. URL de base

```text
http://127.0.0.1:4500
```

En production, utiliser l'URL HTTPS du reverse proxy.

---

## 2. Authentification

Trois modes coexistent.

### Clé API

```http
X-API-Key: ws_votre_cle
```

ou :

```http
Authorization: Bearer ws_votre_cle
```

### Jetons JWT (style OAuth2)

```bash
curl -s -X POST https://example.com/oauth/token \
  -H "Content-Type: application/json" \
  -d '{"client_id":"...","client_secret":"..."}'
```

```json
{
  "access_token": "eyJ...",
  "token_type": "Bearer",
  "expires_in": 3600,
  "client_id": "...",
  "scopes": ["read", "write"]
}
```

Puis :

```http
Authorization: Bearer eyJ...
```

### Anonyme

Autorisé par défaut, limité par IP. Désactivable avec `PUBLIC_API_ANONYMOUS=false`.

### Scopes

| Scope | Accès |
|---|---|
| `read` | `/search`, `/rag/*`, `/deepsearch`, lectures de threads |
| `write` | `/chat`, suppression de thread |
| `admin` | Alternative à `read` pour `/metrics` |

Un scope manquant renvoie `403 {"detail":"Scope insuffisant."}`.

---

## 3. Endpoints publics

| Méthode | Chemin | Auth | Accès |
|---|---|---|---|
| `POST` | `/chat` | `write` ou anonyme | Modèle autorisé |
| `GET` | `/search` | `read` ou anonyme | — |
| `POST` | `/rag/search` | `read` | **Premium** |
| `GET` | `/rag/status` | `read` | **Premium** |
| `GET` | `/rag/corpora` | `read` | **Premium** |
| `POST` | `/deepsearch` | `read` + deepsearch | **Premium** + `standard`/`unlimited` |
| `GET` | `/premium/license/status` | session admin | — |
| `POST` | `/premium/license/activate` | session admin | — |
| `POST` | `/premium/license/revoke` | session admin | — |
| `GET` | `/entitlements` | public | — |
| `GET` | `/datasets` | `read` en production | — |
| `GET` | `/threads` | `read` en production | — |
| `GET` | `/threads/{id}` | `read` en production | — |
| `DELETE` | `/threads/{id}` | `write` en production | — |
| `GET` | `/threads/{id}/context` | `read` en production | — |
| `GET` | `/health` | public | — |
| `GET` | `/metrics` | admin ou `read` en production | — |
| `POST` | `/oauth/token` | public | — |
| `POST` | `/oauth/token/refresh` | public | — |
| `GET` | `/api` | public | — |
| `GET` | `/guides` | public | page de documentation client |
| `GET` | `/guides/file/{nom}.md` | public | document Markdown |
| `POST` | `/feedback` | `read` ou session admin | — |
| `GET` | `/c/{token}` | jeton signé | — |

**Premium** = une **licence d'instance** `nws-prem-…` active, vérifiée hors-ligne
(Ed25519), en plus des contrôles de scope/plan. Sans licence : `/rag/*` et
`/deepsearch` renvoient **`402 Premium requis`**. Le corpus fourni par l'éditeur
est un add-on payant séparé.

---

## 4. `POST /chat`

### Requête

```json
{
  "message": "Quelles sont les limites du cache ?",
  "thread_id": "optionnel",
  "stream": false,
  "model": "optionnel",
  "skill": "optionnel"
}
```

| Champ | Contraintes |
|---|---|
| `message` | 1 à 500 caractères |
| `thread_id` | 128 caractères max |
| `stream` | booléen |
| `model` | identifiant du catalogue |
| `skill` | skill installé (`skill-resume`, `skill-veille`, …) |

### Réponse JSON

```json
{
  "response": "Le cache agent conserve 200 entrées pendant 300 secondes...",
  "refused": false,
  "thread_id": "...",
  "request_id": "6f2c0d1e9a4b8c37"
}
```

### Réponse SSE

```text
event: meta
data: {"model":"...","thread_id":"..."}

event: delta
data: {"text":"..."}

event: done
data: {"thread_id":"...","refused":false,"request_id":"6f2c0d1e9a4b8c37"}
```

En-têtes : `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`.

### Statuts

`200`, `401`, `403`, `404` (thread inconnu), `429`, `500`.

---

## 5. `GET /search`

### Paramètres

| Paramètre | Contraintes |
|---|---|
| `q` | 1 à 500 caractères |
| `max_results` | 1 à 30, défaut 10 |
| `time_range` | optionnel |
| `include_domains` | optionnel |
| `exclude_domains` | optionnel |
| `read_top` | 0 à 3 |

### Réponse

```json
{
  "query": "...",
  "count": 10,
  "truncated": false,
  "sources": [
    {
      "title": "...",
      "url": "https://...",
      "snippet": "...",
      "content": "...",
      "type": "web"
    }
  ]
}
```

En-tête `X-Cache: HIT|MISS`.

### Statuts

`200`, `401`, `403`, `429`, `500`.

---

## 6. `POST /rag/search`

Voir [RAG_API](./RAG_API.md).

```json
{
  "query": "politique de retention",
  "limit": 3,
  "corpus": "documentation"
}
```

Réponse : `corpusVersion`, `covered`, `quality`, `bm25Top`, `hits`, `query`, `entities`.

Statuts : `200`, `401`, `402` (licence premium), `403` (scope).

---

## 7. `POST /deepsearch`

Voir [DEEPSEARCH](./DEEPSEARCH.md).

```json
{
  "question": "Quelles sont les limites du cache ?",
  "mode": "fast",
  "use_corpus": true,
  "use_web": true,
  "max_sources": 8
}
```

Réponse : `answer`, `sources`, `coverage`, `fallback`, `model`, `usage`, `budget`,
`request_id` (à conserver pour le feedback).

Statuts : `200`, `401`, `402` (budget **ou licence premium**), `403` (plan), `429`.

---

## 8. Threads

| Méthode | Chemin | Réponse |
|---|---|---|
| `GET` | `/threads` | Liste des threads |
| `GET` | `/threads/{id}` | Détail et messages |
| `DELETE` | `/threads/{id}` | Suppression |
| `GET` | `/threads/{id}/context` | Contexte textuel |

Un thread est créé automatiquement au premier `/chat` sans `thread_id`. Conserver le `thread_id` pour les follow-up.

---

## 9. Datasets

```http
GET /datasets?query=meteo&max_results=10
```

Réponse : `query`, `count`, `datasets` (titre, URL, snippet, catégorie).

---

## 10. Santé et métriques

### `/health`

```json
{
  "status": "ok",
  "db": "ok",
  "version": "1.0.0",
  "commit": "ffddb0b",
  "sources_active": 15,
  "sources_total": 15
}
```

`200` même si l'état est `degraded`.

### `/metrics`

Métriques agent, cache et circuit breaker. Protégé en production.

### `/api`

Index public des endpoints, sans authentification.

---

## 11. Erreurs

| Code | Format | Cause |
|---|---|---|
| `400` | `{"detail":"..."}` | Requête invalide |
| `401` | `{"detail":"Non authentifie."}` | Credential absent/invalide |
| `403` | `{"detail":"Scope insuffisant."}` | Scope manquant |
| `402` | `{"detail":"..."}` | Budget LLM épuisé **ou licence premium absente** |
| `404` | `{"detail":"..."}` | Ressource inconnue |
| `409` | `{"detail":"..."}` | Conflit de version corpus |
| `413` | `{"error":"Request body too large."}` | Corps > 10 Ko |
| `422` | `{"detail":[...]}` | Validation Pydantic |
| `429` | `{"detail":"..."}` | Débit ou concurrence |
| `500` | `{"detail":"Erreur interne"}` | Erreur non gérée |

Les erreurs de corps utilisent `error`, les autres `detail`.

---

## 12. En-têtes utiles

| En-tête | Sens |
|---|---|
| `X-Request-ID` | Identifiant de corrélation |
| `X-Cache` | `HIT`/`MISS` sur `/search` |
| `Retry-After` | Concurrence ou chunk |
| `X-CSRF-Token` | Rotation après mutation admin |
| `WWW-Authenticate` | 401 de scope |

---

## 13. Exemples

### cURL

```bash
curl -s -X POST http://127.0.0.1:4500/chat \
  -H "X-API-Key: ws_votre_cle" \
  -H "Content-Type: application/json" \
  -d '{"message":"Bonjour"}'
```

### Python

```python
import requests

BASE = "http://127.0.0.1:4500"
HEADERS = {"X-API-Key": "ws_votre_cle"}

r = requests.post(f"{BASE}/chat", headers=HEADERS, json={"message": "Bonjour"})
r.raise_for_status()
print(r.json()["response"])
```

### JavaScript

```javascript
const r = await fetch("http://127.0.0.1:4500/chat", {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    "X-API-Key": "ws_votre_cle"
  },
  body: JSON.stringify({ message: "Bonjour" })
});
const data = await r.json();
console.log(data.response);
```

### Follow-up

```python
first = requests.post(f"{BASE}/chat", headers=HEADERS, json={"message": "React vs Vue"}).json()
second = requests.post(
    f"{BASE}/chat",
    headers=HEADERS,
    json={"message": "Et pour Vue ?", "thread_id": first["thread_id"]},
).json()
```

---

## 14. Limites

Voir [LIMITS](./LIMITS.md). Points principaux :

- corps 10 Ko ;
- `/chat` 500 caractères ;
- `/search` 30 résultats ;
- `/rag/search` 10 résultats ;
- `/deepsearch` 15 sources ;
- rate limit selon le plan ;
- concurrence 2/6/16.

---

## 15. Feedback qualité (`POST /feedback`)

Chaque réponse `/chat` et `/deepsearch` expose un `request_id` (corps JSON, trame
`done` du SSE, en-tête `X-Request-ID`). Il sert à noter la réponse sans jamais
transmettre la question ni la réponse.

```json
{
  "request_id": "6f2c0d1e9a4b8c37",
  "message_id": "…",
  "rating": "down",
  "reason": "off_topic",
  "comment": "note libre, session admin uniquement"
}
```

- `rating` : `up` ou `down`.
- `reason` (obligatoire pour `down`) : `off_topic`, `missing_source`, `wrong`,
  `refused`, `slow`, `other`.
- Une clé API ne peut noter que **ses propres appels** : le serveur vérifie
  `api_calls.client_id` (sinon `403`).
- Un seul vote par `(request_id, message_id)` : un doublon renvoie
  `{"ok": true, "duplicate": true}` sans erreur.
- Le champ `comment` est réservé à la session admin ; une clé API qui en envoie
  reçoit `422`.

Statuts : `200`, `401`, `403`, `404` (appel inconnu), `422`, `429`.

Les votes sont consultés et traités dans **Activité Premium > Feedback** (mots-clés,
sources utilisées, correction du chunk de corpus concerné).

---

## 16. Compatibilité et dépréciation

- Les chemins actuels (`/chat`, `/search`, `/rag/search`, `/deepsearch`, `/feedback`)
  restent stables : une rupture de contrat n'est pas introduite en place.
- Les champs de réponse sont **ajoutés**, pas retirés. Un client doit ignorer les
  champs qu'il ne connaît pas.
- Une évolution cassante est annoncée dans `CHANGELOG.md` au moins 90 jours avant,
  avec la marche à suivre. Si elle est inévitable, une nouvelle version majeure
  peut exposer un préfixe `/v2` en parallèle de l'ancien.
- Les versions publiées sont étiquetées `vX.Y.Z` ; `VERSION` et `/health`
  indiquent la version installée.
