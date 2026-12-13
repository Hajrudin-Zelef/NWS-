# CONFIGURATION — Référence de configuration

> Voir aussi : [INSTALL](./INSTALL.md), [DEPLOYMENT](./DEPLOYMENT.md), [SECURITY](./SECURITY.md), [MODELS](./MODELS.md)

---

## 1. Où vit la configuration

L'application combine plusieurs sources. Il faut distinguer les **secrets** (clés API, mots de passe) des **réglages** (modèle, seuils, apparence).

| Source | Rôle | Versionnée |
|---|---|---|
| `data/.env` | Écrit par l'UI admin : `JWT_SECRET`, 2FA, variables runtime | Non (données) |
| Environnement du processus | Variables injectées par Docker, systemd ou le shell | Non |
| `.env` | Fichier de déploiement classique | Non (ignoré par git) |
| `data/settings.json` | Réglages persistants et coffre `api_keys` | Non (données, 0600) |
| `.env.example` | Modèle documenté, valeurs factices | Oui |

### Précédence effective

1. `data/.env` est chargé **en dernier** et écrase l'environnement existant.
2. L'environnement du conteneur (bloc `environment:` puis `env_file`) prime sur le `.env` racine.
3. Le `.env` racine complète les variables absentes.
4. Pour les secrets lus par `get_secret()`, l'**environnement passe avant** `settings.json` (`api_keys`).
5. Les réglages de `settings.json` sont lus indépendamment, avec un cache de **30 secondes**.

> Conséquence pratique : une clé définie à la fois dans `.env` et dans l'UI admin peut être masquée par la variable d'environnement. En cas de doute, vérifier l'environnement du service avant de conclure à un problème de coffre.

---

## 2. Fichier `data/settings.json`

Le fichier est écrit de manière atomique et protégé en `0600`. Il contient les sections suivantes.

| Section | Exemples de clés | Usage |
|---|---|---|
| `general` | `fullname`, `displayname`, `language`, `timezone`, `public_base_url` | Identité et liens publics |
| `appearance` | `theme`, `font_size`, `animations`, `wide_messages` | Interface admin |
| `ai` | `name`, `response_style`, `search_speed` | Personnalité et vitesse |
| `agent` | `system_prompt`, `refusal_markers` | Prompt et détection de refus |
| `security` | `two_factor_enabled` | 2FA admin |
| `plugins` | `disabled_sources`, `enabled_modules` | Sources et modules actifs |
| `developer` | `webhooks_enabled`, `webhook_url`, `webhook_events`, `webhook_retries`, `log_level`, `log_format`, `log_redaction`, `log_sampling`, `feature_flags` | Webhooks, journaux et interrupteurs de fonctions |
| `models` | `max_tokens_tool_selection`, `max_tokens_synthesis`, `reasoning_headroom`, `tool_timeout`, `synthesis_timeout` | Budgets LLM |
| `chat` | `model` | Modèle par défaut du chat |
| `sources` | `paid_daily_cap` | Plafond quotidien payant |
| `source_groups` | `<outil>` | Override de groupe (`payant`, `gratuit`, `data`, `autre`) |
| `privacy` | `anonymize_ip`, `retention_days`, `auto_purge` | Confidentialité et purge planifiée |
| `alerts` | `error_rate_pct`, `p95_s`, `window_min`, `min_requests`, `budget_pct`, `ip_max_5min`, `cooldown_min`, `interval_s` | Seuils d'alerte |
| `deepsearch` | `model`, `mode`, `monthly_budget_usd` | Deepsearch |
| `api_keys` | noms de clés | Coffre de secrets, jamais exposé par `GET /admin/settings` |
| `account` | `email` | Profil admin |

Les clés de `api_keys` sont limitées aux noms connus (`TAVILY_API_KEY`, `BRAVE_API_KEY`, `EXA_API_KEY`, `OPENROUTER_API_KEY`, `OPENCODE_API_KEY`, etc.) et à leurs variantes de pool `_2` à `_9` lorsque le fournisseur le permet.

---

## 3. Variables d'environnement principales

Les noms sont regroupés par domaine. Les valeurs ne doivent jamais être publiées.

### Runtime et HTTP

