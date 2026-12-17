# MCP & CONNECTEURS — Intégrations entrantes et sortantes

> Voir aussi : [API](./API.md), [OAUTH](./OAUTH.md), [WEBHOOKS](./WEBHOOKS.md), [SECURITY](./SECURITY.md)

---

## 1. Principe

NWS expose deux familles d'intégrations :

- **Entrantes** : une app tierce se connecte à NWS (MCP, API REST, webhooks).
- **Sortantes** : NWS se connecte à un service externe (Notion, GitHub, GitLab…).

Aucun code tiers n'est exécuté. Les connecteurs sont déclaratifs (URL, méthode,
en-têtes) et les skills sont des prompts.

---

## 2. Serveur MCP

### Endpoint

```http
POST /mcp
Authorization: Bearer ws_...
Content-Type: application/json
```

Le serveur parle **JSON-RPC 2.0**. Auth : clé API `ws_...` ou jeton JWT, scope
`read`. Rate-limit par client.

### Brancher une application en 5 étapes

1. **Créer l'application** : Admin → **Apps** → nouvelle app (nom, plan).
   Copier la clé API `ws_...` (affichée une seule fois) et le secret `cs_...`.
2. **Donner les scopes** (Apps → **Scopes & restrictions**) :
   - `read` — **obligatoire** pour `/mcp` ;
   - `connector:read` — pour `connector_search` ;
   - `mcp:tools` — pour `mcp_list_tools` et `mcp_call`.
3. **Régler les restrictions** :
   - `allowed_plugins` : `*` ou liste d'identifiants de connecteurs / serveurs MCP ;
   - `allowed_tools` : vide = tous les outils des serveurs autorisés ; sinon
     `serveur:outil`, `serveur:*` ou `*`.
4. **Vérifier le plan et la licence** : `deepsearch` exige une licence
   d'instance premium active, un plan `standard` ou `unlimited` et la
   fonctionnalité activée. Les connecteurs premium dépendent aussi de la licence.
5. **Configurer le client MCP** : URL `https://<domaine>/mcp`, en-tête
   `Authorization: Bearer ws_...` (ou `X-API-Key`), transport HTTP JSON-RPC
   (pas de SSE côté serveur).

#### Exemple de configuration client

```json
{
  "mcpServers": {
    "nws": {
      "type": "http",
      "url": "https://votre-instance/mcp",
      "headers": {
        "Authorization": "Bearer ws_votre_cle"
      }
    }
  }
}
```

Selon le client MCP, les clés peuvent être `transport: "http"`, `url` et
`headers` ; l'essentiel est l'URL `/mcp` et l'en-tête d'authentification.

### Handshake et appels

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"mon-app","version":"1.0"}}}
{"jsonrpc":"2.0","method":"notifications/initialized","params":{}}
{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"search","arguments":{"query":"actualite IA","max_results":5}}}
```

Les réponses sont des objets JSON (pas de flux SSE). Le résultat d'un outil
est dans `result.content[0].text`.

### Méthodes

| Méthode | Rôle |
|---|---|
| `initialize` | Négociation (protocolVersion, capabilities) |
| `notifications/initialized` | Acquittement (202) |
| `ping` | Santé |
| `tools/list` | Liste des outils |
| `tools/call` | Appel d'un outil |

### Outils

| Outil | Paramètres | Résultat |
|---|---|---|
| `search` | `query`, `max_results` | Recherche web (sources + fusion) |
| `corpus_search` | `query`, `limit` | Recherche dans le corpus |
| `connector_search` | `connector`, `query`, `limit` | Recherche via un connecteur installé |
| `mcp_list_tools` | `server` | Outils d'un serveur MCP distant installé |
| `mcp_call` | `server`, `tool`, `arguments` | Appel d'un outil MCP distant |
| `deepsearch` | `question`, `max_sources` | Recherche consolidée + synthèse citée |

> `deepsearch` exige une licence d'instance premium active, un plan
> `standard`/`unlimited` et la fonctionnalité activée. Sans cela, l'outil
> n'apparaît pas dans `tools/list`.

### Exemple

```bash
curl -s -X POST https://votre-instance/mcp \
  -H "Authorization: Bearer ws_..." \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

