# ADMIN_UI — Interface d'administration

> Voir aussi : [OBSERVABILITY](./OBSERVABILITY.md), [CORPUS_ADMIN](./CORPUS_ADMIN.md), [DEEPSEARCH](./DEEPSEARCH.md)

---

## 1. Technologie

L'interface est une **SPA statique** en HTML, CSS et JavaScript, sans étape de build.

- `admin/index.html` : application principale.
- `admin/js/*.js` : un module par page.
- `admin/js/corpus/*.js` : sous-modules du corpus.
- `admin/utils.js` : appels API, CSRF, toasts, Markdown, icônes.
- `admin/styles.css`, `premium.css`, `corpus.css` : styles.
- `admin/vendor/` : `marked` et `lucide` en local.

Le routeur admin sert ces fichiers et termine par un catch-all statique.

---

## 2. Pages

| Page | Module | Rôle |
|---|---|---|
| Dashboard | `dashboard.js` + `dashboard-basic.js` | Santé opérationnelle (gratuit) / analytique LLM (Premium) |
| Clés API | `apikeys-basic.js` + `apikeys.js` | LLM + recherche gratuits / tous les providers, pools, révélation (Premium) |
| Sources | `sources.js` | Analyse lecture seule (gratuit) / actions, pools, routage (Premium) |
| Recherche | `search-basic.js` | Recherche web gratuite (résultats, sans LLM) |
| DeepSearch | `deepsearch.js` | Premium : corpus + web, réponse citée, historique, modèles, usage, aide |
| Corpus | `corpus-basic.js` + `corpus.js` + `corpus/*` | État/teaser (gratuit) / administration complète (Premium) |
| Premium | `premium.js` | Module plein écran : Dashboard, Logs, Activité, DeepSearch, Corpus, Sources, Modèles, Clés API, Usage, Licence |
| Modèles | `models-basic.js` + `sources.js` | Modèle gratuit (Groq/NIM/Cetas) / catalogue complet, budgets, timeouts (Premium) |
| Apps | `clients.js` + `clients-premium.js` | Socle commun / analytique, scopes, quotas, export (Premium) |
| Chat | `chat.js` | Chat intégré, threads, SSE |
| Activité | `activity.js` + `activity-basic.js` | Santé opérationnelle (gratuit) / journal, exploration, tendances, détail (Premium) |
| Logs | `logs.js` + `logs-basic.js` | Diagnostic (gratuit) / live, facettes, détail, inférence (Premium) |
| Service (Premium) | `service.js` | Statut, redémarrage, arrêt, cache |
| Métriques (Premium) | `metrics.js` + `observability.js` | Live, sources, budget, lenteurs, alertes |
| Paramètres | `settings.js` | Général/apparence/compte/sécurité (gratuit) + IA/intégrations/plugins/développeur/données (Premium) |
| Documentation | `docs.html` | Documentation publique intégrée |

La navigation est gérée par `admin/js/init.js`. Le chargement des modules est différé par page.

---

## 3. Authentification et CSRF

- Toutes les pages admin exigent une session valide.
- `admin/login.html` gère mot de passe et 2FA.
- `admin/utils.js` ajoute automatiquement :
  - `credentials: include` ;
  - `X-CSRF-Token` sur les méthodes mutantes ;
  - redirection vers le login sur `401` ;
  - renouvellement du token CSRF depuis l'en-tête de réponse.
- Les actions destructrices demandent une confirmation.

---

## 4. Comportements notables

### Vues des listes (Miniatures / Détail / Liste)