| Variable | Effet |
|---|---|
| `ENVIRONMENT` | `development` ou `production` |
| `HOST`, `PORT` | Écoute du serveur (défaut `127.0.0.1:4500`) |
| `CORS_ORIGINS` | Origines autorisées ; vide = aucune CORS en production, `*` en développement |
| `ENABLE_HSTS` | Ajoute HSTS en production |
| `PUBLIC_DOCS` | Expose `/docs`, `/redoc`, `/openapi.json` (défaut `true` en développement, `false` en production) |
| `ADMIN_ALLOW_DOCS` | Autorise `/admin/docs` en production (session requise) ; sinon redirection vers `/guides` |
| `ADMIN_COOKIE_SECURE` | Cookie admin `Secure` ; défaut `true` en production, `false` pour un HTTP direct sans TLS |
| `GIT_COMMIT` | Commit de build exposé par `/health` |
| `PUBLIC_API_ANONYMOUS` | Autorise `/chat` et `/search` sans clé (défaut `true` en développement, `false` en production) |
| `WEBHOOK_SECRET` | Secret HMAC des webhooks (`X-NWS-Signature`) |
| `PRIVACY_RETENTION_DAYS` | Rétention par défaut de `scripts/purge_data.py` (défaut 30) |
| `MAX_CONCURRENT_LLM` | Plafond global de concurrence |
| `CONCURRENCY_WAIT_SECONDS` | Attente avant `429` |

### Compose (hôte)

| Variable | Effet |
|---|---|
| `DATA_HOST_DIR` | Dossier hôte monté sur `/app/data` (défaut `./data`) |
| `CORPUS_HOST_DIR` | Dossier hôte du corpus de base, monté en lecture seule (défaut `./corpus`) |
| `NWS_BIND_ADDR` | Adresse hôte publiée pour le port 4500 (défaut `127.0.0.1` ; `0.0.0.0` seulement derrière un proxy externe) |
| `NWS_PREMIUM_BIND_ADDR` | Adresse hôte publiée pour le service Premium 4600 (défaut `127.0.0.1`) |
| `SEARXNG_IMAGE`, `NGINX_IMAGE` | Remplacent les images épinglées par digest |

### Image Docker (uvicorn)

| Variable | Effet |
|---|---|
| `FORWARDED_ALLOW_IPS` | Proxys de confiance pour `X-Forwarded-For` (défaut : réseaux privés ; jamais `*`) |
| `UVICORN_LIMIT_CONCURRENCY` | Connexions simultanées max avant `503` (défaut 400) |
| `TIKTOKEN_CACHE_DIR` | Encodage tiktoken embarqué dans l'image (aucun téléchargement au démarrage) |

### Authentification

`ADMIN_USER`, `ADMIN_PASSWORD`, `ADMIN_PASSWORD_HASH`, `ADMIN_TOTP_SECRET`, `ADMIN_RECOVERY_CODE`, `JWT_SECRET`, `ALLOW_DB_RESET`, `OAUTH_ALLOW_ACCESS_TOKEN_REFRESH`, `NWS_CSRF_KEY_FILE` (clé CSRF partagée entre workers, défaut `data/csrf.key` ; Redis en mode Échelle).

`POST /admin/env` **refuse** les clés d'authentification et de sécurité (ci-dessus, `ENVIRONMENT`,
`CODE_PLUGIN_PUBLIC_KEY`, `CORS_ORIGINS`, `DATABASE_URL`, `REDIS_URL`…) ainsi que les variables du
processus (`PATH`, `LD_*`, `PYTHON*`) ; elles sont listées dans `rejected`. Mot de passe et 2FA se
changent par leurs écrans dédiés ; le reste se règle au déploiement. Au démarrage, `data/.env`
n'applique jamais `PATH`, `LD_*` ni `PYTHON*`.

En production, un mot de passe trivial (`admin`, `password`, `changeme`, `123456`…) bloque le
démarrage ; moins de 12 caractères ou `ADMIN_USER=admin` produisent un avertissement.

### Stockage et journal

`THREADS_DB_PATH`, `API_CALLS_DB`, `FEEDBACK_PATH`, `SCHEMA_VERSION_PATH`, `LOG_DIR`, `LOG_LEVEL`, `LOG_RETENTION_DAYS`, `LOG_MAX_BYTES`, `LOG_BACKUPS`, `LOG_QUERIES`, `ACTIVITY_ROLLUP_THRESHOLD`, `ACTIVITY_RAW_WINDOW`, `METRICS_DB_PATH`.

### Sources

`DISABLED_SOURCES`, `SEARXNG_URL`, `SEARXNG_API_KEY`, `SEARXNG_LANGUAGE`, `SEARXNG_SAFESEARCH`, `SEARXNG_ENGINES`, `TAVILY_API_KEY`, `BRAVE_API_KEY`, `EXA_API_KEY`, `QUERIT_API_KEY`, `LANGSEARCH_API_KEY`, `YOUCOM_API_KEY`, `PARALLEL_API_KEY`, `OXYLABS_API_KEY`, `FIRECRAWL_API_KEY`, `JINA_API_KEY`, `GITHUB_TOKEN`.

### Corpus et RAG

