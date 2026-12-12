# FAQ — Questions fréquentes

> Voir aussi : [README](./README.md), [API](./API.md), [TROUBLESHOOT](./TROUBLESHOOT.md)

---

## Général

### Qu'est-ce que WebSearch Agent ?

Un agent de recherche web qui combine plusieurs sources, un LLM et un corpus documentaire pour produire des réponses citées.

### Combien de sources sont disponibles ?

**15 sources** sélectionnables. Les modules GitHub et YouTube existent encore mais ne sont plus routés.

### Quelle est la différence entre Sources (gratuit) et Sources Premium ?

Le gratuit affiche une vue **lecture seule** : grille de cartes et tiroir de
détails (état, succès/erreurs, latence, quota, pool, canary, dernière
utilisation, dernière erreur). Le Premium reprend cette vue et ajoute les
sections **Pools & rotation**, **Routage** et les actions : activer/désactiver,
changer de groupe, tester et régler le plafond payant.

### Le routeur utilise-t-il plusieurs sources par requête ?

En chat et `/search`, **une seule source** est sélectionnée par requête. Le deepsearch peut en utiliser plusieurs.

### Quels modèles sont utilisés ?

Le chemin nominal utilise le catalogue OpenCode Zen/Go. Le pool historique reste disponible en repli. Voir [MODELS](./MODELS.md).

### Le service fonctionne-t-il sans clé payante ?

Oui, avec SearXNG, Wikipédia, les flux RSS et les datasets. Les sources payantes améliorent la couverture.

---

## Installation

### Docker ou installation manuelle ?

Docker est recommandé pour un déploiement reproductible. L'installation manuelle convient au développement.

### Pourquoi le conteneur refuse-t-il de démarrer ?

Vérifier les variables obligatoires, les permissions de `data/`, la migration 002 et les logs.

### Puis-je utiliser plusieurs workers Uvicorn ?

Oui en **mode Échelle** (PostgreSQL + Redis). En **Simple**, utiliser un seul worker : sessions, CSRF et rate limit sont en mémoire.

### Où sont stockées les données ?

Dans `data/` : bases SQLite, settings, logs, overlay corpus. Voir [DATA_MODEL](./DATA_MODEL.md).

---

## Premium

### Pourquoi `/rag` ou `/deepsearch` renvoie `402` ?

Ces fonctions sont **premium** : il faut une **licence d'instance** `nws-prem-…`
active, en plus de l'authentification. Sans licence, le cœur gratuit reste
utilisable.

### Comment activer le premium ?

1. Recevoir la clé `nws-prem-…` de l'éditeur.
2. Configurer `NWS_PREMIUM_PUBLIC_KEY` (clé **publique**, non secrète).
3. Dans l'admin : **⭐ Premium** → **Licence**, coller le passe puis **Activer**.
   Alternative API : `POST /premium/license/activate` avec `{"key": "nws-prem-…"}`
   (session admin).
4. Vérifier `GET /premium/license/status` → `licensed: true`.

### DuckDuckGo ou SerpApi sont-ils disponibles ?

Non. Le gratuit repose sur **SearXNG** et les sources sans clé (Wikipédia, News
RSS, Research, Datasets). Les providers payants sont Tavily, Exa, Brave, Querit,
LangSearch, You.com, Parallel, Oxylabs et Firecrawl.

### Le search natif d'OpenAI/Anthropic est-il utilisé ?

Non. L'application utilise ses propres sources via *function-calling*. Les clés
OpenAI/Anthropic/DeepSeek/OpenRouter servent aux **modèles**, pas à activer un
search natif du fournisseur.

### Le corpus est-il inclus ?

Non. Le corpus fourni est un **add-on payant**, livré hors dépôt et hors image.
Voir [CORPUS](./CORPUS.md).

---

## API

### Quelle authentification choisir ?

les jetons JWT (style OAuth2) pour les applications distribuées ; clé API pour les intégrations serveur simples ; session admin pour l'interface.

### Où trouver la clé API ?

