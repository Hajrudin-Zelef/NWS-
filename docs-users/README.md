# WebSearch Agent

Agent IA de recherche web multi-sources avec interface d'administration. Il reçoit une question en langage naturel, sélectionne des sources, exécute des recherches, puis produit une réponse synthétique citée.

---

## Fonctionnalités

- **15 sources de recherche** : SearXNG, Tavily, Brave, Exa, You.com, Querit, LangSearch, Parallel, Oxylabs, Firecrawl, Wikipédia FR/EN, actualités RSS, Research, datasets.
- **Routage par intention** : 13 intentions, score de complexité, sélection équitable pondérée.
- **Agent conversationnel** : appels d'outils, synthèse citée, follow-up, streaming SSE.
- **Corpus RAG** : base lecture seule + overlay mutable, index SQLite FTS5, recherche cross-lingue optionnelle.
- **Deepsearch** : recherche approfondie multi-sources avec budget et citations.
- **API multi-tenant** : clés API, jetons JWT (style OAuth2), scopes, plans, concurrence, rate limiting.
- **Administration** : dashboard, sources, clients, corpus, deepsearch, logs, métriques, alertes, paramètres.
- **Plug-ins** : connecteurs, serveurs MCP et skills ; catalogue lecture seule en gratuit, permissions par app.
- **Modules métier** : 16 domaines qui orientent le prompt de l'agent.
- **Observabilité** : journal d'appels, spans, logs JSONL rédigés, snapshots, alertes.
- **Sécurité** : Argon2id, 2FA TOTP, CSRF, SSRF, anonymisation IP, rétention.

---

## Gratuit / Premium

| Fonction | Gratuit | Premium |
|---|---|---|
| `/search` (SearXNG + sources sans clé) | ✅ | ✅ |
| Recherche web — page admin (résultats) | ✅ | ✅ |
| Sources — analyse (grille, tiroir, quotas, pools, routage) | ✅ (lecture seule) | ✅ |
| Sources — actions (activer, groupe, tester, plafond) | ❌ | ✅ |
| Modèles — modèle de chat gratuit (Groq/NIM/Cetas) | ✅ | ✅ |
| Modèles — catalogue complet + budgets/timeouts | ❌ | ✅ |
| Apps — socle commun (création, logs, plan, clés, activation) | ✅ | ✅ |
| Apps — analytique, scopes/restrictions, quotas, export/audit | ❌ | ✅ |
| Métriques — serveur, sources, budget, alertes | ❌ | ✅ |
| Services — statut, redémarrage, arrêt, cache | ❌ | ✅ |
| Paramètres — général, apparence, compte, sécurité, danger | ✅ | ✅ |
| Paramètres — plug-ins (catalogue) | ✅ (lecture seule) | ✅ |
| Paramètres — IA, intégrations, développeur, données | ❌ | ✅ |
| DeepSearch — corpus + réponse citée, historique, usage, export | ❌ | ✅ |
| Corpus — page d'état (installé, compteurs, add-on) | ✅ | ✅ |
| Corpus — collections, explorateur, recherche, santé, édition | ❌ | ✅ |
| `/chat` (clé LLM côté serveur) | ✅ | ✅ |
| Dashboard — santé opérationnelle | ✅ | ✅ |
| Dashboard — analytique LLM (tokens, coût, modèles, tendances) | ❌ | ✅ |
| Logs — diagnostic opérationnel (100 logs/24 h, niveau, recherche) | ✅ | ✅ |
| Logs — live, facettes, détail, inférence, export | ❌ | ✅ |
| Activité — santé opérationnelle (24 h, erreurs, latence, appels paginés par 10) | ✅ | ✅ |
| Activité — analytique (tokens/coût, top, explorer, tendances, détail, export) | ❌ | ✅ |
| Vues **Miniatures / Détail / Liste** (listes admin, hors Sources) | ✅ | ✅ |
| Clés API — LLM + recherche gratuits (Nim, OpenRouter, DeepSeek, Groq, Tavily, Brave, Exa, You.com, Parallel, Oxylabs, Firecrawl) | ✅ | ✅ |
| Clés API — providers Premium, pools, révélation, tests, LiteLLM, endpoint custom | ❌ | ✅ |
| `/rag/*` (corpus) | ❌ `402` | ✅ |
| `/deepsearch` (corpus + web) | ❌ `402` | ✅ |
| Enrichissement corpus de `/search` | ❌ | ✅ |