`CORPUS_DIR`, `CORPUS_OVERLAY_DIR`, `CORPUS_INDEX_PATH`, `RAG_CROSSLINGUAL`, `RAG_MIN_RATIO`, `RAG_MIN_MATCHED`, `RAG_QUALITY_MIN_BM25`, `RAG_RERANK_URL`, `RAG_RERANK_KEY`, `RAG_RERANK_MIN`, `RAG_RERANK_TOP`, `RAG_STALE_DAYS`, `RAG_ALLOW_EMPTY_CORPUS`, `RAG_TRANSLATE_BUDGET_MS`.

### Plug-ins code

`CODE_PLUGIN_PUBLIC_KEY`, `CODE_PLUGINS_DIR`, `CODE_PLUGINS_KILL`.

### Modèles et budget

`PROVIDER`, `OPENROUTER_API_KEY`, `OPENCODE_API_KEY`, `DEEPSEEK_API_KEY`, `LITELLM_URL`, `LITELLM_API_KEY`, `LLM_MONTHLY_BUDGET_USD`, `LLM_BUDGET_PATH`, `MODELS_CACHE_PATH`.

Providers supplémentaires configurables dans **Clés API** : `NIM_API_KEY`,
`GROQ_API_KEY`, `FREELLM_API_KEY`, `MISTRAL_API_KEY`, `ANTHROPIC_API_KEY`,
`OPENAI_API_KEY`, `XAI_API_KEY`, `QWEN_API_KEY`, `MIMO_API_KEY` et
`CUSTOM_LLM_URL`/`CUSTOM_LLM_MODEL`/`CUSTOM_LLM_API_KEY`.

- **Natifs** : OpenRouter, DeepSeek, OpenCode Go/Zen, **Groq**, **Nim**.
- **LiteLLM** : renseigner `LITELLM_MODEL` (ex. `mistral/mistral-large-latest`,
  `anthropic/<modele>`, `openai/<modele>`,
  `xai/<modele>`, `dashscope/<modele>`) puis choisir
  **LiteLLM (modèle personnalisé)** dans **Modèles**. LiteLLM lit la clé du
  provider (`MISTRAL_API_KEY`, `ANTHROPIC_API_KEY`, etc.).
- **Endpoint custom** : `CUSTOM_LLM_URL` + `CUSTOM_LLM_MODEL` +
  `CUSTOM_LLM_API_KEY`, routé en OpenAI-compatible.
- **Cetas / FreeLLMAPI** : gateway OpenAI-compatible, URL dans `CETAS_URL`,
  clé `FREELLM_API_KEY`, modèle `cetas:auto` (`auto`). Endpoints exposés :
  `/chat/completions`, `/responses`, `/messages` (Anthropic) et `/embeddings`.
- `LITELLM_URL`/`LITELLM_API_KEY` restent utilisés pour un **proxy LiteLLM**
  (alias de modèle sans préfixe) et pour la traduction cross-lingue.
- Les valeurs masquées (`abcd***`, `***`, `...`) ne sont **jamais**
  réenregistrées : laissez le champ tel quel pour conserver la clé existante.

### Premium (licence d'instance)

| Variable | Effet |
|---|---|
| `NWS_PREMIUM_PUBLIC_KEY` | Clé publique Ed25519 (DER/SPKI base64) pour vérifier la licence `nws-prem-…`. Non secrète. Sans elle, le premium reste désactivé. |
| `NWS_PREMIUM_URL` | URL du service Premium. Si définie, `/rag/*` et `/deepsearch` sont **proxifiés** ; sinon les routes locales sont utilisées. |
| `NWS_PREMIUM_JWT_SECRET` | Secret partagé pour le JWT court `X-NWS-Entitlement` entre l'app et le service premium. |

---

## 4. Ce qui est écrit et par qui

| Fichier | Contenu | Auteur |
|---|---|---|
| `data/settings.json` | Réglages + `api_keys` | UI admin / API admin |
| `data/.env` | Variables d'infrastructure, `JWT_SECRET`, 2FA | UI admin / démarrage |
| `data/threads.db` | Conversations et clients API | Runtime |
| `data/api_calls.db` | Journal d'appels, spans, métriques agrégées | Runtime |
| `data/budget.json` | Quotas quotidiens des sources | Runtime |
| `data/llm_usage.json` | Consommation du budget LLM | Runtime |
| `data/deepsearch_usage.jsonl` | Usage deepsearch (hash de question) | Runtime |
| `data/corpus-overlay/` | Ajouts, surcharges, tombstones du corpus | Admin corpus |
| `data/logs/*.jsonl` | Journaux applicatifs | Runtime |

---

## 5. Changer un réglage

