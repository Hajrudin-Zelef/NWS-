# CLIENTS_PLANS — Clients, clés, scopes et plans

> Voir aussi : [OAUTH](./OAUTH.md), [LIMITS](./LIMITS.md), [API](./API.md)

---

## 1. Clients API

Un client représente une application autorisée.

Chaque client possède :

- un `id` ;
- un nom ;
- une clé API `ws_...` ;
- un secret `cs_...` ;
- des scopes ;
- un plan ;
- un rate limit éventuel ;
- un état actif/inactif ;
- des statistiques et un journal.

Les secrets ne sont affichés **qu'à la création ou à la régénération**. Seuls les hashes SHA-256 sont stockés.

---

## 2. Création

Via l'admin :

```http
POST /admin/clients
Content-Type: application/json

{"name": "Mon application", "plan": "standard"}
```

La réponse contient la clé et le secret en clair, une seule fois.

Via le code, les fonctions de `clients.py` créent le client, génèrent les credentials et initialisent les scopes `read` et `write`.

---

## 3. Scopes

| Scope | Accès |
|---|---|
| `read` | `/search`, `/rag/*`, `/deepsearch`, lectures de threads, `/mcp` |
| `write` | `/chat`, suppression de thread |
| `admin` | Alternative à `read` pour `/metrics` |
| `connector:read` | Utiliser les connecteurs installés (`connector_search`) |
| `mcp:tools` | Appeler les serveurs MCP installés (`mcp_list_tools`, `mcp_call`) |

Les scopes effectifs sont lus en base. Le JWT ne fait que transporter l'identité ; il ne peut pas élargir les droits.

Un scope manquant produit `403 {"detail":"Scope insuffisant."}`.

Les scopes se modifient via `PUT /admin/clients/{id}/scopes` ; les
restrictions via `PUT /admin/clients/{id}/restrictions` (`allowed_models`,
`allowed_sources`, `allowed_plugins`, `allowed_tools`).

---

## 4. Plans

| Plan | Rate limit | Concurrence | Streaming | Deepsearch | Sources max | Tiers de modèles |
|---|---:|---:|---|---|---:|---|
| `basic` | 30/min | 2 | non | non | 3 | `eco` |
| `standard` | 300/min | 6 | oui | oui | 8 | `eco`, `standard` |
| `unlimited` | illimité | 16 | oui | oui | 15 | `eco`, `standard`, `high` |

- Plan par défaut : `basic`.
- Un `rate_limit` explicite sur le client prime sur celui du plan.
- Changer de plan réaligne le rate limit.
- Le tier `free` reste toujours autorisé, mais les modèles gratuits peuvent être indisponibles hors OpenCode.

### Licence d'instance premium

Les fonctions **premium** (`/rag/*`, `/deepsearch`, enrichissement corpus de
`/search`) exigent une **licence d'instance** `nws-prem-…` active, vérifiée
hors-ligne (Ed25519), **en plus** du plan du client :

- sans licence : `/rag/*` et `/deepsearch` → **`402 Premium requis`** ; les modes
  d'enrichissement `corpus`/`deep` sont **forcés `off`** ;
- avec licence : `/deepsearch` exige toujours un plan `standard`/`unlimited` ;
  `/rag/*` exige une clé client avec le scope `read`.

La clé privée de signature reste chez l'éditeur ; seule la clé publique est
configurée sur l'instance (`NWS_PREMIUM_PUBLIC_KEY`). Voir
[CONFIGURATION](./CONFIGURATION.md) et [DEEPSEARCH](./DEEPSEARCH.md).

---

## 5. Rate limiting

- Fenêtre glissante de 60 s.
- Plafond absolu : 10 000 requêtes par fenêtre.
- `rate_limit = 0` signifie illimité dans le cœur ; l'API admin exige actuellement une valeur ≥ 1.
- Les 429 de rate limit n'ajoutent pas `Retry-After` ; le délai est dans le message.
- Les 429 de concurrence ajoutent `Retry-After: 2`.

Endpoints concernés par le rate limit client :

- `/chat` ;
- `/search`.

Les autres endpoints ont leurs propres limites ou n'en ont pas (voir [LIMITS](./LIMITS.md)).

---

## 6. Concurrence

- Plafond global : 32 requêtes simultanées (configurable).
- Attente : 2 s avant refus.
- Plafond par client selon le plan.
- Appliqué à `/chat`, `/search` et `/deepsearch`.

En cas de saturation : `429` avec `Retry-After: 2`.

---

## 7. Gestion

| Action | Endpoint |
|---|---|
| Lister | `GET /admin/clients` |
| Détail | `GET /admin/clients/{id}` |
| Créer | `POST /admin/clients` |
| Changer de plan | `POST /admin/clients/{id}/plan` |
| Désactiver / activer | `POST /admin/clients/{id}/deactivate` / `activate` |
| Régénérer | `POST /admin/clients/{id}/regenerate` |
| Supprimer | `DELETE /admin/clients/{id}` |
| Scopes | `PUT /admin/clients/{id}/scopes` |
| Rate limit | `PUT /admin/clients/{id}/rate-limit` |
| Logs | `GET /admin/clients/{id}/logs` |
| Stats | `GET /admin/clients/{id}/stats` |
| Enrichissement | `POST /admin/clients/{id}/enrich` |

---

## 8. Enrichissement

Le mode d'enrichissement d'un client contrôle l'usage du corpus dans `/search` :

| Mode | Effet |
|---|---|
| `off` | Aucun enrichissement corpus |
| `corpus` | Ajout de résultats corpus |
| `deep` | Enrichissement corpus plus large |

Le réglage est stocké par client et appliqué dans la route `/search`.

> Sans licence d'instance premium, les modes `corpus` et `deep` sont ignorés et
> le mode effectif est `off`.

---

## 9. Journal client

La table `client_logs` contient :

- endpoint et méthode ;
- statut ;
- IP tronquée ;
- user-agent ;
- requête tronquée à 100 caractères ;
- outils et modèles utilisés ;
- temps de réponse ;
- indicateur de cache.

Ce journal est distinct du journal global `api_calls`.

---

## 10. Fonctions Premium Apps

Le socle (création, logs, plan, enrichissement, clés, activation/désactivation,
suppression) est identique en gratuit et en Premium. Le Premium ajoute :

| Fonction | Effet |
|---|---|
| **Analytique avancée** | Tokens, coût, latence p50/p95, erreurs, tendances 24 h / 7 j / 30 j, top modèles/sources, cache |
| **Scopes & restrictions** | Scopes `read` / `write` / `admin`, modèles et sources autorisés par app |
| **Quotas personnalisés** | Rate limit, concurrence et plafond quotidien par app |
| **Export & audit** | Export CSV/JSON des logs et historique des changements |

Les restrictions de modèles sont appliquées à `/chat` ; les restrictions de
sources à `/search`. Une sélection vide signifie « tout autorisé ».
