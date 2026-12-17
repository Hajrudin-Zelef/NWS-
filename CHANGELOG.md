# Changelog

Toutes les évolutions notables du logiciel. Format inspiré de
[Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), versionnage
[SemVer](https://semver.org/lang/fr/).

## [Unreleased]

### Documentation — MCP

- Guide « Brancher une application en 5 étapes », exemple de configuration
  client, handshake JSON-RPC et table de dépannage dans `docs-users/MCP.md`.
- Scopes `connector:read` et `mcp:tools` ajoutés à `CLIENTS_PLANS.md`.
- Catalogue : `mcp-local` décrit comme endpoint HTTP (pas de stdio).

## [1.1.0] - 2026-12-14

### Durcissement — audit stabilité / Linux / sécurité (2026-12)

**Sécurité**
- IP client non usurpable : uvicorn ne fait plus confiance à `X-Forwarded-For`
  depuis `*` (`FORWARDED_ALLOW_IPS` = réseaux privés), port 4500 publié sur
  `127.0.0.1` (`NWS_BIND_ADDR`), Nginx transmet `$remote_addr`, `X-Real-IP`
  ignoré si `X-Forwarded-For` est présent ; `limit_req` sur le login admin.
- `POST /admin/env` refuse les clés d'auth/sécurité et les variables du
  processus (`rejected` dans la réponse) ; `data/.env` n'applique plus
  `PATH`/`LD_*`/`PYTHON*` au démarrage ; guillemets retirés à la lecture.
- Dépendances : aiohttp 3.14.5, cryptography 51.0.1, PyJWT 2.15.1,
  lxml_html_clean 0.4.7, urllib3 2.8.0, multidict 6.9.1, filelock 4.3.0,
  yarl 1.25.1 (`pip-audit` : 0 vulnérabilité connue).
- SSRF : refus de toute IP non globale (multicast, réservé, NAT64, 6to4…).
- `GET /admin/api/2fa/setup` ne renvoie plus l'URI otpauth (secret).
- Pages `test-pwa.html` / `diag-pwa.html` derrière la session admin.
- Liste de mots de passe triviaux élargie (refus en production).

**Stabilité**
- Plug-ins code, résolution DNS SSRF, sauvegardes, reset usage/usine et
  résumé d'usage exécutés hors boucle d'événements.
- Repli cache sur panne Redis (`logger` manquant → `NameError`).
- Clé CSRF partagée entre workers (`data/csrf.key` ou Redis) ; `JWT_SECRET`
  généré une seule fois sous verrou ; anti brute-force login partagé (Redis)
  et borné en mémoire.
- Sauvegardes UI dans `data/backups/` (`NWS_BACKUP_DIR`), copie SQLite
  cohérente, nom unique, hash en flux ; l'ancien `backups/` reste lu.
- Migration du mot de passe legacy atomique et tolérante au `.env` en
  lecture seule (plus de crash-loop systemd).
- Corps de requête chunked lu en flux et coupé à la limite ; limite de
  512 Kio pour `/admin/code-plugins/install`.
- tiktoken chargé paresseusement, encodage embarqué dans l'image.
- `UVICORN_LIMIT_CONCURRENCY=400` (au lieu de 100), healthcheck compose en
  `127.0.0.1`, images SearXNG/Nginx épinglées par digest.
- `sqlite3.connect` avec `timeout` dans l'admin et la rétention.

**Linux**
- Unité systemd : `PrivateDevices`, `ProtectKernel*`, `ProtectControlGroups`,
  `CapabilityBoundingSet=`, `RestrictAddressFamilies`, `UMask=0077`…,
  `MemoryMax=1G`, suppression d'`ExecReload` (SIGHUP arrêtait uvicorn).
- `install.sh` : `pipefail`, script Docker en `mktemp`, Docker Compose vérifié
  par SHA-256 (nom d'asset en minuscules).
- Hash non cryptographiques en `usedforsecurity=False` (compatibles FIPS).
- Tests hermétiques (DNS simulé pour `example.com`, test chmod sauté en root).

### Design — nouveau logo NWS

- Emblème transparent `nws-mark.png` pour les petites tailles (header,
  sidebar, Premium, chat) et logo complet `nws-logo.png` pour le login et
  le README.
- Icônes PWA 180/192/512/maskable fournies avec le pack ; fonds dégradés
  retirés derrière le logo, tailles Premium contraintes.
- Header 40 px, mobile 32 px, login 176 px, accueil chat 96 px ; manifest
  renommé « NWS Agent », service worker `v75`.
### P4.9 — RGPD par client

- `GET /admin/clients/{id}/gdpr-export` : app, conversations, logs, appels API
  et audit.
- `POST /admin/clients/{id}/gdpr-delete` : suppression ciblée avec confirmation
  `SUPPRIMER`, sauvegarde préalable et option de suppression de l'app.
- Boutons **Export complet** / **Supprimer les données** dans Apps → Export &
  audit.

### P4.8 — Zone danger durcie

- **Sauvegarde automatique** avant chaque action destructive, avec nom renvoyé.
- **Journal d'audit** des actions danger (`client_audit` + `GET /admin/danger/audit`).
- **Délai de grâce** de 3 s côté interface (rechargement = annulation).
- **Code de récupération** obligatoire pour désactiver la 2FA
  (`ADMIN_RECOVERY_CODE`).
- **Vacuum** SQLite depuis la zone danger.
- **Reset schéma** gated (`ALLOW_DB_RESET=1`, confirmation `RESET`).

### P4.7 — Données enrichies

- Export **Markdown** en plus de JSON/CSV.
- **Import** de conversations et de réglages (validation, simulation, secrets
  refusés).
- Sauvegardes : **téléchargement** et **préparation de restauration** hors
  ligne avec vérification du checksum.
- **Purge automatique quotidienne** (`privacy.auto_purge`).
- Bouton **Vacuum** dans Données.

### P4.6 — Playground et inspecteur API

- Playground admin en lecture : `/health`, `/search`, `/datasets`, `/metrics`,
  avec statut, latence et corps tronqué.
- Inspecteur des dernières requêtes API (méthode, endpoint, client, statut,
  latence, modèles).

### P4.5 — Développeur enrichi

- Carte **Clés & providers** : clés configurées, état des providers, valeurs
  jamais affichées.
- **Sampling** des logs INFO/DEBUG (0–100 %), WARNING+ toujours conservés.
- Carte **Limites effectives** (concurrence, attente, rate-limit, timeouts).
- Carte **API** : liens OpenAPI/Docs et exemples cURL.
- Maintenance : état et application des **migrations** (`MIGRER`), **vacuum**
  SQLite (`VACUUM`).

### P4 — Plug-ins code sandboxés (v2)

- Manifeste signé Ed25519 obligatoire, hash du code vérifié à chaque exécution.
- Exécution en sous-processus avec limites mémoire/CPU/fichiers/descripteurs et
  timeout ; aucun secret dans l'environnement.
- Isolation réseau par `unshare -n` si la permission `network` n'est pas
  déclarée (fail-closed si indisponible).
- API admin : liste, installation, exécution, suppression, activation et
  **kill switch** global (réglage + `CODE_PLUGINS_KILL`).
- Outil `scripts/code_plugin_sign.py` (keygen, signature).
- UI : carte « Plug-ins code (v2) » avec état et interrupteur.

### P3 — Profondeur des connecteurs

- Google Drive / Gmail : OAuth2 avec refresh token automatique et cache.
- PostgreSQL / MySQL / SQLite : requêtes `SELECT`/`WITH` en lecture seule,
  limite de lignes et timeout.
- Redis : recherche de clés (`SCAN`) et lecture des valeurs.
- S3 / MinIO : listage d'objets et aperçu d'une clé exacte.
- Qdrant : recherche vectorielle via embeddings OpenAI-compatible, ou
  scroll/full-text avec filtrage local.

### P2 — Documentation client

- Nouvelles pages publiques : **PLUGINS**, **MODULES**, **DEVELOPER**,
  **DATA**, **DANGER**.
- Index `docs-users/README.md`, manifeste `/guides` et README racine mis à jour.

### P1 — Phase 7 IA

- Premium → Modèles : bouton **Tester le modèle** (appel réel court, latence,
  tokens, coût estimé) sans exposer de secret.
- Carte **Providers** : clé configurée, endpoint, modèles disponibles, blocage
  d'authentification.
- **Budget mensuel** visible : dépensé / plafond / reste, jauge et alerte 80 %.
- Paramètres → IA : résumé du modèle courant et accès direct à la page Modèles.

### P0 — Réglages réellement appliqués

- Webhooks : filtre `webhook_events` (exact, `préfixe.*`, `*`) et
  `webhook_retries` (0 à 5) appliqués à chaque livraison.
- Logs : `log_format` (JSON/texte) et `log_redaction` appliqués sans
  redémarrage. Les secrets restent toujours masqués ; le mode texte désactive
  les vues structurées.
- Feature flags `streaming`, `rag`, `deepsearch`, `anonymous`, `debug` branchés
  comme interrupteurs, sans élargir les droits du plan ou de la licence.
- Permissions par application : `allowed_plugins`, `allowed_tools`, scopes
  `connector:read` / `mcp:tools` ; `tools/list` filtré ; audit des appels MCP.
- Catalogue de plug-ins visible en gratuit en **lecture seule** ; mutations
  réservées à Premium.

### Plug-ins, connecteurs et MCP

- Catalogue de **47 plug-ins** (connecteurs, MCP, skills, natifs) avec 36
  icônes et variantes clair/sombre ; installation, configuration, test et
  désinstallation depuis **Paramètres → Plug-ins**.
- Onglet **Modules** séparé des sources ; les sources restent dans la page
  Sources.
- Serveur **MCP entrant** (`POST /mcp`, JSON-RPC 2.0) : `search`,
  `corpus_search`, `connector_search`, `deepsearch` ; auth clé API/JWT.
- Connecteurs sortants : Notion, GitHub, GitLab, Slack, Google Drive,
  Gmail, PostgreSQL, MySQL, SQLite, Redis, S3/MinIO, Elasticsearch, Qdrant ;
  webhooks n8n/Zapier/Make ; test réel avec garde-fou SSRF.
- Client MCP distant : `mcp_list_tools` / `mcp_call`, test `initialize` +
  `tools/list` ; serveurs Docker/Kubernetes/Playwright/Sequential via endpoint.
- Skills à la demande : champ `skill` sur `/chat` + injection du prompt.
- Skills actifs injectés dans le prompt système.

### Premium

- Licence d'instance `nws-prem-…` (Ed25519, payload v3) : `/rag/*` et
  `/deepsearch` renvoient `402` sans licence ; enrichissement corpus forcé `off`.
- Endpoints `GET /premium/license/status`, `POST /premium/license/activate`,
  `POST /premium/license/revoke`, `GET /entitlements`.
- Service Premium séparé (image privée) + proxy `/rag`/`/deepsearch` +
  `docker-compose.premium.yml`.
- Admin : entrée **⭐ Premium**, module plein écran (DeepSearch, Corpus, RAG,
  Usage, Licence), activation par passe, verrouillage/grisage sans licence.
- Dashboard : vue gratuite (santé opérationnelle) et **Dashboard Premium**
  (tokens, coût, latence, modèles, tendances) ; persistance du mode Premium au
  rafraîchissement ; responsive mobile.
- Logs : version gratuite (100 logs/24 h, niveau, recherche) et **Logs Premium**
  (live, facettes, détail, inférence, export).
- Activité : version gratuite (24 h, KPI requêtes/erreurs/latence, succès/erreurs,
  derniers appels paginés par 10) et **Activité Premium** (tokens/coût, top, explorer,
  tendances, appels lents, journal complet, détail, export, feedback).
- Recherche : page admin gratuite (`/search`, résultats web) ; **DeepSearch**
  (corpus + réponse citée, historique, modèles, usage, export) reste Premium.
- DeepSearch Premium : correctif des styles en thème sombre (onglets,
  formulaire, inputs, chips).
- Corpus : page gratuite d'état (installé/non installé, compteurs, upsell) ;
  l'administration complète (collections, explorateur, recherche, santé,
  édition, réindexation) reste Premium ; le corpus est un add-on payant.
- Clés API : version gratuite (LLM Nim/OpenRouter/DeepSeek/Groq + recherche
  Tavily/Brave/Exa/You.com/Parallel/Oxylabs/Firecrawl + SearXNG) et version
  Premium (FreeLLMAPI, Mistral, OpenCode Go/Zen, Anthropic, OpenAI, Grok,
  Qwen, Mimo, LiteLLM, endpoint custom, pools, révélation, tests, cookies).
- Search : ajout de la source **Firecrawl** (`FIRECRAWL_API_KEY`).
- Sources : la vue gratuite devient **Sources Analytics** en lecture seule
  (KPI, état, succès/erreurs, latence, quota, pool, canary, dernière
  utilisation) ; la vue Premium reprend cette analyse et ajoute **Pools &
  rotation**, **Routage** et les actions (toggle, groupe, test, plafond).
- Sources : grille de cartes (logo, nom, description, groupe, type) et
  **tiroir de détails** à droite ; les actions Premium sont dans le tiroir.
- Logos : ajout de **Wikipedia**, **Wikipedia EN**, **News** et **Research**
  pour la page Sources.
- Modèles : vue gratuite (choix parmi **Groq, NIM, Cetas**) et vue Premium
  (catalogue complet, budgets et timeouts) ; `/admin/models` expose `free`.
- Apps : socle commun gratuit/Premium ; le Premium ajoute l'**analytique** par
  app, les **scopes/restrictions**, les **quotas personnalisés** et
  l'**export/audit**.
- Métriques et Services : déplacés dans **⭐ Premium** (pages, sidebar et liens
  croisés) ; les liens du dashboard gratuit ouvrent Premium.
- Paramètres : gratuit = général/apparence/compte/sécurité/danger (dont le nom
  de l'assistant) ; Premium = IA, intégrations (webhooks), plugins, développeur
  et données. Les clients API sont retirés de Paramètres (module Apps).
- Documentation : le lien sidebar ouvre `/guides` ; en production, `/admin/docs`
  redirige vers `/guides` sauf si `ADMIN_ALLOW_DOCS=true`.
- Docs Modèles : les listes sont des **exemples testés**, pas une liste imposée ;
  le client choisit ses modèles et providers (LiteLLM, endpoint custom,
  catalogue OpenCode).
- API admin : `/admin/sources` expose `counts`, `last_seen`, `canary`,
  `priority` et `pool_base` pour la vue Premium.
- UI : logos des fournisseurs LLM, recherche et connecteurs (tuiles 32/18 px,
  `object-fit: contain`), avec logos FreeLLMAPI et LiteLLM fournis.
- LLM : routage **LiteLLM** pour les providers externes (`LITELLM_MODEL` +
  clé provider, endpoint custom) sur le **chat et DeepSearch** ; **Groq** et
  **Nim** natifs. Catalogue 2026 : Groq GPT-OSS 120B/20B, NIM Nemotron 3.5
  Bolt/Lightning, Mistral Large/Small/Codestral/Devstral. Les clés enregistrées
  via l’UI sont relues depuis `settings.json` après redémarrage. NIM : retrait
  des modèles EOL `gpt-oss-20b`, `gemma-4-31b-it`, `muse-glimmer-30b` (410).
- Clés API : les valeurs masquées (`abcd***`) ne sont plus réenregistrées par
  erreur lors d’un clic sur Sauvegarder.
- LLM : provider **Cetas / FreeLLMAPI** (`CETAS_URL`, modèle `cetas:auto`,
  clé `FREELLM_API_KEY`).
- RAG : retrait de la page admin redondante avec **Corpus → Recherche** ;
  l'API `/rag/*` reste disponible pour les applications clientes.
- Admin : sélecteur de vue **Miniatures / Détail / Liste** sur les listes
  (Activité, Logs, Sources, Apps, Corpus, Sources payantes) ; choix mémorisé
  par panneau ; **Derniers appels** en miniatures (2 colonnes sur tablette/
  desktop, 1 colonne sur mobile).

### Build & distribution

- Docker : `PIP_INDEX_URL` en `--build-arg` (défaut PyPI, miroir possible).
- Docker : `HEALTHCHECK` en `GET` sur `127.0.0.1:4500/health` (le `HEAD` renvoie
  `405`, et `localhost` peut partir en IPv6).
- `.dockerignore` : exclusion de `**/__pycache__/` (plus de bytecode hôte).
- `.gitignore`/`.dockerignore` : `/corpus/` (add-on payant) jamais commité ni
  embarqué ; ajout des artefacts de données (`.sqlite3`, WAL/SHM, index/vecteurs,
  modèles, certificats) et des caches Python.

### Documentation

- `DEPLOYMENT` : commande de build et build-arg `PIP_INDEX_URL`.
- `CORPUS` : rappel que `/corpus/` est ignoré par git et Docker.

## [1.0.0] - 2026-12-10

Première version distribuable.

### Inclus

- Recherche web multi-sources avec rotation équitable et groupes payant/gratuit.
- Chat agentique (JSON et SSE), threads persistants, résumés glissants.
- RAG sur corpus versionné : base lecture seule, overlay add/override/tombstone,
  déduplication, historique et export.
- Deepsearch corpus + web avec synthèse citée, budget LLM et repli extractif.
- API multi-tenant : clés, scopes, plans (`basic`, `standard`, `unlimited`),
  concurrence, quotas, OAuth2, `request_id`, webhooks.
- Admin : Dashboard, Activité, Métriques, Logs, Service, Corpus, Deepsearch,
  Sources, Clients, Paramètres, Feedback qualité.
- Feedback 👍/👎 avec journal sans contenu et file de correction.
- Observabilité : journal d'appels, spans, rollup horaire, alertes, santé
  serveur.
- Sécurité : secrets en coffre 0600, argon2, 2FA, CSRF, SSRF, rédaction des
  logs, anonymisation IP, rétention.
- Exploitation : Docker Compose, sauvegarde/restauration, `doctor`, smoke test,
  déploiement avec rollback.

### Notes de mise à jour

Aucune migration manuelle : les migrations 002 et 003 s'appliquent au démarrage
et sont enregistrées dans `data/schema_version.json`.