1. Préférer l'interface **Paramètres** ou **Sources Premium** pour les valeurs
   courantes (la page Sources gratuite est en lecture seule).
2. Pour une variable d'infrastructure, utiliser `data/.env` via l'UI admin (prise en compte à chaud pour les clés écrites).
3. Après une modification de `settings.json`, le cache de 30 secondes peut retarder l'effet.
4. Un redémarrage est nécessaire pour les variables lues uniquement au démarrage (`ENVIRONMENT`, `JWT_SECRET`, chemins de bases).
5. Ne jamais éditer un secret dans un fichier versionné.

---

## 6. Vérifications utiles

```bash
# Santé applicative
curl -s http://127.0.0.1:4500/health

# Configuration effective (admin connecté)
curl -s http://127.0.0.1:4500/admin/settings

# Sources disponibles et groupes
curl -s http://127.0.0.1:4500/admin/sources

# Catalogue de modèles
curl -s http://127.0.0.1:4500/admin/api/models/catalog
```

Les commandes admin exigent le cookie `admin_session` et, pour les mutations, l'en-tête `X-CSRF-Token`.

---

## Modes de déploiement (Simple / Échelle)

Le backend est choisi par variables d'environnement, sans changement de code.

| Variable | Rôle | Défaut |
|---|---|---|
| `NWS_MODE` | `simple` ou `scale` | déduit |
| `DATABASE_URL` | PostgreSQL (`postgresql+asyncpg://…`) en Échelle ; SQLite sinon | SQLite `data/threads.db` |
| `REDIS_URL` | Redis (`redis://…`) en Échelle | absent |
| `WEB_CONCURRENCY` | nombre de workers | `1` |
| `NWS_INSTANCE_COUNT` | nombre d'instances (multi-hôtes) | `1` |

- **Simple** : aucune variable → SQLite + mémoire, 1 worker.
- **Échelle** : `NWS_MODE=scale` + `DATABASE_URL` PostgreSQL + `REDIS_URL`.
- **Garde-fou** : workers/instances > 1 sans PostgreSQL+Redis → refus de démarrer.
- **SQLite reste le défaut** et n'est jamais supprimé.

---

## Corpus et RAG

| Variable | Rôle | Défaut |
|---|---|---|
| `CORPUS_DIR` | dossier du corpus de base (read-only) | `<repo>/corpus` |
| `CORPUS_HOST_DIR` | dossier hôte monté sur `/corpus` (Docker) | `./corpus` |
| `CORPUS_INDEX_PATH` | index SQLite FTS5 | `<repo>/data/corpus.sqlite` |
| `CORPUS_OVERLAY_DIR` | couche modifiable (ajouts/surcharges/tombstones) | `<repo>/data/corpus-overlay` |
| `RAG_ALLOW_EMPTY_CORPUS` | autorise un index vide (garde-fou) | `0` |
| `RAG_CROSSLINGUAL` | traduction FR→EN des requêtes RAG | désactivé |
| `RAG_TRANSLATE_BUDGET_MS` | budget de traduction (ms) | `2500` |
| `RAG_MIN_RATIO` / `RAG_MIN_MATCHED` | seuils de couverture | `0.5` / `2` |
| `RAG_QUALITY_MIN_BM25` | seuil de qualité BM25 | `9.0` |
| `RAG_RERANK_URL` / `RAG_RERANK_KEY` | service de rerank (optionnel) | vide |
| `RAG_RERANK_MIN` | score minimal de rerank | `0.2` |
| `RAG_STALE_DAYS` | âge avant signalement `stale` | — |

- Le corpus de base est **read-only** ; toute modification passe par l'overlay.
- Le **corpus fourni** (add-on payant) nécessite une licence et un accès privé ;
  il n'est jamais inclus dans le dépôt ni l'image.
- L'index corpus est un fichier **SQLite** (artefact), même en mode Échelle.

---

## Premium

- **Activation (admin)** : **⭐ Premium** → **Licence**, coller le passe.
  Alternative API : `POST /premium/license/activate` (session admin) avec
  `{"key":"nws-prem-…"}`.
- **Statut** : `GET /premium/license/status`.
- **Révocation locale** : `POST /premium/license/revoke`.
- **Entitlements** : `GET /entitlements` → `{premium, licensed, features, expires}`.
- La **clé privée** ne quitte jamais le poste de l'éditeur ; seule la **clé
  publique** est configurée sur l'instance.
- Sans licence : `/rag/*` et `/deepsearch` → `402` ; enrichissement corpus de
  `/search` forcé `off`.
- **Service séparé** : `docker-compose.premium.yml` (image privée du service Premium,
  hors dépôt). Voir [DEPLOYMENT](./DEPLOYMENT.md).