**Premium** = une **licence d'instance** `nws-prem-…` active (compte premium),
en plus du plan du client. Voir [CONFIGURATION](./CONFIGURATION.md#premium) et
[DEEPSEARCH](./DEEPSEARCH.md).

Dans l'admin, l'entrée **⭐ Premium** (haut de la sidebar) ouvre le module plein
écran ; sans licence, les modules Premium sont verrouillés et l'écran
**Licence** permet de coller un passe.

---

## Démarrage rapide

### Docker

```bash
tar xzf nws-<version>.tar.gz
cd NWS
./install.sh
curl http://127.0.0.1:4500/health
```

Le script génère `.env`, un mot de passe admin et le secret SearXNG, puis démarre
`websearch-agent` et `searxng`. Documentation client : `http://IP:4500/guides`.

### Manuel

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.lock.txt
cp .env.example .env
# Éditer .env
uvicorn server:app --host 127.0.0.1 --port 4500
```

Guide complet : [INSTALL](./INSTALL.md).

---

## Documentation

| Document | Contenu |
|---|---|
| [README](./README.md) | Présentation et index |
| [QUICKSTART](./QUICKSTART.md) | Premiers pas en 10 minutes |
| [INSTALL](./INSTALL.md) | Installation manuelle, Docker, systemd |
| [DEPLOYMENT](./DEPLOYMENT.md) | Déploiement, mise à jour, sauvegarde |
| [CONFIGURATION](./CONFIGURATION.md) | Sources de configuration et précédence |
| [SECURITY](./SECURITY.md) | Modèle de menaces et durcissement |
| [AGENT](./AGENT.md) | Boucle agent, outils, streaming |
| [MODELS](./MODELS.md) | Fournisseurs, catalogue, budgets |
| [API](./API.md) | Guide d'intégration et exemples |
| [OAUTH](./OAUTH.md) | Jetons JWT (style OAuth2), scopes |
| [MCP](./MCP.md) | Serveur MCP et connecteurs |
| [PLUGINS](./PLUGINS.md) | Catalogue de plug-ins et permissions |
| [MODULES](./MODULES.md) | Modules métier |
| [CLIENTS_PLANS](./CLIENTS_PLANS.md) | Clients, clés, plans, concurrence |
| [LIMITS](./LIMITS.md) | Toutes les limites et valeurs par défaut |
| [SEARCH_SOURCES](./SEARCH_SOURCES.md) | Sources, groupes, rotation, quotas |
| [PROVIDER_LOGOS](./PROVIDER_LOGOS.md) | Logos et icônes des fournisseurs |
| [SOURCE_HEALTH](./SOURCE_HEALTH.md) | Santé, circuit, télémétrie |
| [DATASETS](./DATASETS.md) | Datasets et flux RSS |
| [CORPUS](./CORPUS.md) | Base documentaire et index FTS5 |
| [RAG_API](./RAG_API.md) | API RAG et liens de chunk |
| [CORPUS_ADMIN](./CORPUS_ADMIN.md) | Administration, vérification, export |
| [DEEPSEARCH](./DEEPSEARCH.md) | Recherche approfondie |
| [ADMIN_UI](./ADMIN_UI.md) | Interface d'administration |
| [DEVELOPER](./DEVELOPER.md) | Réglages développeur, logs, feature flags |
| [DATA](./DATA.md) | Données, export, purge, sauvegardes |
| [DANGER](./DANGER.md) | Zone danger et actions irréversibles |
| [OBSERVABILITY](./OBSERVABILITY.md) | Logs, métriques, alertes |
| [PRIVACY](./PRIVACY.md) | Données, anonymisation, rétention |
| [CACHING](./CACHING.md) | Caches et invalidation |
| [DATA_MODEL](./DATA_MODEL.md) | Schémas SQLite et fichiers |
| [MIGRATIONS](./MIGRATIONS.md) | Migrations et sauvegarde |
| [WEBHOOKS](./WEBHOOKS.md) | Événements sortants |
| [SCRIPTS](./SCRIPTS.md) | Scripts d'exploitation |
| [TROUBLESHOOT](./TROUBLESHOOT.md) | Guide de dépannage |
| [FAQ](./FAQ.md) | Questions fréquentes |
| [GLOSSAIRE](./GLOSSARY.md) | Termes du projet |
| [LICENCE](./LICENCE.md) | Licence, EULA et composants tiers |

---

## Sources de recherche

| Source | Type | Clé | Groupe |
|---|---|---|---|
| SearXNG | Web | non | gratuit |
| Tavily | Web | oui | payant |
| Brave | Web | oui | payant |
| Exa | Web | oui | payant |
| You.com | Web | oui | payant |
| Querit | Web | oui | payant |
| LangSearch | Web | oui | payant |
| Parallel | Web | oui | payant |
| Oxylabs | Web | oui | payant |
| Firecrawl | Web | oui | payant |
| Wikipédia FR | Encyclopédie | non | autre |
| Wikipédia EN | Encyclopédie | non | autre |
| News RSS | Actualités | non | autre |
| Research | Recherche | non | autre |
| Datasets | Données | non | data |

Les modules GitHub et YouTube existent encore mais ne sont plus routés.

DuckDuckGo et SerpApi ne sont **pas** disponibles. Le search natif des
fournisseurs LLM (OpenAI/Anthropic/DeepSeek/OpenRouter) n'est **pas** utilisé :
l'application s'appuie sur ces sources via son propre *function-calling*.

---

## Authentification

| Mode | Usage |
|---|---|
| Clé API `ws_...` | Intégration serveur simple |
| Jetons JWT | Intégration avec rotation et scopes (style OAuth2) |
| Session admin | Interface `/admin` |
| Anonyme | Compatibilité, limité par IP |

Détails : [OAUTH](./OAUTH.md).

---

## Endpoints publics

| Méthode | Chemin | Auth |
|---|---|---|
| `POST` | `/chat` | `write` ou anonyme |
| `GET` | `/search` | `read` ou anonyme |
| `POST` | `/rag/search` | `read` |
| `GET` | `/rag/status` | `read` |
| `GET` | `/rag/corpora` | `read` |
| `POST` | `/deepsearch` | `read` + plan |
| `GET` | `/datasets` | `read` en production |
| `GET` | `/threads` | `read` en production |
| `GET` | `/threads/{id}` | `read` en production |
| `DELETE` | `/threads/{id}` | `write` en production |
| `GET` | `/threads/{id}/context` | `read` en production |
| `GET` | `/health` | public |
| `GET` | `/metrics` | admin ou `read` en production |
| `POST` | `/oauth/token` | public |
| `POST` | `/oauth/token/refresh` | public |
| `GET` | `/api` | public |
| `GET` | `/c/{token}` | jeton signé |

Détails : [API](./API.md).

---

## Composants

```text
server.py            Bootstrap FastAPI, middlewares, montage
agent.py             Boucle agent, outils, synthèse
clients.py           Clients API, clés, plans
threads.py           Conversations SQLite
core/                Settings, secrets, logs, LLM, observabilité
routes/              API publique et admin
sources/             Sources de recherche, routage, corpus
admin/               Interface statique
migrations/          Migrations SQLite
scripts/             Outils d'exploitation
tests/               Suite pytest
data/                Données runtime (non versionnées)
```

---


## Licence

Logiciel propriétaire — voir [LICENCE](./LICENCE.md). Le texte de licence
(`LICENSE`), le contrat (`EULA.md`), les composants tiers (`THIRD_PARTY.md`) et
les évolutions (`CHANGELOG.md`) sont à la racine du dépôt.