Les principales listes proposent un sélecteur de vue dans leur en-tête :
**Activité** (gratuit et Premium), **Logs** (gratuit et Premium), **journal du
Dashboard Premium**, **Apps** et **Corpus** (vue d'ensemble). La page
**Sources** utilise une grille de cartes et un tiroir de détails : elle n'a pas
de sélecteur Miniatures / Détail / Liste.

- **Miniatures** : grille compacte, champs essentiels (2 colonnes sur tablette/
  desktop, **1 colonne sur mobile** pour rester lisible).
- **Détail** : une colonne, tous les champs avec libellés.
- **Liste** : tableau/liste compacte d'origine.

Le choix est mémorisé par panneau. **Derniers appels** s'ouvre en miniatures
par défaut (1 colonne sur mobile, 2 colonnes au-delà de 640 px) ; le mode Liste
reste disponible.

### Dashboard (gratuit)

- Vue **opérationnelle** : état du service, requêtes 24 h, erreurs 5xx, taux de
  succès, CPU/RAM/disque, température.
- Auto-refresh toutes les 30 s.
- Liens vers Activité API, Logs, Santé serveur et Chat.

### Dashboard Premium

- **Analytique LLM** : tokens, coût, latence p50/p95, cache hit.
- Requêtes par modèle, qualité de service, top applications/modèles/IP/routes.
- Périodes 24 h / 7 j / 30 j, comparaison avec la période précédente.
- Drawer de détail par KPI et journal filtrable par facettes.

| Bloc | Gratuit (défaut) | Premium |
|---|---|---|
| Statut du service (DB, version) | ✅ | ✅ |
| Requêtes | ✅ 24 h | ✅ 24 h / 7 j / 30 j |
| Erreurs 5xx + taux de succès | ✅ | ✅ |
| CPU / RAM / Disque | ✅ | ✅ |
| Température | ✅ | ✅ |
| Tokens | ❌ | ✅ |
| Coût LLM | ❌ | ✅ |
| Latence p50/p95 | ❌ | ✅ |
| Cache hit | ❌ | ✅ |
| Requêtes par modèle | ❌ | ✅ |
| Qualité de service détaillée | ✅ basique | ✅ donuts + détail |
| Top modèles / apps / IP / routes | ❌ | ✅ |
| Drawer de détail par KPI | ❌ | ✅ |
| Périodes 7 j / 30 j + comparaison | ❌ | ✅ |
| Journal filtrable (facettes) | ❌ | ✅ |
| Auto-refresh 30 s | ✅ | ✅ |

La version Premium contient **tous** les blocs ; la version gratuite est la vue
opérationnelle par défaut. Le mode Premium et la page courante sont conservés
au rafraîchissement du navigateur.

### Activité (gratuit)

- Fenêtre fixe de **24 h**.
- KPI : requêtes, taux d'erreur, latence p50/p95.
- Graphe succès / erreurs et dernières erreurs.
- **Derniers appels paginés par 10** : filtre Tous/Erreurs, recherche route/app, refresh manuel.

### Activité Premium

- Vue d'ensemble complète : tokens, coût, cache hit, requêtes par modèle,
  top modèles/apps/IP/routes.
- Onglets **Explorer**, **Tendances**, **Appels lents**, **Journal des appels**,
  **Feedback**.
- Journal complet : facettes modèle/app/IP, tri, pagination 10/page, **drawer**
  (request_id, waterfall, logs serveur), **export CSV/JSON**.
- Plage 1 h → 30 j, filtre appels IA, auto-refresh 10 s.
- Badge des erreurs récentes dans le menu.

| Bloc | Gratuit (défaut) | Premium |
|---|---|---|
| Fenêtre 24 h | ✅ | ✅ |
| KPI requêtes / erreurs / p50 / p95 | ✅ | ✅ |
| Graphe succès / erreurs | ✅ | ✅ |
| Dernières erreurs | ✅ | ✅ |
| Derniers appels paginés par 10 (statut, recherche) | ✅ | ✅ |
| Tokens / coût / cache hit | ❌ | ✅ |
| Top modèles/apps/IP/routes | ❌ | ✅ |
| Explorer / Tendances / Appels lents | ❌ | ✅ |
| Journal complet (facettes, tri, pagination) | ❌ | ✅ |
| Détail d'un appel (request_id, waterfall, logs) | ❌ | ✅ |
| Export CSV / JSON | ❌ | ✅ |
| Feedback | ❌ | ✅ |
| Auto-refresh 10 s / plage 1 h–30 j | ❌ | ✅ |

### Logs (gratuit)

- Derniers **100 logs** sur **24 h**.
- Filtre **niveau** (tous / errors / warnings) et **recherche texte**.
- Compteurs total / errors / warnings / info, refresh manuel, effacer la vue.

### Logs Premium

- **Live** (3 s), pause/reprise, badge Live.
- Filtres **niveau + catégories** (auth, llm, search, routing, cache, corpus,
  http, system), **plage temporelle**, **bruit**.
- **Graphique d'activité** cliquable.
- **Détail d'un log** (request_id, logs liés, copie).
- Mode **Système / Inférence** (tokens, coût, latence).
- **Export JSONL**.

| Bloc | Gratuit (défaut) | Premium |
|---|---|---|
| 100 derniers logs / 24 h | ✅ | ✅ |
| Niveau (tous/errors/warnings) | ✅ | ✅ |
| Recherche texte | ✅ | ✅ |
| Compteurs total/errors/warnings | ✅ | ✅ |
| Live / pause (3 s) | ❌ | ✅ |
| Filtres catégories | ❌ | ✅ |
| Plage temporelle (15 min/1 h/24 h/7 j) | ❌ | ✅ |
| Mode bruit | ❌ | ✅ |
| Graphique d'activité | ❌ | ✅ |
| Détail d'un log / request_id | ❌ | ✅ |
| Mode Inférence (tokens, coût, latence) | ❌ | ✅ |
| Export JSONL | ❌ | ✅ |
| Effacer la vue locale | ✅ | ✅ |

### Recherche web (gratuit)

- Entrée **Recherche** dans la navigation principale.
- Recherche multi-sources via `/search` : résultats (titre, URL, extrait, source).
- Nombre de résultats (5/10/20) et période (24 h → 1 an).
- Pas de corpus, de synthèse LLM, d'historique, d'export ni de feedback.
- Carte d'upsell vers **DeepSearch Premium**.

### DeepSearch Premium

- Entrée **DeepSearch** dans la sidebar Premium.
- Corpus + web, **réponse citée**, Fast/Deep, choix du modèle, sources max,
  corpus max, période.
- **Historique**, **catalogue des modèles**, **usage/coûts**, **export
  `.md`/`.json`**, **feedback**.
- `/deepsearch` reste protégé par licence (`402` sans licence).

| Bloc | Gratuit (Recherche) | Premium (DeepSearch) |
|---|---|---|
| Recherche web + résultats | ✅ | ✅ |
| Nombre de résultats / période | ✅ | ✅ |
| Corpus interne | ❌ | ✅ |
| Réponse citée LLM | ❌ | ✅ |
| Fast/Deep + modèle + limites | ❌ | ✅ |
| Historique / modèles / usage | ❌ | ✅ |
| Export / feedback | ❌ | ✅ |

### Métriques Premium

- Onglets **Serveur**, **Sources**, **Budget** et **Alertes**.
- Live toutes les 5 s.
- Historique d'une heure.
- Graphiques SVG.
- Cache et circuit breaker.
- Seuils d'alerte modifiables.
- Accessible uniquement via **⭐ Premium → Métriques**.

### Services Premium

- Statut du service (en marche / arrêté).
- Redémarrage et arrêt.
- Vidage du cache et rechargement.
- Bouton **Santé serveur** vers **Métriques**.
- Accessible uniquement via **⭐ Premium → Services**.

### Sources (gratuit)

- Vue **Sources Analytics** en **lecture seule**.
- KPI : groupe actif, sources saines, providers payants, clés vivantes, prochain
  tirage.
- Grille de cartes : logo, nom, description, groupe et type (`gratuit` /
  `clé`). Un clic ouvre un **tiroir de détails** à droite (plein écran sur
  mobile).
- Détails : état, succès / réponses vides / erreurs, latence, quota, pool,
  canary, dernière utilisation, dernière erreur.
- Bouton **Historique** vers **Métriques → Sources**.
- Aucune action : pas de test, pas de toggle, pas de changement de groupe, pas
  de plafond.
- Les sections **Pools & rotation** et **Routage** sont réservées au Premium.

### Sources Premium

- Reprend toute la vue analytique du gratuit (grille de cartes + tiroir).
- **Pools & rotation** : clés masquées, état `alive` / `dead` / `cooldown` et
  fin de pause.
- **Routage** : groupes, membres utilisables avec leur poids, nombre d'outils,
  dernier usage et prochain tirage.
- **Actions dans le tiroir** : activer / désactiver, changer de groupe, tester
  (un appel réel, 1 test / 10 s).
- Le **plafond payant** reste global, dans la bannière.
- Bouton **Historique** vers **Métriques → Sources**.

### Modèles (gratuit)

- Modèle de chat courant et dernier modèle servi.
- Choix parmi les modèles **gratuits** : Groq, NIM, Cetas.
- Bouton **Catalogue complet** → **⭐ Premium → Modèles**.
- Pas de budgets ni de timeouts.

### Modèles Premium

- Catalogue complet (exemples : Mistral, OpenCode, LiteLLM, endpoint custom).
  Le client peut utiliser d'autres modèles via LiteLLM ou un endpoint custom.
- Choix du modèle de chat.
- **Tester le modèle** : appel réel court, latence, tokens, coût estimé.
- **Providers** : clé configurée ou absente, endpoint, nombre de modèles,
  blocage d'authentification éventuel.
- **Budget mensuel** : dépensé / plafond / reste, jauge, alerte à 80 %.
- Budgets : `max_tokens` outils/synthèse, marge raisonnement, timeouts.
- Dernier modèle servi.

### Apps (gratuit)

- Liste des apps, stats globales, création, logs, plan, enrichissement,
  clé, activation/désactivation, suppression.
- Le socle est identique à la version Premium.

### Apps Premium

- **Scopes & restrictions** : modèles, sources, **plug-ins autorisés** et
  **outils MCP autorisés** par application. Aucune sélection de plug-in =
  aucun accès.
- **Export & audit** : export des logs, **export RGPD complet** et
  **suppression RGPD** des données de l'app (avec sauvegarde préalable).

- Bouton **⭐** sur chaque app → tiroir Premium avec trois onglets.
- **Analytique** : tokens, coût, latence p50/p95, erreurs, tendances
  24 h / 7 j / 30 j, top modèles/sources, cache.
- **Sécurité & quotas** : scopes, modèles et sources autorisés, rate limit,
  concurrence et plafond quotidien.
- **Export & audit** : export CSV/JSON des logs et historique des changements.

### Clients

- Cartes par client.
- Plan et enrichissement.
- Credentials affichés une seule fois.
- Régénération et suppression.
- Logs et statistiques.

### Corpus (gratuit)

- État de l'index : installé / non installé, version, dernière indexation.
- Compteurs : chunks, collections, taille, schéma.
- Explique que le corpus est un **add-on payant** (artefact privé, non inclus).
- CTA **Activer Premium** / **Ouvrir le Corpus Premium**.

### Corpus Premium

- Vue d'ensemble, collections, explorateur, recherche, santé/qualité.
- Édition, surcharge, suppression, restauration.
- Historique, vérification, doublons, réindexation.
- L'add-on corpus est requis pour le contenu.
- L'API `POST /rag/search` expose le même retrieval pour les applications
  clientes ; l'ancienne page admin RAG a été retirée (redondante avec
  **Corpus → Recherche**).