```json
{"jsonrpc":"2.0","id":1,"result":{"tools":[{"name":"search", "...": "..."}]}}
```

### Réponse d'un outil

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "result": {
    "content": [{"type": "text", "text": "{\"results\": [...]}"}],
    "isError": false
  }
}
```

### Dépannage MCP

| Symptôme | Cause probable | Solution |
|---|---|---|
| `401` | clé absente ou invalide | vérifier `Authorization: Bearer ws_...` ou `X-API-Key` |
| `403 Scope insuffisant` | scope manquant | ajouter `read` (obligatoire), `connector:read` ou `mcp:tools` |
| Outil absent de `tools/list` | scope, plugin désactivé ou allowlist | activer le plugin, ajouter le scope, ajuster `allowed_plugins` / `allowed_tools` |
| `connector_search` refusé | connecteur non installé/désactivé ou non autorisé | installer/activer le connecteur, l'ajouter dans `allowed_plugins`, scope `connector:read` |
| `deepsearch` absent | licence, plan ou fonctionnalité | activer la licence premium, plan `standard`/`unlimited`, vérifier la feature |
| `mcp_list_tools` / `mcp_call` refusé | scope `mcp:tools` ou serveur non autorisé | ajouter le scope, installer le serveur MCP, autoriser le plugin/outil |
| Réponse illisible / client en attente de SSE | client SSE strict | NWS répond en JSON ; utiliser un client HTTP JSON-RPC |
| `isError: true` | erreur d'outil | lire le message dans `content[0].text` |

---

## 3. Connecteurs

Les connecteurs s'installent dans **Paramètres → Plug-ins**. Chaque entrée
déclare ses champs (clé API, URL), son état et ses permissions.

| Connecteur | Test | Recherche |
|---|---|---|
| Notion | `GET /v1/users/me` | `POST /v1/search` |
| GitHub | `GET /user` | `GET /search/repositories` |
| GitLab | `GET /api/v4/user` | `GET /api/v4/search?scope=projects` |
| Slack | `POST /auth.test` | — |
| Google Drive | `GET /drive/v3/about` | `GET /drive/v3/files` (OAuth2 refresh) |
| Gmail | `GET /gmail/v1/users/me/profile` | `GET /gmail/v1/users/me/messages` (OAuth2 refresh) |
| PostgreSQL | `SELECT 1` (psycopg) | `SELECT`/`WITH` en lecture seule |
| MySQL | `SELECT 1` (pymysql) | `SELECT`/`WITH` en lecture seule |
| SQLite | `SELECT 1` | `SELECT`/`WITH` en lecture seule |
| Redis | `PING` | `SCAN` + lecture de clés |
| S3 / MinIO | `ListBuckets` (boto3) | `ListObjectsV2` + aperçu d'objet |
| Elasticsearch | `GET /` | `GET /_search` |
| Qdrant | `GET /collections` | scroll/full-text ou vecteur via embeddings |
| n8n / Zapier / Make | Validation de l'URL de webhook | — |
| MCP distant / Docker / Kubernetes / Playwright / Sequential Thinking | `initialize` + `tools/list` | via `mcp_list_tools` / `mcp_call` |

Les serveurs **MCP Docker, Kubernetes, Playwright et Sequential Thinking** se
connectent via un **endpoint HTTP** fourni par le client. NWS ne lance pas de
processus local : il relaie les appels (`mcp_list_tools`, `mcp_call`).

### Requêtes de données en lecture

Pour PostgreSQL, MySQL et SQLite, la requête passée à `connector_search` doit
être un `SELECT` ou un `WITH` :

```json
{"name": "connector_search",
 "arguments": {"connector": "postgresql", "query": "SELECT id, name FROM clients LIMIT 5"}}
