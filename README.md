# NWS — WebSearch Agent

<p align="center"><img src="admin/img/nws-logo.png" alt="NWS" width="320"></p>

Agent IA de recherche web avec *function-calling*, routage par intention, sources
multiples, API authentifiée (jetons JWT + clés API) et panneau d'administration
complet (2FA). Conçu pour tourner **aussi bien sur une seule petite machine que
sur plusieurs instances**.

> **Deux modes, un seul code.** SQLite pour démarrer sans dépendance ; PostgreSQL
> + Redis pour monter en charge. Le mode se choisit par configuration.

---

## Sommaire

1. [Présentation](#1-présentation)
2. [Deux modes de déploiement](#2-deux-modes-de-déploiement)
3. [Démarrage rapide](#3-démarrage-rapide)
4. [Configuration](#4-configuration)
5. [Architecture](#5-architecture)
6. [API](#6-api)
7. [Administration](#7-administration)
8. [RAG, corpus et deepsearch](#8-rag-corpus-et-deepsearch)
9. [Tests et qualité](#9-tests-et-qualité)
10. [Migration Simple → Échelle](#10-migration-simple--échelle)
11. [Exploitation](#11-exploitation)
12. [Sécurité](#12-sécurité)
13. [Documentation](#13-documentation)
14. [Licence et documents légaux](#14-licence-et-documents-légaux)
15. [Contribuer](#15-contribuer)

---

## 1. Présentation

NWS est un service de recherche et d'assistance basé sur un LLM :

- **Agent avec outils** : le modèle choisit dynamiquement les sources et les
  outils (recherche web, extraction de contenu, RAG, datasets…).
- **Sources multiples** : moteurs de recherche, API spécialisées, corpus local.
- **API externe** : clés API par client, scopes (`read`, `write`, `admin`,
  `connector:read`, `mcp:tools`),
  plans et quotas configurables.
- **Jetons JWT** : flux *client credentials* (style OAuth2) et jetons signés.
- **Plug-ins et MCP** : connecteurs, serveurs MCP, skills ; catalogue visible
  en gratuit, permissions par app (scopes + allowlist).
- **Plug-ins code (v2)** : manifeste signé, exécution sandboxée, permissions et
  kill switch.
- **Panneau d'administration** : clients, clés, plans, sources, réglages,
  activité, export, 2FA.
- **Observabilité** : journal d'appels, métriques, alertes, santé des sources.
- **Deux modes de données** : SQLite (simple) ou PostgreSQL + Redis (échelle).

Le même dépôt et le même chemin de code servent les deux modes : seule la
configuration change.

---

## 2. Deux modes de déploiement

### 2.1 Comparaison

| | **Simple** (défaut) | **Échelle** |
|---|---|---|
| Persistance | **SQLite** | **PostgreSQL** |
| État partagé | mémoire du process | **Redis** |
| Workers | **1** | plusieurs (workers/instances) |
| Dépendances | aucune | PostgreSQL + Redis |
| Répartiteur de charge | inutile | recommandé |
| Cas d'usage | poste, PME, démo, faible charge | production, forte concurrence |

### 2.2 Comment le mode est choisi

Le mode est **déduit de l'environnement** (ou forcé par `NWS_MODE`) :

- `NWS_MODE=simple` ou aucune configuration → **SQLite + mémoire**, 1 worker.
- `NWS_MODE=scale` → exige `DATABASE_URL` (PostgreSQL) et `REDIS_URL`.

| Variable | Rôle | Défaut |
|---|---|---|
| `NWS_MODE` | `simple` ou `scale` | déduit |
| `DATABASE_URL` | PostgreSQL (`postgresql+asyncpg://…`) | SQLite `data/threads.db` |
| `REDIS_URL` | Redis (`redis://…`) | absent |
| `WEB_CONCURRENCY` | workers par instance | `1` |
| `NWS_INSTANCE_COUNT` | nombre d'instances | `1` |

### 2.3 Ce qui est partagé en mode Échelle

Via **Redis** :

- le **rate limiting** (fenêtre glissante atomique) ;
- la **concurrence** (sémaphore global et par client) ;
- le **cache** de résultats ;
- les **sessions admin** ;
- le **leader lock** : les tâches de fond (alertes, agrégation, purge) ne
  s'exécutent que sur **une seule** instance.

Via **PostgreSQL** : threads, messages, clients, journaux clients.

> **Non partagé (assumé)** : le journal d'appels `api_calls` et les métriques
> restent en **SQLite local par instance**. La vue activité est donc par worker,
> pas agrégée globalement. Voir `docs-users/OBSERVABILITY.md`.

### 2.4 Garde-fou

Si plusieurs workers/instances sont configurés **sans** PostgreSQL + Redis,
l'application **refuse de démarrer** avec un message explicite. Objectif : éviter
des quotas multipliés par le nombre de workers et des sessions perdues.

---

## 3. Démarrage rapide

### 3.1 Docker Compose (Simple, recommandé)

```bash
# Depuis l'archive de release fournie par l'éditeur :
tar xzf nws-<version>.tar.gz
cd NWS
./install.sh
```

Vérification :

```bash
curl http://localhost:4500/health
```

### 3.2 Manuel (venv)

```bash
tar xzf nws-<version>.tar.gz
cd NWS
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.lock.txt
cp .env.example .env
# Éditez .env
uvicorn server:app --host 127.0.0.1 --port 4500 --loop uvloop --http httptools
```

### 3.3 Installation automatique

```bash
chmod +x install.sh && ./install.sh
```

### 3.4 Mode Échelle

Fournissez PostgreSQL et Redis (même machine ou hôtes séparés), puis :

```bash
NWS_MODE=scale
DATABASE_URL=postgresql+asyncpg://<user>:<password>@<db-host>:5432/<db>
REDIS_URL=redis://:<password>@<redis-host>:6379/0
WEB_CONCURRENCY=4
```

Lancez plusieurs workers (`uvicorn --workers N`) ou plusieurs instances derrière
un répartiteur de charge. Vérifiez ensuite `/health` et une opération simple
(création de thread, appel API).

> Exemple minimal de services externes (à adapter) :

```yaml
services:
  db:
    image: postgres:17
    environment:
      POSTGRES_USER: <user>
      POSTGRES_PASSWORD: <password>
      POSTGRES_DB: <db>
    volumes:
      - pgdata:/var/lib/postgresql/data
  cache:
    image: redis:7
    command: ["redis-server", "--requirepass", "<password>"]
volumes:
  pgdata:
```

> La base PostgreSQL doit être créée en **UTF-8** (encodage serveur UTF8).

---

## 4. Configuration

### 4.1 Où vit la configuration

| Source | Rôle |
|---|---|
| `.env` | configuration de déploiement (non versionnée) |
| variables d'environnement | injectées par Docker/systemd/le shell |
| `data/.env` | réglages runtime écrits par l'UI admin |
| `data/settings.json` | réglages persistants et coffre de clés |
| `.env.example` | modèle documenté, valeurs factices |

Précédence : `data/.env` > environnement du conteneur > `.env` racine.

### 4.2 Variables principales

| Variable | Rôle |
|---|---|
| `PROVIDER` | fournisseur LLM (`deepseek`, `openrouter`, …) |
| `OPENCODE_API_KEY` / `DEEPSEEK_API_KEY` / `OPENROUTER_API_KEY` | clés fournisseur |
| `SEARXNG_URL` | URL de l'instance SearXNG |
| `ADMIN_USER` / `ADMIN_PASSWORD_HASH` | compte admin (hash Argon2id) |
| `ADMIN_TOTP_SECRET` | secret 2FA (recommandé) |
| `ENVIRONMENT` | `development` ou `production` |
| `PUBLIC_DOCS` | expose `/docs` publiquement |
| `CORS_ORIGINS` | origines navigateur autorisées |
| `PUBLIC_BASE_URL` | URL publique (liens de partage) |
| `API_CALLS_DB` | chemin du journal d'appels (SQLite local) |
| `NWS_MODE` / `DATABASE_URL` / `REDIS_URL` | voir §2 |
| `WEB_CONCURRENCY` | nombre de workers |

> **Ne commitez jamais** de clé, mot de passe ou secret. Utilisez `.env`
> (ignoré par git) ou les variables d'environnement de votre plateforme.

### 4.3 Providers et modèles

Le fournisseur et les modèles se règlent dans `.env` et/ou dans l'UI admin.
Le catalogue de modèles, les tiers et les budgets sont décrits dans
`docs-users/MODELS.md`.

---

## 5. Architecture

### 5.1 Composants

```
Client / App
   │  HTTP + clé API / JWT
   ▼
FastAPI (server.py)
   ├── routes/ (api, auth, admin, oauth, rag, deepsearch…)
   ├── agent.py (boucle LLM + outils)
   ├── sources/ (recherche, extraction, corpus)
   ├── core/ (cache, concurrence, monitoring, settings…)
   └── infra/ (mode, db, redis, state, locks)
        │
        ├── SQLite (Simple) ou PostgreSQL (Échelle)
        └── Redis (Échelle : état partagé)
```

### 5.2 Cycle d'une requête (simplifié)

1. Authentification (clé API / JWT / session admin).
2. Rate limiting (mémoire en Simple, Redis en Échelle).
3. Réservation d'un slot de concurrence.
4. Agent : le LLM choisit les outils, les sources répondent.
5. Journalisation de l'appel (métadonnées, pas de contenu).
6. Réponse (JSON ou flux SSE).

### 5.3 Modèle de données

- `threads`, `messages` : conversations.
- `clients`, `client_logs` : clés API, plans, journaux par client.
- `api_calls`, `api_spans`, `api_meta` : journal d'appels (SQLite local).
- métriques : compteurs en mémoire + snapshots SQLite (locaux).

### 5.4 Montée en charge

L'application est **sans état** côté HTTP : tout l'état partagé est dans
PostgreSQL et Redis. On peut donc ajouter des workers/instances derrière un
répartiteur de charge sans sticky sessions. Les tâches de fond sont protégées par
un **leader lock** pour ne pas s'exécuter en double.

---

## 6. API

### 6.1 Authentification

- **Clé API** : en-tête `X-API-Key` (ou `Authorization: Bearer <clé>`).
- **Jetons JWT** : flux *client credentials* (style OAuth2), jetons signés, scopes.
- **Admin** : session (`admin_session`) + CSRF pour les mutations.

### 6.2 Endpoints principaux

| Méthode | Endpoint | Description |
|---|---|---|
| `POST` | `/chat` | Recherche conversationnelle (agent) |
| `GET` | `/search` | Recherche structurée multi-sources |
| `POST` | `/mcp` | Serveur MCP entrant (JSON-RPC 2.0) |
| `GET` | `/datasets` | Recherche de datasets publics |
| `GET` | `/threads` | Liste des conversations |
| `GET` | `/threads/{id}` | Détail d'une conversation |
| `DELETE` | `/threads/{id}` | Supprimer une conversation |
| `GET` | `/health` | Santé de l'application |
| `GET` | `/metrics` | Métriques détaillées |
| `GET` | `/admin` | Panneau d'administration |
| `GET` | `/docs` | OpenAPI (selon configuration) |

### 6.3 Exemples

```bash
# Santé
curl http://localhost:4500/health

# Chat (clé API)
curl -X POST http://localhost:4500/chat \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <votre-cle>" \
  -d '{"message":"Bonjour"}'

# Recherche
curl "http://localhost:4500/search?q=exemple" -H "X-API-Key: <votre-cle>"
```

### 6.4 Quotas et erreurs

- Dépassement de quota → **HTTP 429** avec `Retry-After`.
- Saturation de concurrence → **HTTP 429** (attente courte puis refus).
- Erreurs de fournisseur classées et renvoyées avec un message actionnable.

Les plans, scopes et limites sont détaillés dans `docs-users/CLIENTS_PLANS.md`
et `docs-users/LIMITS.md`.

---

## 7. Administration

Le panneau `/admin` permet de gérer :

- **clients / apps** : création, clés API, secrets, scopes, plans, quotas ;
  permissions par app (connecteurs et outils MCP autorisés) ;
- **sources** : grille de cartes + tiroir de détails, lecture seule (gratuit) ;
  pilotage complet en Premium (actions, pools de clés, routage) ;
- **plug-ins** : catalogue de connecteurs, serveurs MCP et skills ; visible en
  lecture seule en gratuit, installation et configuration en Premium ;
- **modèles** : modèle du chat, budgets/timeouts, test réel, état des
  providers, budget mensuel et alerte ;
- **développeur** : webhooks (URL, secret, événements, retries), logs
  (niveau/format/redaction/sampling), feature flags, clés & providers, limites,
  playground/inspecteur API, migrations et vacuum ;
- **données** : export JSON/CSV/Markdown, import, purge automatique,
  sauvegardes (téléchargement/restauration), vacuum ;
- **réglages** : modèle par défaut, apparence, confidentialité ;
- **activité** : appels, erreurs, latences (analyse complète tokens/coûts en Premium) ;
- **export** : conversations (JSON/CSV) ;
- **sécurité** : 2FA, sessions actives, déconnexion globale.

L'accès admin est protégé par mot de passe (Argon2id) et 2FA optionnelle mais
recommandée.

---

## 8. RAG, corpus et deepsearch

### Corpus

Le corpus **n'est pas inclus** dans le dépôt ni dans l'image. Deux options :

- **votre corpus** (gratuit) : copiez/montez vos fichiers dans `CORPUS_DIR` ;
- **corpus add-on** (**option payante**, sur devis) : artefact privé livré sous
  licence, synchronisé puis réindexé.

```bash
python scripts/corpus_sync.py --repo <depot> --corpus <base> --apply
```

L'index SQLite FTS5 est construit au premier accès (`ensure_index`). La base est
**read-only** ; les modifications passent par l'**overlay**. Voir
[`docs-users/CORPUS.md`](docs-users/CORPUS.md).

### RAG / recherche

- **RAG** : index BM25, couche modifiable, historique et tombstones. Voir
  [`docs-users/RAG_API.md`](docs-users/RAG_API.md).
- **Recherche web** : gratuite, page **Recherche** de l'admin via `GET /search`.
- **DeepSearch** : corpus + web + réponse citée, **Premium**. Voir
  [`docs-users/DEEPSEARCH.md`](docs-users/DEEPSEARCH.md).
- **Datasets** : recherche dans un catalogue public. Voir
  [`docs-users/DATASETS.md`](docs-users/DATASETS.md).

---

## 9. Tests et qualité

```bash
# Suite complète
pytest -q

# Documentation (garde-fous)
python scripts/gen_docs.py --check
```

La suite couvre l'API, l'authentification, les plans, la persistance, la
sécurité, l'hygiène de release et la cohérence documentaire. Elle doit rester
verte dans les deux modes.

> Les tests utilisent des bases temporaires (SQLite) et n'écrivent jamais dans
> les données de production.

---

## 10. Migration Simple → Échelle

Pour passer de SQLite à PostgreSQL sans perdre les données :

```bash
# 1. arrêter l'application
# 2. sauvegarder les bases SQLite (copie de data/*.db)
python scripts/migrate_simple_to_scale.py --database-url "$DATABASE_URL"

# 3. basculer l'environnement
#    NWS_MODE=scale, DATABASE_URL, REDIS_URL
# 4. redémarrer
```

- Migration **idempotente** (upsert par clé primaire).
- Options : `--dry-run`, `--force` (destination non vide), `--batch-size`.
- Vérifie les `COUNT(*)` source/destination.
- **SQLite est conservé** comme sauvegarde, jamais supprimé.
- `api_calls` et métriques restent locaux (SQLite par instance).

Voir `docs-users/MIGRATIONS.md`.

---

## 11. Exploitation

### Santé

```bash
curl http://localhost:4500/health
```

### Logs

```bash
docker compose logs -f
# ou
journalctl -u websearch-agent -f
```

Les logs applicatifs sont aussi écrits en **JSONL structuré** dans
`data/logs/`. Le format, la redaction des PII, le niveau et les feature flags
se règlent dans **Paramètres → Développeur** ; les secrets restent toujours
masqués, même quand la redaction des PII est désactivée.

### Sauvegarde / restauration

```bash
./backup.sh /tmp/backup
./restore.sh /tmp/backup.tar.gz
```

En mode Échelle, sauvegardez aussi PostgreSQL (`pg_dump`) et, si nécessaire,
Redis (selon usage). Les bases SQLite locales (journal/métriques) peuvent être
sauvegardées séparément.

### Mise à jour

```bash
git pull --ff-only
./scripts/upgrade.sh   # sauvegarde + migrations + redémarrage + health
```

Rollback : `./scripts/rollback.sh <archive>`.

### Dépannage rapide

| Symptôme | Piste |
|---|---|
| Refus de démarrer en Échelle | `DATABASE_URL` PostgreSQL + `REDIS_URL` présents ? |
| 429 fréquents | quotas/plans ou concurrence ; vérifier `Retry-After` |
| Erreurs de base | encodage UTF-8, migrations, connectivité |
| Lent/instable | charge, connexions, limites du fournisseur LLM |

Voir `docs-users/TROUBLESHOOT.md`.

---

## 12. Sécurité

- Secrets **uniquement** via `.env`/environnement ; jamais dans le dépôt.
- Clés API **hachées** en base ; secrets jamais renvoyés après création.
- Mots de passe admin **Argon2id** ; 2FA recommandée.
- Rate limiting par client et par IP ; concurrence bornée.
- Permissions par app : scopes `connector:read` / `mcp:tools` **et** allowlist
  de connecteurs/outils MCP ; `tools/list` ne montre que ce qui est autorisé.
- Journalisation **sans contenu** (prompts/réponses exclus) ; secrets toujours
  masqués.
- En production : TLS terminé par un reverse proxy, port applicatif non exposé,
  docs restreintes, CORS explicite.
- IP client non usurpable : `X-Forwarded-For` n'est accepté que des proxys listés
  (`FORWARDED_ALLOW_IPS`) et le port applicatif est publié sur `127.0.0.1` par défaut.
- Réglages d'environnement restreints : les clés d'authentification et de sécurité
  ne sont pas modifiables depuis l'interface ; elles passent par leurs écrans dédiés.
- Sauvegardes cohérentes des bases SQLite (WAL inclus) dans `data/backups/`.
- Dépendances épinglées et auditées (`pip-audit` : aucune vulnérabilité connue
  au 2026-12-13).

---

## 13. Documentation

Index complet : [`docs-users/README.md`](docs-users/README.md).

| Document | Contenu |
|---|---|
| [docs-users/QUICKSTART.md](docs-users/QUICKSTART.md) | Démarrage express |
| [docs-users/INSTALL.md](docs-users/INSTALL.md) | Installation |
| [docs-users/DEPLOYMENT.md](docs-users/DEPLOYMENT.md) | Déploiement, modes, maintenance |
| [docs-users/CONFIGURATION.md](docs-users/CONFIGURATION.md) | Toutes les variables |
| [docs-users/ARCHITECTURE.md](docs-users/ARCHITECTURE.md) | Architecture technique |
| [docs-users/API.md](docs-users/API.md) | Intégration API |
| [docs-users/OAUTH.md](docs-users/OAUTH.md) | Jetons JWT (style OAuth2) |
| [docs-users/MCP.md](docs-users/MCP.md) | Serveur MCP et connecteurs |
| [docs-users/PLUGINS.md](docs-users/PLUGINS.md) | Catalogue de plug-ins et permissions |
| [docs-users/MODULES.md](docs-users/MODULES.md) | Modules métier |
| [docs-users/DEVELOPER.md](docs-users/DEVELOPER.md) | Réglages développeur |
| [docs-users/DATA.md](docs-users/DATA.md) | Données, export, purge |
| [docs-users/DANGER.md](docs-users/DANGER.md) | Zone danger |
| [docs-users/CLIENTS_PLANS.md](docs-users/CLIENTS_PLANS.md) | Clients, scopes, plans |
| [docs-users/LIMITS.md](docs-users/LIMITS.md) | Quotas et concurrence |
| [docs-users/SECURITY.md](docs-users/SECURITY.md) | Sécurité |
| [docs-users/PRIVACY.md](docs-users/PRIVACY.md) | Données et rétention |
| [docs-users/OBSERVABILITY.md](docs-users/OBSERVABILITY.md) | Journal, métriques, alertes |
| [docs-users/SEARCH_SOURCES.md](docs-users/SEARCH_SOURCES.md) | Sources et routage |
| [docs-users/CORPUS.md](docs-users/CORPUS.md) | Corpus et RAG |
| [docs-users/DEEPSEARCH.md](docs-users/DEEPSEARCH.md) | Deepsearch |
| [docs-users/DATASETS.md](docs-users/DATASETS.md) | Datasets |
| [docs-users/MODELS.md](docs-users/MODELS.md) | Modèles et tiers |
| [docs-users/MIGRATIONS.md](docs-users/MIGRATIONS.md) | Schémas et migrations |
| [docs-users/SCRIPTS.md](docs-users/SCRIPTS.md) | Scripts d'exploitation |
| [docs-users/TROUBLESHOOT.md](docs-users/TROUBLESHOOT.md) | Dépannage |
| [docs-users/FAQ.md](docs-users/FAQ.md) | Questions fréquentes |

Spécification de montée en charge (dimensionnement, décisions) :
[`SCALING.md`](SCALING.md).

---

## 14. Licence et documents légaux

- [LICENSE](LICENSE)
- [EULA.md](EULA.md)
- [THIRD_PARTY.md](THIRD_PARTY.md)
- [CHANGELOG.md](CHANGELOG.md)

---

## 15. Contribuer

1. Créez une branche dédiée.
2. Gardez la suite `pytest` verte et les garde-fous documentaires à jour.
3. Ne commitez aucun secret ni donnée d'infrastructure.
4. Décrivez les changements de schéma et de configuration dans la doc.

Voir [docs-users/CONTRIBUTING.md](docs-users/CONTRIBUTING.md).