| Bloc | Gratuit (état) | Premium (administration) |
|---|---|---|
| État + compteurs | ✅ | ✅ |
| Collections / explorateur / recherche | ❌ | ✅ |
| Santé / qualité / doublons | ❌ | ✅ |
| Édition / historique / réindexation | ❌ | ✅ |

### Clés API (gratuit)

- LLM : **Nim, OpenRouter, DeepSeek, Groq**.
- Recherche : **Tavily, Brave, Exa, You.com, Parallel, Oxylabs, Firecrawl**.
- SearXNG (URL + clé optionnelle).
- Valeurs masquées, statut configuré/à configurer, sauvegarde `.env`.
- Pas de pools, révélation, copie, tests, cookies ni ajout de clé.

### Clés API Premium

- Ajoute **FreeLLMAPI / Cetas, Mistral, OpenCode Go/Zen, Anthropic, OpenAI,
  Grok, Qwen, Xiaomi Mimo**, endpoint custom et **LiteLLM** (`URL`, clé et
  `LITELLM_MODEL`).
- **OpenCode Go** est annoté « via LiteLLM (en-tête) ».
- **Groq** et **Nim** sont natifs (sans LiteLLM).
- Pools de clés, révélation, copie, tests, cookies Agent Reach, GitHub,
  ajout de clé personnalisée.