```

- transaction **read-only** (PostgreSQL, MySQL) ou `PRAGMA query_only` (SQLite) ;
- une seule instruction, pas de `;` multiple ;
- maximum 10 lignes, valeurs tronquées ;
- timeout court et erreurs explicites.

Redis accepte une recherche de clés (`SCAN` avec le motif) et renvoie le type et
la valeur des clés trouvées. S3/MinIO liste les objets du bucket et peut joindre
un aperçu (4 Ko) d'une clé exacte.

### OAuth2 Google (Drive, Gmail)

Deux modes :

1. **Access token** : champ « Jeton OAuth ».
2. **Refresh token** : renseigner `client_id`, `client_secret` et
   `refresh_token` ; NWS obtient et renouvelle l'access token automatiquement
   (cache jusqu'à expiration).

Le refresh token est prioritaire s'il est configuré.

### Qdrant

- Avec `collection` seule : `scroll` + filtre plein-texte sur `text_field`
  (défaut `text`), avec repli local si l'index n'existe pas.
- Avec `embedding_url` + `embedding_model` : la requête est vectorisée via une
  API OpenAI-compatible `/embeddings`, puis `points/search` est appelé.

### Installer un connecteur

1. Ouvrir **Paramètres → Plug-ins**.
2. Cliquer sur **Installer** à côté du connecteur.
3. Renseigner la clé API (stockée dans `settings.json`, jamais renvoyée en clair).
4. Cliquer sur **Tester** : NWS effectue un appel réel avec timeout court et
   garde-fou SSRF.
5. Activer/désactiver le connecteur à tout moment.

### Utiliser un connecteur via MCP

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tools/call",
  "params": {
    "name": "connector_search",
    "arguments": {"connector": "github", "query": "nws", "limit": 5}
  }
}
```

Le connecteur doit être **installé et activé**. Sinon, le résultat renvoie
`isError: true`.

### Permissions par application

Chaque app dispose de deux niveaux de contrôle, modifiables dans
**Apps → Scopes & restrictions** :

1. **Scopes** : `connector:read` pour les connecteurs, `mcp:tools` pour les
   serveurs MCP distants. Sans le scope, l'outil est refusé.
2. **Allowlist** : `allowed_plugins` liste les identifiants de connecteurs et
   serveurs MCP autorisés (`*` = tous). Une liste vide refuse tout.
   `allowed_tools` peut restreindre les outils d'un serveur MCP
   (`serveur:outil`, `serveur:*`).

`tools/list` ne renvoie que les outils réellement autorisés pour l'app.
Un appel hors allowlist retourne `isError: true` avec un message explicite.
Chaque appel est journalisé dans les logs de l'app.

---

## 4. Sécurité

- Auth obligatoire pour `/mcp` (clé API ou JWT), scope `read`.
- Scopes dédiés `connector:read` et `mcp:tools`, allowlist de plug-ins et
  d'outils par application.
- Rate-limit par client, quotas et audit des appels d'outils.
- Connecteurs : URL validée contre le SSRF, timeout 8 s, redirections refusées.
- Secrets : stockés dans `settings.json` (0600), masqués dans l'API.
- Aucun code tiers exécuté ; les skills sont des prompts.
- Les appels sortants ne sont jamais déclenchés par un simple « test » de
  webhook (n8n/Zapier/Make) : seule l'URL est validée.

---

## 5. Skills à la demande

Skills disponibles : `skill-resume`, `skill-extraction`, `skill-veille`,
`skill-rag`, `skill-reports`, `skill-translation`.

1. Installer le skill dans **Paramètres → Plug-ins**.
2. L'appeler sur un tour de chat :

```json
POST /chat
{"message": "Résume ce document", "skill": "skill-resume"}
```

Le prompt du skill est ajouté au système pour ce tour. `400` si le skill est
inconnu, `403` s'il n'est pas installé ou désactivé.

---

## 6. Limites connues

- MCP : transport HTTP JSON-RPC (pas de SSE côté serveur).
- `mcp-local` : le catalogue mentionne « stdio », mais NWS ne lance pas de
  processus local ; fournir un endpoint MCP HTTP.
- Google Drive / Gmail : jeton OAuth fourni par le client ; le flux de
  consentement OAuth2 n'est pas intégré.
- Docker/Kubernetes/Playwright/Sequential : nécessitent un endpoint MCP HTTP
  fourni par le client.
- `deepsearch` et les connecteurs Premium dépendent de la licence et du budget
  LLM.
