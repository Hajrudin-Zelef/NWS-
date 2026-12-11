# DATA_MODEL — Schémas et fichiers de données

> Voir aussi : [ARCHITECTURE](./ARCHITECTURE.md), [PRIVACY](./PRIVACY.md), [OBSERVABILITY](./OBSERVABILITY.md)

---

## 1. Tables SQLite (Simple) / PostgreSQL (Échelle)

Ces quatre tables (`threads`, `messages`, `clients`, `client_logs`) vivent dans
`data/threads.db` en mode **Simple**, et dans **PostgreSQL** en mode **Échelle**
(mêmes colonnes ; schéma géré par Alembic).

### `threads`

| Colonne | Type | Rôle |
|---|---|---|
| `id` | TEXT PK | Identifiant |
| `client_id` | TEXT | Propriétaire |
| `title` | TEXT | Titre |
| `created_at` | REAL | Création |
| `updated_at` | REAL | Dernière activité |
| `summary` | TEXT | Résumé glissant |

### `messages`

| Colonne | Type | Rôle |
|---|---|---|
| `id` | TEXT PK | Identifiant |
| `thread_id` | TEXT FK | Thread, suppression en cascade |
| `role` | TEXT | `user` ou `assistant` |
| `content` | TEXT | Contenu complet |
| `created_at` | REAL | Date |
| `metadata` | TEXT | Métadonnées JSON |

Index : thread, thread+date, updated, client.

### `clients`

| Colonne | Type | Rôle |
|---|---|---|
| `id` | TEXT PK | Identifiant |
| `name` | TEXT | Nom |
| `api_key_hash` | TEXT UNIQUE | Hash SHA-256 |
| `client_secret_hash` | TEXT UNIQUE | Hash SHA-256 |
| `description` | TEXT | Description |
| `created_at` | REAL | Création |
| `last_used_at` | REAL | Dernier usage |
| `active` | INTEGER | Actif |
| `request_count` | INTEGER | Compteur |
| `scopes` | TEXT | Scopes |
| `rate_limit` | INTEGER | Limite |
| `plan` | TEXT | `basic`, `standard`, `unlimited` |

### `client_logs`

| Colonne | Rôle |
|---|---|
| `id` | Auto-incrément |
| `client_id` | Client |
| `endpoint`, `method`, `status_code` | Requête |
| `ip_address`, `user_agent` | Contexte |
| `timestamp` | Date |
| `query` | Requête tronquée à 100 caractères |
| `tools_used`, `path`, `models_used` | Traitement |
| `response_time_ms`, `cached` | Performance |

---

## 2. Fichier `data/api_calls.db`

### `api_calls`

`request_id`, `ts`, `method`, `route`, `status`, `ok`, `duration_ms`, `ip`, `xff`, `user_agent`, `auth`, `client_id`, `app`, `model`, `models`, `provider`, `tokens_in`, `tokens_out`, `cost`, `llm_calls`, `llm_errors`, `cache_hit`, `path`, `tools`, `sources`, `error`, `extra`, `thread_id`.

### `api_spans`

Étapes chronométrées d'un appel : nom, début, durée, statut, attributs.

### `api_meta`

Métadonnées de schéma et de version.

### `api_hourly`

Agrégats horaires utilisés au-delà du seuil de volume.

### `api_alerts`

Alertes déclenchées, avec type, seuil, valeur et date.

---

## 3. Fichiers JSON

| Fichier | Contenu |
|---|---|
| `data/settings.json` | Réglages et coffre `api_keys` |
| `data/budget.json` | Compteurs quotidiens des sources |
| `data/llm_usage.json` | Consommation du budget LLM |
| `data/deepsearch_usage.jsonl` | Usage deepsearch |
| `data/assetlinks.json` | Digital Asset Links Android |
| `sources/datasets_index.json` | Catalogue de datasets |
| `data/corpus-overlay/deletions.json` | Tombstones |
| `data/corpus-overlay/collections.json` | Surcharges de collections |

---

## 4. Index corpus

Fichier : `data/corpus.sqlite`.

Tables :

- `chunks` ;
- `chunks_fts` (FTS5) ;
- `collections` ;
- `index_runs` ;
- `chunk_issues`.

Voir [CORPUS](./CORPUS.md) pour le détail des colonnes.

---

## 5. Logs

`data/logs/` contient :

- `app.jsonl` ;
- `access.jsonl` ;
- `audit.jsonl` ;
- `corpus.jsonl` ;
- éventuellement des fichiers texte legacy.

---

## 6. Migrations

- **Alembic** : schéma des quatre tables (révision initiale + évolutions). Au
  démarrage : `stamp head` si une base existe sans `alembic_version`, sinon
  `upgrade head`.
- Migrations SQLite historiques (legacy, mode Simple) :

| Migration | Effet |
|---|---|
| `002_drop_plaintext_keys.py` | Supprime `api_key` et `client_secret` en clair |
| `003_client_plan.py` | Ajoute `plan` et mappe certains clients |

Voir [MIGRATIONS](./MIGRATIONS.md).

---

## 7. Sauvegarde

À sauvegarder :

- `data/threads.db` (avec `-wal` et `-shm`) ;
- `data/api_calls.db` ;
- `data/corpus.sqlite` ;
- `data/corpus-overlay/` ;
- `data/settings.json` ;
- `data/.env` ;
- `data/budget.json`, `data/llm_usage.json` ;
- `data/logs/` si nécessaire.

Les bases SQLite en WAL doivent être copiées avec leurs fichiers annexes ou via `.backup`.