| Bloc | Gratuit | Premium |
|---|---|---|
| LLM Nim / OpenRouter / DeepSeek / Groq | ✅ | ✅ |
| Recherche Tavily/Brave/Exa/You.com/Parallel/Oxylabs/Firecrawl | ✅ | ✅ |
| SearXNG | ✅ | ✅ |
| FreeLLMAPI / Mistral / Anthropic / OpenAI / Grok / Qwen / Mimo | ❌ | ✅ |
| OpenCode Go/Zen | ❌ | ✅ |
| LiteLLM / endpoint custom | ❌ | ✅ |
| Pools / révélation / tests / cookies | ❌ | ✅ |

### Premium

- Entrée **⭐ Premium** en haut de la sidebar (remplace « Ouvrir le Chat »).
- Ouvre un **module plein écran** avec sa propre sidebar : Dashboard, Logs,
  Activité, DeepSearch, Corpus, Sources, Modèles, Clés API, Usage, Licence,
  Retour à l'application.
- Sans licence : les entrées Premium sont **grisées** (badge Premium) ;
  l'écran **Licence** invite à coller un passe `nws-prem-…`.
- Avec licence : les mêmes modules existants sont réutilisés (aucune duplication).
- Les paramètres affichent un rappel premium ; l'enrichissement corpus d'un client
  est refusé sans licence.

