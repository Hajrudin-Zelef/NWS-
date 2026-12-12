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
| `deepsearch` | `question`, `max_sources` | Recherche consolidée + synthèse citée |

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
| n8n / Zapier / Make | Validation de l'URL de webhook | — |
| MCP distant | Validation de l'endpoint | — |

Les connecteurs **Google Drive, Gmail** et les bases de données
(PostgreSQL, MySQL, S3…) sont visibles dans le catalogue mais marqués
**« Bientôt »** : le flux OAuth2 / les pilotes seront ajoutés en v2.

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

---

## 4. Sécurité

- Auth obligatoire pour `/mcp` (clé API ou JWT), scope `read`.
- Rate-limit par client, quotas et audit.
- Connecteurs : URL validée contre le SSRF, timeout 8 s, redirections refusées.
- Secrets : stockés dans `settings.json` (0600), masqués dans l'API.
- Aucun code tiers exécuté ; les skills sont des prompts.
- Les appels sortants ne sont jamais déclenchés par un simple « test » de
  webhook (n8n/Zapier/Make) : seule l'URL est validée.

---

## 5. Limites connues

- MCP : transport HTTP JSON-RPC uniquement (pas de SSE dans cette version).
- Connecteurs OAuth2 (Google Drive, Gmail) : v2.
- Bases de données et MCP Docker/Kubernetes/Playwright : v2.
- `deepsearch` via MCP dépend de la licence Premium et du budget LLM.