Dans **Apps**. Elle n'est affichée qu'à la création ou à la régénération.

### Pourquoi `403 Scope insuffisant` ?

Le client n'a pas le scope requis (`read` ou `write`). Modifier ses scopes dans l'admin.

### Pourquoi `401` après un redémarrage ?

Une session admin ou un jeton peut être invalidé. Se reconnecter ou demander un nouveau jeton.

### Le streaming est-il disponible ?

Oui, via `POST /chat` avec `"stream": true` et le plan `standard` ou `unlimited`.

### Comment faire un follow-up ?

Conserver le `thread_id` renvoyé par le premier `/chat` et le transmettre au suivant.

---

## Recherche

### Pourquoi aucun résultat ?

Vérifier la source active, la clé, la santé, le circuit, le quota et le plafond payant. Voir [SOURCE_HEALTH](./SOURCE_HEALTH.md).

### Pourquoi les sources gratuites sont-elles peu utilisées ?

Dès qu'une source payante est disponible, le groupe `payant` est prioritaire. Le gratuit sert surtout de secours.

### Puis-je désactiver une source ?

Oui, dans **⭐ Premium → Sources** (ouvrir la carte puis le tiroir), ou via
`DISABLED_SOURCES` / `plugins.disabled_sources`.

### Qu'est-ce que le plafond payant ?

Un plafond quotidien global (`sources.paid_daily_cap`) au-delà duquel les sources payantes sont ignorées.

---

## Corpus et RAG

### Où est stocké le corpus ?

Base en lecture seule dans `CORPUS_DIR`, overlay dans `data/corpus-overlay`, index dans `data/corpus.sqlite`.

### Comment ajouter un document ?

Via **Corpus → Explorateur**, ou en déposant un fichier dans l'overlay, puis en réindexant.

### Pourquoi une recherche RAG est vide ?

Vérifier le ratio, le nombre de termes, le seuil BM25, la version demandée et le mode cross-lingue.

### Le corpus est-il vectoriel ?

Non, l'index actuel est FTS5 (recherche lexicale), avec un rerank optionnel.

### Comment partager un chunk ?

Utiliser le lien signé `/c/{token}` généré par l'application.

---

## Deepsearch

### Quelle différence avec `/chat` ?

Le deepsearch utilise plusieurs sources, un budget dédié et une synthèse plus longue.

### Pourquoi `403` ?

Le plan `basic` n'autorise pas le deepsearch. Utiliser `standard` ou `unlimited`.

### Pourquoi `402` ?

Le budget LLM mensuel est épuisé.

### Le mode `deep` est-il plus profond ?

`deep` élargit la moisson web (jusqu'à +4 sources, dans la limite du plan) ; `fast` reste plus léger.

---

## Administration

### Comment activer la 2FA ?

Dans **Paramètres → Sécurité**, puis scanner le secret TOTP.

### Pourquoi une mutation admin échoue avec `403` ?

Le jeton CSRF est absent ou périmé. Recharger la page.

### Comment sauvegarder ?

Sauvegarder `data/` avec ses fichiers WAL, `data/.env`, `settings.json` et `corpus-overlay`. Voir [MIGRATIONS](./MIGRATIONS.md).

### Comment changer de modèle ?

Dans **Modèles** pour le chat, ou **DeepSearch Premium → Modèles** pour le deepsearch.

---

## Sécurité

### Où sont stockés les secrets ?

Dans `data/.env` et `settings.json` (`api_keys`), en `0600`. Les clés clients sont hashées.

### Les logs contiennent-ils des secrets ?

Ils sont rédigés par motif et par nom de champ. Vérifier tout de même avant de partager un log.

### Les conversations sont-elles anonymisées ?

Les IP peuvent l'être. Les conversations restent stockées en clair dans `threads.db`. Voir [PRIVACY](./PRIVACY.md).

### La documentation est-elle publique ?

Oui, la documentation `/guides` est publique. Ne jamais y mettre de secret, d'URL interne ou de donnée personnelle.