### Paramètres (gratuit)

- **Général** : nom complet, nom d'affichage, langue, fuseau horaire et
  **nom de l'assistant**.
- **Apparence** : thème, taille de police, animations, largeur des messages.
- **Compte** : mot de passe, sessions actives.
- **Sécurité** : 2FA avec secret TOTP affiché **uniquement** à l'activation (jamais relu ensuite).
- **Danger** : déconnexion globale, réinitialisation des préférences.
- Les sections Premium sont masquées, avec une carte d'upsell.

### Paramètres Premium

- **IA** : system prompt, style de réponse, vitesse de recherche, marqueurs de
  refus.
- **Intégrations** : webhooks (les clients API sont gérés dans **Apps**).
- **Plug-ins** : catalogue de connecteurs, serveurs MCP et skills.
  En gratuit, le catalogue reste **visible en lecture seule** ; installation et
  configuration exigent Premium.
- **Développeur** : webhooks (URL, secret, événements, retries), niveau,
  format, redaction et **sampling** des logs, feature flags (`streaming`, `rag`,
  `deepsearch`, `anonymous`, `debug`), clés & providers, limites effectives,
  playground/inspecteur API, migrations et vacuum.
- **Données** : stockage, export JSON/CSV/**Markdown**, **import** de
  conversations/réglages, rétention et **purge automatique**, sauvegardes
  (création, téléchargement, préparation de restauration), vacuum, usage,
  corpus et anonymisation IP.
- Le **nom de l'assistant** reste dans **Général**, donc disponible dans les
  deux versions.

---

## 5. Documentation intégrée

Le lien **Documentation** de la sidebar ouvre `/guides` (documentation publique).
En production, `/admin/docs` redirige vers `/guides` sauf si
`ADMIN_ALLOW_DOCS=true` (page admin avec session requise).

La page sert `admin/docs.html`. Elle présente :

- une navigation par sections ;
- un rendu Markdown des documents publics ;
- une recherche sur les titres ;
- des liens profonds par hash (`#doc=...`).

Les documents sont chargés depuis `/admin/docs/file/<nom>.md` et rendus par `marked`.

La même documentation est publique sur `/guides` (et `/guides/file/<nom>.md`),
sans session admin : c'est le point d'entrée d'un client qui découvre le produit.
`GET /admin/api/diagnostic` (session admin) renvoie version, commit, schéma,
disque et dernière sauvegarde.

---

## 6. PWA

- Manifest : `admin/manifest.json`.
- Service worker : `admin/service-worker.js`.
- Stratégies : stale-while-revalidate pour les assets, network-first pour le HTML, fallback offline vers `/admin/index.html`.
- Enregistrement uniquement en HTTPS.
- La version du cache doit être incrémentée après un changement d'asset.

> `admin/pwa.js`, `admin/js/pwa.js` et `admin/pwa.css` sont d'anciens artefacts non référencés par l'application actuelle.

---

## 7. Accessibilité

Points déjà présents :

- `alt` sur les logos ;
- `aria-label` sur certains boutons ;
- `prefers-reduced-motion` ;
- responsive et safe-area.

Améliorations recommandées :

- remplacer les `div` cliquables par des liens/boutons focusables ;
- ajouter `aria-live` aux toasts ;
- ajouter un lien d'évitement vers le contenu ;
- ne pas bloquer le zoom (`user-scalable=no`) ;
- ajouter `focus-visible` sur les éléments interactifs.

---

## 8. Sécurité de l'interface

- Aucun secret réel ne doit être codé dans le HTML ou le JS.
- Les assets admin sont servis sans session, mais ne contiennent pas de données sensibles.
- Les valeurs révélées par `/admin/env/{key}/reveal` transitent uniquement après authentification.
- Une CSP stricte est appliquée en production ; adapter les sources si des assets externes sont ajoutés.
