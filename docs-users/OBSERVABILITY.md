# OBSERVABILITY — Journal, métriques et alertes

> Voir aussi : [PRIVACY](./PRIVACY.md), [ADMIN_UI](./ADMIN_UI.md), [SOURCE_HEALTH](./SOURCE_HEALTH.md)

---

## 1. Vue d'ensemble

L'observabilité repose sur quatre couches :

1. **logs JSONL** applicatifs ;
2. **journal d'appels** `api_calls` ;
3. **spans** par étape ;
4. **métriques et alertes** agrégées.

---

## 2. Logs

### Flux

| Fichier | Contenu |
|---|---|
| `app.jsonl` | Événements applicatifs |
| `access.jsonl` | Requêtes HTTP |
| `audit.jsonl` | Actions admin sensibles |
| `corpus.jsonl` | Opérations corpus |

Des fichiers texte legacy peuvent coexister.

### Caractéristiques

- **Sampling** configurable des logs INFO/DEBUG (0–100 %) ; les WARNING et
  erreurs sont toujours conservés (`developer.log_sampling`).

- `request_id` propagé et renvoyé en `X-Request-ID`.
- Rédaction des secrets par motif et par nom de champ.
- Requête HTTP journalisée seulement si `LOG_QUERIES=true`.
- Rotation : 10 Mo × 5 par défaut.
- Rétention : 30 jours par défaut.
- Niveau configurable (`LOG_LEVEL` ou réglage `developer.log_level`).

Dans l'admin, **Logs** (gratuit) affiche les **100 derniers logs sur 24 h** avec
filtre de niveau et recherche ; **Logs Premium** ajoute le live 3 s, les
catégories, la plage temporelle, le détail, le mode Inférence et l'export.

### Événements utiles

- `http.request.error`
- `source.call.ok`, `source.call.empty`, `source.call.error`
- `circuit.open`, `circuit.half_open`, `circuit.close`
- `chat.completed`, `chat.error`
- `search.completed`
- `alert.*`

---

## 3. Journal d'appels

Fichier : `data/api_calls.db`.

Dans l'admin, **Activité** (gratuit) montre la santé opérationnelle sur **24 h**
et les **derniers appels paginés par 10** ; **Activité Premium** ajoute tokens/coût, top
modèles/apps/IP/routes, explorer, tendances, appels lents, journal complet avec
facettes, détail et export.

> En mode Échelle (plusieurs workers/instances), ce journal est **local à chaque
> instance** : les compteurs et la vue activité ne sont pas agrégés entre workers.

Tables :

- `api_calls` : une ligne par requête ;
- `api_spans` : étapes chronométrées ;
- `api_meta` : métadonnées ;
- `api_hourly` : agrégats horaires ;
- `api_alerts` : alertes.

Une ligne `api_calls` contient notamment :

`request_id`, `ts`, `method`, `route`, `status`, `ok`, `duration_ms`, `ip`, `xff`, `user_agent`, `auth`, `client_id`, `app`, `model`, `models`, `provider`, `tokens_in`, `tokens_out`, `cost`, `llm_calls`, `llm_errors`, `cache_hit`, `path`, `tools`, `sources`, `error`, `thread_id`.

Aucun prompt ni réponse n'y est stocké.

### Enrichissement

Les routes ajoutent des informations via `note()`. Les spans détaillent les étapes (routage, LLM, outils, synthèse).

---

## 4. Rétention

| Donnée | Durée |
|---|---|
| Logs fichiers | 30 jours (configurable) |
| `api_calls` / `api_spans` | 30 jours (configurable 1 à 365) |
| Snapshots métriques | 7 jours |
| Rollup horaire | Au-delà de 1 000 000 de lignes, fenêtre brute 72 h |
| Threads | Aucune purge automatique |
| `deepsearch_usage.jsonl` | Append-only |
| Overlay corpus | Historique git, non borné |

La purge du journal s'exécute au démarrage puis au plus une fois par heure.

---

## 5. Métriques

> La page **Métriques** (Serveur / Sources / Budget / Alertes) est réservée au
> Premium. L'endpoint `/metrics` reste disponible pour les clients autorisés.

### En mémoire

- compteurs par source ;
- cache ;
- circuit breaker ;
- agent.

### Snapshots

- écrits toutes les 60 s ;
- base `METRICS_DB_PATH` ;
- rétention 7 jours.

### Endpoints

| Endpoint | Usage |
|---|---|
| `GET /metrics` | Métriques live (admin ou scope `read`/`admin` en production) |
| `GET /admin/metrics/history?since_seconds=3600` | Historique |
| `GET /admin/api/activity/overview` | KPI et tendances |
| `GET /admin/api/activity/explore` | Séries et tableaux |
| `GET /admin/api/activity/logs` | Journal filtrable |
| `GET /admin/api/activity/trends` | Tendances |
| `GET /admin/api/activity/sources` | Santé des sources |
| `GET /admin/api/activity/slow` | Requêtes lentes/coûteuses |
| `GET /admin/api/activity/budget` | Budget LLM |
| `GET /admin/api/activity/alerts` | Alertes |
| `GET /admin/api/activity/call/{id}` | Détail d'un appel |

---

## 6. Alertes

Seuils par défaut :

| Alerte | Seuil |
|---|---|
| Taux de 5xx | 20 % |
| p95 | 30 s |
| Fenêtre | 15 min |
| Requêtes minimum | 10 |
| Budget | 80 % |
| IP | 120 requêtes / 5 min |
| Cooldown | 60 min |
| Intervalle d'évaluation | 60 s |

Les alertes sont persistées dans `api_alerts` et visibles dans **Métriques → Alertes**. Les seuils sont modifiables dans l'interface.

---

## 7. Export

`GET /admin/api/activity/export` exporte le journal filtré en CSV ou JSON, avec
un maximum de 10 000 lignes. L'export est proposé dans **Activité Premium**
(boutons **CSV** / **JSON**).

Les conversations s'exportent via `GET /admin/data/export` en JSON ou CSV.

---

## 8. Diagnostic rapide

1. Vérifier `/health`.
2. Consulter **Logs** (gratuit) pour les erreurs récentes, puis **Activité
   Premium → Journal des appels** pour le détail.
3. Utiliser `X-Request-ID` pour retrouver un appel précis.
4. Dans **Activité Premium**, ouvrir le détail d'un appel pour voir les spans.
5. Vérifier **Sources** si les erreurs viennent de fournisseurs.
6. Vérifier **Métriques → Budget** si les réponses LLM échouent.
7. Consulter **Logs** pour les erreurs de configuration ou de fichier.
8. `GET /admin/api/diagnostic` (session admin) : version, commit, schéma de
   migrations, espace disque, dernière sauvegarde.
9. `python3 scripts/doctor.py` : contrôle local (`.env`, disque, SQLite,
   SearXNG, clés). `python3 scripts/doctor.py --json` pour un rapport.
10. `./scripts/support-bundle.sh` : archive de diagnostic sans secret à
    transmettre au support.
