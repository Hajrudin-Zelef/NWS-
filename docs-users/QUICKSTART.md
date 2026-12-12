# QUICKSTART — Premiers pas en 10 minutes

> Voir aussi : [INSTALL](./INSTALL.md), [API](./API.md), [ADMIN_UI](./ADMIN_UI.md)

---

## 1. Démarrer

```bash
cp .env.example .env
# Renseigner au minimum la clé du modèle et le mot de passe admin
docker compose up -d
curl http://127.0.0.1:4500/health
```

---

## 2. Se connecter à l'admin

1. Ouvrir `http://127.0.0.1:4500/admin`.
2. Se connecter avec `ADMIN_USER` et le mot de passe configuré.
3. Si la 2FA est activée, saisir le code TOTP.

---

## 3. Créer une application

1. Aller dans **Apps**.
2. Cliquer sur **Créer un client**.
3. Choisir un plan (`basic`, `standard`, `unlimited`).
4. Copier la clé `ws_...` et le secret `cs_...` : ils ne seront plus affichés.

---

## 4. Premier appel

### Chat

```bash
curl -s -X POST http://127.0.0.1:4500/chat \
  -H "X-API-Key: ws_votre_cle" \
  -H "Content-Type: application/json" \
  -d '{"message":"Bonjour"}'
```

### Recherche

```bash
curl -s "http://127.0.0.1:4500/search?q=python&max_results=5" \
  -H "X-API-Key: ws_votre_cle"
```

Dans l'admin, la page **Recherche** propose la même recherche web gratuitement
(résultats sans LLM) ; **DeepSearch Premium** ajoute le corpus et la réponse citée.

### RAG

```bash
curl -s -X POST http://127.0.0.1:4500/rag/search \
  -H "X-API-Key: ws_votre_cle" \
  -H "Content-Type: application/json" \
  -d '{"query":"installation","limit":3}'
```

> **Premium** : `/rag` et `/deepsearch` exigent une **licence d'instance**
> `nws-prem-…`. Sans licence, la requête renvoie `402 Premium requis`.
> Activation : `POST /premium/license/activate` (session admin).

---

## 5. Vérifier les sources

1. **Sources** (gratuit) : grille de cartes en lecture seule. Cliquer une carte
   pour ouvrir le tiroir (état, succès/erreurs, latence, quota, pool, canary).
2. **⭐ Premium → Sources** : même vue + **Pools & rotation**, **Routage** et les
   actions.
3. Vérifier le groupe actif et le plafond payant.
4. Tester une source avec **Tester** (appel réel, Premium).
5. Désactiver une source si nécessaire (Premium).

> Gratuit par défaut : **SearXNG** + Wikipédia/News/Research/Datasets. Les
> providers payants (Tavily, Exa, Brave, Querit, LangSearch, You.com, Parallel,
> Oxylabs, Firecrawl) exigent une clé. DuckDuckGo et SerpApi ne sont pas
> disponibles.

---

## 6. Fournir et vérifier le corpus

Le corpus **n'est pas inclus** par défaut. Deux options :

- **votre corpus** : copier/monter vos fichiers dans `CORPUS_DIR` ;
- **corpus fourni** (add-on payant) : récupérer l'artefact privé, puis
  `python scripts/corpus_sync.py --repo <depot> --corpus <base> --apply`.

> L'accès `/rag` est **premium** : une licence d'instance est requise en plus
> de la clé client.

L'index se construit au premier accès (`ensure_index`). Vérifier :

1. Aller dans **Corpus**.
2. Consulter **Vue d'ensemble**.
3. Vérifier le nombre de chunks et la version.
4. Lancer une recherche.
5. Reconstruire l'index si nécessaire.

---

## 7. Activer Premium (optionnel)

1. Cliquer **⭐ Premium** en haut de la sidebar.
2. Si aucune licence n'est active, l'écran **Licence** s'ouvre.
3. Coller le passe `nws-prem-…` fourni par l'éditeur, puis **Activer**.
4. Le badge passe à « Licence active » ; les modules Premium (Dashboard
   analytique, Logs, Activité, DeepSearch, Corpus, Sources, Modèles, Clés API,
   Usage) sont débloqués. L'API `/rag/*` reste disponible pour les applications.

Alternative API : `POST /premium/license/activate` (session admin).

---

## 8. Observer

- **Recherche** : recherche web gratuite (résultats).
- **DeepSearch** : corpus + réponse citée (Premium).
- **Corpus** : état + add-on (gratuit), administration complète (Premium).
- **Dashboard** : santé opérationnelle (gratuit), analytique LLM (Premium).
- **Activité** : appels paginés par 10 (gratuit), analyse complète (Premium).
- **Métriques** (Premium) : live, sources, budget, alertes.
- **Services** (Premium) : statut, redémarrage, arrêt, cache.
- **Logs** : diagnostic (gratuit), live/facettes/détail (Premium).

---

## 8. Étapes suivantes

- Lire [ARCHITECTURE](./ARCHITECTURE.md).
- Configurer les webhooks si nécessaire.
- Mettre en place les sauvegardes.
- Restreindre les origines CORS.
- Activer la 2FA.
- Lire [SECURITY](./SECURITY.md) avant une exposition publique.
