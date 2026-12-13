# NWS — Spécification de montée en charge (dual-mode)

> Version : 0.1 (brouillon de travail) — 2026-12-10
> Dépôt : `NWS` (base : WebSearch Agent 1.0.0)
> Cible de dimensionnement : **200 RPS / 200 requêtes simultanées**
> Machine de test de référence : **machine dédiée (à dimensionner)**

---

## 1. Objectif

Permettre à un client d'installer NWS dans deux configurations, **sans changer de
chemin de code** :

- **Simple** : SQLite + état en mémoire, **1 worker**, une seule machine.
- **Échelle** : PostgreSQL + Redis, **plusieurs workers et/ou instances**, derrière
  un répartiteur de charge.

Le mode est choisi par configuration (`.env` / variables d'environnement), jamais
codé en dur, et ne dépend jamais de l'infrastructure de l'éditeur. NWS doit
fonctionner chez un client mono-machine comme sur du cloud managé.

---

## 2. Non-objectifs

- Ne pas supprimer SQLite : il reste le backend du mode Simple.
- Ne pas imposer PostgreSQL/Redis : ce sont des options du mode Échelle.
- Ne pas dépendre d'un fournisseur LLM ou d'une infra spécifique : les backends
  se limitent à `DATABASE_URL` / `REDIS_URL`.

---

## 3. Principes directeurs

1. **Un seul chemin de code.** Aucune duplication `if mode == ...` dans la logique
   métier. Le mode ne fait que sélectionner des **adaptateurs** (stockage, état,
   verrous). Les routes et l'agent ignorent l'infrastructure.
2. **Configuration, pas de fork.** Tout se règle par variables d'environnement.
3. **Simple par défaut.** Sans configuration, NWS démarre comme aujourd'hui
   (SQLite + mémoire, 1 worker).
4. **Sûr par défaut.** Une configuration incohérente (plusieurs workers sans
   backends partagés) **empêche le démarrage** avec un message explicite.

---

## 4. Les deux modes

| Composant | Mode Simple | Mode Échelle |
|---|---|---|
| Persistance relationnelle | SQLite (`data/threads.db`, `metrics.db`, `api_calls.db`) | PostgreSQL |
| État partagé éphémère | Mémoire du process | Redis |
| Nombre de workers | **1** (obligatoire) | **N** (workers ou instances) |
| Répartiteur de charge | Inutile | nginx / LB externe (sticky non requis) |
| Tâches de fond | Exécutées par l'unique process | **Leader lock** (une seule instance) |
| Caches | LRU mémoire | Redis (TTL) |
| Rate limiting | dict en mémoire | Redis (fenêtre glissante) |
| Concurrence LLM | compteur asyncio local | sémaphore distribué Redis |
| Sessions admin | dict en mémoire | Redis (TTL) |

---

## 5. Sélection du mode

### 5.1 Variables d'environnement

| Variable | Rôle | Défaut |
|---|---|---|
| `NWS_MODE` | `simple` ou `scale` (explicite) | `simple` |
| `DATABASE_URL` | ex. `postgresql+asyncpg://user:pass@host:5432/nws` | vide (SQLite) |
| `REDIS_URL` | ex. `redis://host:6379/0` | vide |
| `WEB_CONCURRENCY` | nb de workers uvicorn/gunicorn | `1` |
| `NWS_INSTANCE_COUNT` | nb d'instances totales (multi-hôtes) | `1` |
| `NWS_SHARED_STATE` | `auto` / `on` / `off` (forçage) | `auto` |

### 5.2 Résolution (une seule fonction, ex. `infra/mode.py`)

```
mode = NWS_MODE explicite
   sinon : scale si DATABASE_URL postgres ET REDIS_URL présents, sinon simple
```

La résolution expose un objet `Deployment` immuable :
`{mode, db_url, redis_url, workers, instances, is_shared}`.

### 5.3 Assistant de premier démarrage

Un assistant (CLI `python -m nws.setup`, ou étape de `install.sh`) demande :

1. Mode : **Simple** (recommandé pour démarrer) ou **Échelle**.
2. Si Échelle : `DATABASE_URL`, `REDIS_URL`, nombre de workers/instances.
3. Écrit `.env` (permissions 600) et **valide la connectivité** (ping DB + Redis)
   avant de terminer.

L'assistant ne remplace pas `.env` : il l'enrichit, et les variables gardent la
priorité pour les déploiements automatisés.

---

## 6. Couche de persistance — SQLAlchemy async

### 6.1 État actuel (à porter)

Toutes les bases sont aujourd'hui en SQLite, avec des connexions `sqlite3`
synchrones et des placeholders `?`.

| Donnée | Fichier actuel | Module |
|---|---|---|
| Threads + messages | `data/threads.db` | `threads.py` |
| Clients, clés, plans, logs client | `data/threads.db` (même fichier) | `clients.py` |
| Métriques | `data/metrics.db` | `core/monitoring.py` |
| Journal d'appels API / activité | `data/api_calls.db` | `core/api_calls.py` |
| Index corpus (lecture seule) | `data/corpus.sqlite` | `sources/corpus.py`, `routes/chunk.py` |
| Réglages runtime | `data/settings.json` | `core/settings.py` |

> **Détail important** : `threads.py` et `clients.py` pointent vers la **même**
> base via `THREADS_DB_PATH`. Le portage doit conserver cette cohérence.

### 6.2 Cible

- **SQLAlchemy async** :
  - Simple : `sqlite+aiosqlite:///...`
  - Échelle : `postgresql+asyncpg://...`
- Une couche `repositories/` par domaine (`threads`, `clients`, `metrics`,
  `api_calls`) ; les routes n'appellent que les repositories.
- **Migrations** : Alembic en mode Échelle. En mode Simple, conserver la création
  de schéma actuelle (`_init_schema`) ou générer les mêmes tables via Alembic avec
  le dialecte SQLite (recommandé pour unifier).

### 6.3 Points d'attention du portage

- Placeholders : `?` (SQLite) → `:param` (SQLAlchemy). Ne pas interpoler de SQL.
- Types : `REAL` (timestamps epoch) → `Double`/`Numeric` ; `TEXT` → `Text` ;
  `CHECK(role IN ...)` conservé.
- `PRAGMA` (WAL, busy_timeout, mmap) : uniquement SQLite → à appliquer dans un
  événement `connect` conditionnel au dialecte.
- Concurrence d'écriture : SQLite sérialise les écritures (WAL). En mode Simple,
  garder un **unique writer** (déjà le cas) ; en Échelle, Postgres gère.
- `settings.json` : fichier local en Simple. En Échelle, le rendre partagé
  (table `settings` ou Redis) pour que tous les workers voient la même config.

### 6.4 Corpus

L'index corpus reste un **artefact SQLite en lecture seule**, monté dans chaque
instance (volume partagé ou objet téléchargé au démarrage). Il ne devient **pas**
Postgres : c'est une donnée de build, pas un état transactionnel.

---

## 7. État partagé éphémère — Redis

| Besoin | Simple (process) | Échelle (Redis) | Code actuel |
|---|---|---|---|
| Rate limit API | `dict[str, deque]` | fenêtre glissante (ZSET) | `routes/rate_limit.py` |
| Tentatives de login | `dict` | hash Redis | `routes/auth.py` (`_login_attempts`) |
| Sessions admin | `dict _sessions` | clé Redis + TTL | `routes/auth.py` (`_sessions`) |
| Concurrence LLM globale | `_Counter` asyncio | sémaphore distribué | `core/concurrency.py` |
| Concurrence par client | `_Counter` | sémaphore par client | `core/concurrency.py` |
| Cache résultats | `OrderedDict` LRU | Redis TTL + LRU | `core/cache.py` |
| Leader lock | trivial (1 process) | `SET NX PX` + renouvellement | `core/alerts.py`, `core/activity_rollup.py`, `server.py` |

**Interface unique** `StateStore` :
`rate_limit.allow(key, max, window)`, `concurrency.acquire/release`,
`cache.get/set`, `session.create/validate`, `leader.acquire/renew/release`.

Deux implémentations : `MemoryStateStore` (Simple) et `RedisStateStore` (Échelle).
Le mode Échelle est le seul à bénéficier de la coordination entre workers.

> Le **rate limit** et la **concurrence** sont les deux états dont le partage est
> critique : sans Redis, N workers multiplient les quotas par N (et la limite
> LLM globale devient N × `MAX_CONCURRENT_LLM`).

---

## 8. Garde-fou au démarrage

Règle exacte :

```
workers_effectifs = WEB_CONCURRENCY × NWS_INSTANCE_COUNT
si workers_effectifs > 1 et NWS_MODE != "scale" :
    -> erreur fatale au démarrage (exit 1)
```

Message (exemple) :

```
NWS ne peut pas démarrer : 4 workers sont configurés mais le mode Simple
(SQLite + mémoire) ne partage pas l'état entre process.
Configurez le mode Échelle :
  NWS_MODE=scale
  DATABASE_URL=postgresql+asyncpg://...
  REDIS_URL=redis://...
ou repassez à WEB_CONCURRENCY=1.
```

Le contrôle s'exécute **avant** l'ouverture du port (dans `startup_event` ou le
point d'entrée), pour échouer vite et clairement.

---

## 9. Tâches de fond & leader lock

Boucles actuelles (dans `server.py` `startup_event`) :

- `_periodic_cleanup()` — purge périodique (sessions, rate history, caches).
- `core/alerts.run_loop()` — alertes (intervalle ~60 s).
- `core/activity_rollup.run_loop()` — agrégation d'activité (~900 s).
- Résumés de threads (`core/memory.maybe_summarize`) — déclenchés par requête,
  pas une boucle : pas de leader requis.
- Rafraîchissements éventuels (santé des sources, catalogue modèles) : à passer
  sous leader s'ils écrivent un état partagé.

**En mode Échelle**, chaque boucle s'exécute sous un verrou :

- Redis : `SET nws:lock:<nom> <token> NX PX <ttl>` + renouvellement périodique ;
  libération atomique (Lua compare-and-del).
- Repli PostgreSQL : `pg_try_advisory_lock(hashtext('nws:<nom>'))`.

Une instance qui n'obtient pas le verrou **saute** la boucle (pas d'erreur).

---

## 10. Déploiement Docker Compose

### 10.1 Mode Simple — `docker-compose.simple.yml`

- `websearch-agent` (1 worker), `searxng`, `nginx`.
- Volumes : `./data` (SQLite + settings + logs), `./corpus` (lecture seule).
- Aucun service Postgres/Redis.

### 10.2 Mode Échelle — `docker-compose.scale.yml`

- `websearch-agent` × N (ou `--workers N`), `postgres`, `redis`, `searxng`, `nginx`.
- `websearch-agent` en `depends_on` (healthcheck) de `postgres` et `redis`.
- Volumes : `pgdata`, `redisdata`, `./corpus` (lecture seule, partagé).
- `DATABASE_URL`, `REDIS_URL`, `WEB_CONCURRENCY`, `NWS_MODE=scale`.

### 10.3 Libellés de compatibilité

Conserver `docker-compose.yml` actuel (Simple) pour ne pas casser les installs
existantes, et ajouter `docker-compose.scale.yml` en surcouche.

---

## 11. Plan de portage (par étapes)

1. **Couche `infra/`** : `mode.py` (résolution), `db.py` (engine async),
   `redis.py`, `state.py` (StateStore), `locks.py` (leader).
2. **Repositories SQLAlchemy async** : `threads`, `clients`, `metrics`,
   `api_calls`. Tests de parité Simple (mêmes comportements qu'aujourd'hui).
3. **StateStore** : porter `rate_limit`, `concurrency`, `cache`, `sessions` sur
   l'interface ; implémentations Memory et Redis.
4. **Leader lock** : envelopper `_periodic_cleanup`, `alerts.run_loop`,
   `activity_rollup.run_loop`.
5. **Garde-fou + assistant** : résolution de mode, validation au démarrage,
   `nws.setup` / étape `install.sh`.
6. **Compose** : `docker-compose.simple.yml` (défaut) + `docker-compose.scale.yml`.
7. **Tests** : parité Simple + intégration multi-worker (scale, Redis/Postgres).
8. **Tests de charge** et rédaction du tableau de dimensionnement (§12).

Chaque étape doit laisser la suite de tests actuelle verte (`pytest`).

---

## 12. Dimensionnement — 200 RPS / 200 simultanées

### 12.1 Définitions

- **RPS** : requêtes HTTP terminées par seconde.
- **Concurrence** : requêtes en vol simultanément (pas des « users »).
- **Scénarios** :
  - **S1 — `/search`** : recherche + outils, **sans LLM** (I/O vers moteurs/sources).
  - **S2 — `/chat`** : agent avec LLM (dépend du fournisseur amont).
  - **S3 — `/health`** : plancher (surcharge de la pile HTTP).

> 200 RPS de **chat LLM** n'est pas pilotable par l'app seule : le débit est borné
> par le fournisseur et par `MAX_CONCURRENT_LLM`. Le dimensionnement distingue
> donc explicitement **capacité de l'app** (S1/S3) et **capacité LLM** (S2).

### 12.2 Méthode de test

- **Stub des amont** : remplacer SearXNG et le LLM par des stubs à latence fixe
  (ex. 20 ms / 200 ms) pour mesurer la capacité de NWS, pas celle des tiers.
- Outils : `k6` (scénarios) ou `wrk2`/`hey` (débit constant).
- Machine : **machine de test dédiée**.
- Mesures par palier : **p50 / p95 / p99**, taux d'erreur (429/5xx), débit réel,
  CPU %, RSS, connexions Postgres, ops Redis.

### 12.3 Matrice

| Scénario | RPS | Concurrence | Workers |
|---|---|---|---|
| S3 santé | 50 / 100 / 200 | 50 / 100 / 200 | 1, 2, 4 |
| S1 recherche | 50 / 100 / 200 | 50 / 100 / 200 | 1, 2, 4 |
| S2 chat (stub) | 10 / 25 / 50 | 10 / 25 / 50 | 2, 4 |

### 12.4 Résultats à documenter (à remplir après exécution)

| Mode | Workers | Scénario | RPS | p50 | p95 | p99 | Erreurs | CPU | RSS |
|---|---|---|---|---|---|---|---|---|---|
| Simple | 1 | S1 | ? | ? | ? | ? | ? | ? | ? |
| Échelle | 4 | S1 | 200 | ? | ? | ? | ? | ? | ? |
| ... | | | | | | | | | |

**Critères d'acceptation (mode Échelle) :**

- 200 RPS en S1 avec **p95 < 500 ms** et **< 1 % d'erreurs**.
- 200 requêtes simultanées en S1 sans OOM ni 5xx (429 acceptables uniquement si
  la limite de concurrence est atteinte **volontairement**, avec `Retry-After`).
- Le mode Simple documente son **point de saturation** (RPS max à p95 < 500 ms).

### 12.5 Dimensionnement recommandé (hypothèses à valider)

| Cible | Mode | App | PostgreSQL | Redis | Notes |
|---|---|---|---|---|---|
| ≤ 50 RPS S1 | Simple | 1 worker, 2 vCPU / 1 Go | — | — | SQLite WAL suffit |
| 200 RPS S1 | Échelle | 4 workers, 4 vCPU / 4 Go | 2 vCPU / 4 Go | 1 vCPU / 1 Go | LB devant |
| 200 concurrent S2 | Échelle | 4+ workers | 2 vCPU / 4 Go | 1 vCPU / 1 Go | borné par le LLM + `MAX_CONCURRENT_LLM` |

> Ces valeurs sont des **hypothèses de départ** : elles seront remplacées par les
> chiffres mesurés en §12.4. Le document final ne doit citer que des résultats
> de tests réels.

### 12.6 Limites structurelles à lever

- Plafond uvicorn : `UVICORN_LIMIT_CONCURRENCY` (défaut 400 dans l'image, ex-`--limit-concurrency 100`)
  → à mesurer en §12.4 ; répartir sur plusieurs workers au-delà.
- `MAX_CONCURRENT_LLM` (défaut **32**) est **global par process** : en Échelle,
  le rendre distribué (sémaphore Redis), sinon la limite devient N × 32.
- `RATE_MAX_ABSOLUTE` (défaut 10000) et la fenêtre 60 s : à revoir selon la cible.

---

## 13. Observabilité

- Exposer `/health` (existant) + `/ready` (DB + Redis joignables en Échelle).
- Métriques par worker : requêtes, 429, latence, taille des files de concurrence.
- En Échelle, agréger via Redis ou un endpoint dédié ; ne pas se fier aux
  compteurs en mémoire d'un seul worker.

---

## 14. Décisions ouvertes / risques

1. **`settings.json` partagé** : table Postgres, Redis, ou volume RW commun ?
   (impact : cohérence des réglages runtime entre workers).
2. **Métriques** : rester sur `metrics.db`/Postgres ou exposer Prometheus ?
3. **Corpus** : distribution de l'index (volume partagé vs artefact téléchargé).
4. **Migrations** : Alembic unique vs conserver `migrations/` maison pour SQLite.
5. **Effort de portage SQL** : ~19 fichiers utilisent `sqlite3` ; la réécriture
   en SQLAlchemy async est le gros du travail (risque de régression).
6. **Stockage des sessions admin** : Redis requis pour le multi-instance (le dict
   en mémoire actuel casse la persistance entre workers).

---

## 15. Critères d'acceptation de la spec

- [ ] Un seul code : aucun branchement d'infra dans les routes/agent.
- [ ] Mode Simple : démarre sans Postgres/Redis, 1 worker, toutes les fonctions.
- [ ] Mode Échelle : N workers, état cohérent (quotas, concurrence, sessions).
- [ ] Garde-fou : refus de démarrage explicite si workers > 1 sans backends.
- [ ] SQLite toujours supporté.
- [ ] Hôtes DB/Redis séparés possibles (seules les URL changent).
- [ ] Tâches de fond à instance unique (leader lock).
- [ ] Tableau de dimensionnement rempli par des tests de charge réels.

---

## 16. Migration Simple → Échelle (ajout)

Objectif : qu'un client en mode Simple (SQLite) puisse migrer vers PostgreSQL
sans repartir de zéro.

### Script `scripts/migrate_simple_to_scale.py`

- Source : bases SQLite locales (`data/threads.db`, `data/metrics.db`,
  `data/api_calls.db`) lues via SQLAlchemy.
- Destination : PostgreSQL (`DATABASE_URL`), schéma créé par `alembic upgrade head`.
- Copie **par lots** des tables : `threads`, `messages`, `clients`, `client_logs`,
  `api_calls`, `metrics` (+ `settings` si partagé).
- **Idempotent** : upsert par clé primaire, reprise possible après interruption.
- Modes : `--dry-run` (compte sans écrire), `--batch-size`.
- **Garde-fou** : refuse une destination non vide sans `--force`.
- **Vérification** : comparaison des `COUNT(*)` source/destination + totaux par table.

### Procédure documentée

1. Arrêter l'application.
2. Sauvegarder les bases SQLite (`cp data/*.db data/backup-…`).
3. Lancer : `python scripts/migrate_simple_to_scale.py --database-url "$DATABASE_URL"`.
4. Basculer l'env : `NWS_MODE=scale`, `DATABASE_URL`, `REDIS_URL`.
5. Redémarrer (N workers) et vérifier `/health` + un thread existant.
6. **Conserver les fichiers SQLite** (non supprimés) comme sauvegarde de secours.

---

## 17. Documentation du point de saturation du mode Simple (ajout)

Objectif : donner un seuil clair de bascule vers l'Échelle, adossé à des mesures
réelles (jamais des estimations).

### Tableau à ajouter dans §12.4

| Mode Simple — point de saturation | Valeur mesurée |
|---|---|
| RPS max avec p95 < 500 ms | ? |
| Requêtes simultanées max (S1 `/search`) | ? |
| CPU / RAM au point de saturation | ? |
| Taille de base au-delà de laquelle SQLite limite (écritures) | ? |
| Comportement sous écriture concurrente (WAL, `database is locked`) | ? |

### Règle de décision

Basculer en **Échelle** si l'un de ces seuils est atteint :
- débit ou concurrence visés > point de saturation Simple mesuré ;
- base > taille limite observée ;
- besoin de plusieurs workers/instances ou de haute disponibilité ;
- besoin de sessions/quotas partagés.

### Méthode

- Résultats issus des tests de charge réels (k6/wrk2 + stubs amont) sur la machine
  de référence.
- Mettre à jour §12.4 avec les chiffres mesurés avant toute recommandation.

---

## 18. Suivi d'implémentation (journal)

> Mis à jour à chaque étape.

### Infrastructure (environnement de référence)
- [x] PostgreSQL 17.12 installé sur l'**instance PostgreSQL** (Debian 13), `listen_addresses=*`,
  `pg_hba` restreint au **sous-réseau interne** (`scram-sha-256`), rôle + base `nws`.
- [x] Base `nws` recréée en **UTF8** (`template0`, locale `C.utf8`) : le cluster avait
  été initialisé en **SQL_ASCII** (locale absente), ce qui faisait échouer SQLAlchemy
  (`TypeError: cannot use a string pattern on a bytes-like object` sur `version()`).
- [x] Tuning PostgreSQL (8 Go RAM) : shared_buffers 2 Go, effective_cache_size 6 Go,
  work_mem 16 Mo, maintenance_work_mem 512 Mo, max_connections 200.
- [x] Ressources PostgreSQL : dimensionnement recommandé (à ajuster après tests).
- [x] Redis existant sur l'**instance Redis** (8.0.2, 6379).
- [x] Miroirs de paquets alternatifs configurés (apt et pip) pour accélérer les installs.
- [x] Venv `NWS/venv` + `requirements.txt` installé.
- [ ] ⚠️ La machine de test est temporairement réduite ; à restaurer après les tests.
- [ ] ⚠️ L'instance PostgreSQL est à redimensionner après les tests.

### Étapes
- [x] **1 — socle `infra/` + garde-fou** (`76aa4fc`) : mode/db/redis/state/locks +
  `test_infra_mode.py` (7 tests).
- [x] **2a — threads/messages** sur SQLAlchemy sync (`3dc3ec5`). Routes inchangées
  (4 accès `_get_db` remplacés).
- [x] **2b — clients/client_logs** sur SQLAlchemy sync (`22cb58c`). Fix flaky
  `_pick_random_models`.
- [x] **2c — api_calls** : **laissé en SQLite local** (décision 2026-12-10).
  Couplé en SQL brut à `activity_rollup`, `alerts`, `routes/activity` → non porté.
  Limitation : la vue activité/alertes est **par instance** en mode Échelle.
- [x] **2d — monitoring** : **laissé local** (compteurs mémoire + `metrics_snapshots`
  SQLite). Télémétrie par instance, non partagée.
- [x] **Étape 2 close** : périmètre porté = `threads`, `messages`, `clients`,
  `client_logs`. Le journal d'appels / activité / métriques reste SQLite local.
- [x] **3 — Alembic** : révision initiale (`alembic/versions/`), `env.py` branché
  sur `infra.models`/`infra.db.sync_url()`, **bootstrap au démarrage** (`stamp`
  si base existante sans `alembic_version`, sinon `upgrade head`). Validé sur
  SQLite (base vide + base existante) et PostgreSQL (base jetable). Tests
  `tests/test_alembic.py`.
- [x] **4 — StateStore Redis + leader lock** (commit à venir) :
  - rate-limit (fenêtre glissante ZSET atomique, Lua),
  - cache de résultats (TTL),
  - concurrence (sémaphore distribué ZSET, global + par client),
  - sessions admin (Redis + TTL, invalidation globale),
  - leader lock `SET NX PX` + renouvellement pour `cleanup`, `alerts`, `rollup`.
  - Repli mémoire automatique si `REDIS_URL` absent ; repli mémoire du rate-limit/cache si Redis tombe.
  - **Validé contre l'instance Redis** (PING, quota, cache, sessions, concurrence, lock).
- [x] **5 — Migration Simple → Échelle** : `scripts/migrate_simple_to_scale.py`
  (SQLite → PostgreSQL, `session.merge` idempotent, `--dry-run`, `--force`,
  `--batch-size`, vérification des compteurs, réalignement de la séquence
  `client_logs`). Validé : 5 lignes migrées, relance `--force` idempotente,
  refus si destination non vide. Données de test supprimées après validation.
- [x] **6 — Lancement scale** (`NWS_MODE=scale`, PostgreSQL + Redis) :
  - `psycopg[binary]` installé ; migrations SQLite 002/003 neutralisées hors SQLite ;
    `init_db()` (create_all) au démarrage.
  - Démarrage OK : `/health` → `{"status":"ok","db":"ok"}`.
  - Persistance validée sur PostgreSQL : threads/messages, clients/clients_logs
    (create/list/summary/delete, api key, logs).
  - **Multi-worker (2 workers) validé** : 40 requêtes `/datasets` → **30×200 + 10×429**
    (quota 30/60s **partagé** via Redis) ; 3 locks `alerts/cleanup/rollup` (une
    instance chacun). Étape 6 **close**.
- [x] **7 — Image Docker validée** (2026-12-11) :
  - `docker build` OK (image `websearch-agent:latest`, **1,06 Go**) ; `PIP_INDEX_URL`
    en build-arg (défaut PyPI pour les clients, miroir possible pour builder).
  - `infra/` + `alembic/` présents dans l'image ; SQLAlchemy/psycopg/redis/alembic
    importables ; `.dockerignore` corrigé (`**/__pycache__/`) → pas de bytecode hôte.
  - Smoke test mode Simple : conteneur `healthy`, `/health` →
    `{"status":"ok","db":"ok","version":"1.0.0"}` ; Alembic stampé `78f61809d690`.
  - Correctif HEALTHCHECK : `wget --spider` (HEAD) renvoyait **405** et `localhost`
    partait en IPv6 → remplacé par un GET IPv4 (`127.0.0.1`). Conteneur de test supprimé.
- [ ] **8 — Tests de charge** (§12.4 + §17).

### Décisions
- Modules historiques : **SQLAlchemy synchrone** (API sync conservée, déjà offloadée
  via `asyncio.to_thread`).
- **SQLite conservé** comme backend du mode Simple (défaut).
- Schéma : **Alembic** (révision initiale + bootstrap `stamp`/`upgrade` au
  démarrage) ; migrations SQLite `002`/`003` conservées pour le legacy.
- `api_calls`/`monitoring` restent en **SQLite local** (télémétrie par instance) ;
  agrégation multi-instances non couverte à ce stade.
- **Corpus** : **non embarqué** ; corpus du client (inclus) ou **add-on payant**
  (artefact privé sous licence). En Échelle : artefact read-only partagé ;
  **overlay read-only (v1)** ; rebuild de l'index par le **leader**.
- Exécution : dépôt `NWS/` ; `./venv/bin/python -m pytest -q`
  (**803 verts** après étape 3).

### Reste à faire (2026-12-11)

- [x] **Image Docker validée** (2026-12-11) : `docker build` + smoke test mode
  Simple, `/health` OK, conteneur `healthy`, Alembic stampé. Détails à l'étape 7
  ci-dessus. Reste à valider `docker compose up` complet si nécessaire.
- [ ] **Corpus de bout en bout** : importer le dépôt corpus, construire l'index,
  tester une recherche RAG (valide le parcours add-on).
- [ ] **Étape 7 — tests de charge + dimensionnement** : banc + stubs amont ;
  remplir §12.4 (RPS/p95/p99) et le point de saturation Simple (§17).
- [ ] **Optionnel** : `docker-compose.scale.yml` (app × N + PostgreSQL + Redis).
- [ ] **Add-on corpus** : packaging (artefact privé signé + procédure de livraison).
- [ ] ⚠️ **Restaurer la machine de test** et **redimensionner l'instance PostgreSQL**
  après les tests.

### Documentation (règle, 2026-12-12)

- Règle unique centralisée dans `AGENTS.md §0` : à chaque push,
  `refresh_docs.sh` + brain, README, `SCALING.md`, `docs/`, `docs-users/`, docs
  impactés. Pas de doublon, seulement le durable et l'important.
