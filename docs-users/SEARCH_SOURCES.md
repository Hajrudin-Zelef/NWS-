# SEARCH_SOURCES — Sources de recherche et routage

> Voir aussi : [SOURCE_HEALTH](./SOURCE_HEALTH.md), [DATASETS](./DATASETS.md), [AGENT](./AGENT.md), [CONFIGURATION](./CONFIGURATION.md)

---

## 1. Sources réellement disponibles

Le registre contient **15 sources** sélectionnables. Les modules `github` et `youtube` existent encore dans le code mais sont **retirés du produit** : ils ne sont ni enregistrés, ni routés, ni administrables.

| Source | Groupe | Type | Clé requise | Quota/jour indicatif |
|---|---|---|---|---|
| SearXNG | gratuit | Web | non (clé optionnelle) | illimité |
| Wikipédia FR | autre | Encyclopédie | non | illimité |
| Wikipédia EN | autre | Encyclopédie | non | illimité |
| News RSS | autre | Actualités | non | illimité |
| Research | autre | Recherche | non | illimité |
| Datasets | data | Données | non | illimité |
| Tavily | payant | Web | oui | 1 000 |
| Exa | payant | Web | oui | 1 000 |
| Brave | payant | Web | oui | 2 000 |
| Querit | payant | Web | oui | 1 000 |
| LangSearch | payant | Web | oui | 1 000 |
| You.com | payant | Web | oui | 1 000 |
| Parallel | payant | Web | oui | 500 |
| Oxylabs | payant | Web | oui | 500 |
| Firecrawl | payant | Web | oui | 1 000 |

Les quotas sont des valeurs de registre, pas une facturation réelle. Le coût déclaré (`free`/`paid`) sert au routage et à l'administration.

**Gratuit par défaut** : SearXNG et les sources sans clé (Wikipédia, News RSS,
Research, Datasets). Les providers payants (Tavily, Exa, Brave, Querit,
LangSearch, You.com, Parallel, Oxylabs, Firecrawl) nécessitent une **clé** et
sont soumis au plafond quotidien.

**Non disponibles dans cette version** : DuckDuckGo, SerpApi, Perplexity, YaCy…
(voir §7). Le **search natif** des fournisseurs LLM (OpenAI, Anthropic, DeepSeek,
OpenRouter) **n'est pas utilisé** : l'application s'appuie sur les sources
ci-dessus via son propre *function-calling*.

---

## 2. Groupes

Quatre groupes coexistent :

- `payant` : sources à clé, soumises au plafond quotidien.
- `gratuit` : SearXNG, utilisée en secours.
- `data` : datasets.
- `autre` : encyclopédies, actualités, research.

Un groupe peut être forcé par `settings.source_groups.<outil>`. Sinon, la règle intégrée prévaut, puis le coût déclaré.

Le groupe `payant` est **prioritaire dès qu'au moins une source payante est utilisable**. Les groupes `data` et `autre` ne sont choisis que pour les intentions correspondantes. Le groupe `gratuit` ne contient que SearXNG.

---

## 3. Sélection et rotation

### Sources par requête selon le plan

Le nombre de sources interrogées en parallèle dépend du plan :

| Plan | Sources `/chat` et `/search` |
|---|---:|
| `basic` | 1 |
| `standard` | 2 |
| `unlimited` | 3 |

`route_query` retourne une seule source ; `route_multi` en retourne
jusqu'au nombre autorisé par le plan, en évitant les doublons d'encyclopédie.
Les résultats sont fusionnés par RRF (`sources.merge.rrf_merge`). Le niveau de
complexité ne change pas ce nombre : il change le tier du modèle.

Pour le deepsearch, `route_multi` peut retourner jusqu'à trois sources, dans la
limite de `max_sources` du plan.

### Rotation équitable pondérée

- Poids = `max(1, (priorité - 50) // 5)`.
- Tavily a le poids le plus élevé, puis You.com/Exa/Brave, puis SearXNG.
- Un cycle sert chaque source utilisable une fois.
- La première source d'un nouveau cycle n'est pas la dernière servie du cycle précédent.
- `peek()` permet de connaître la prochaine source sans la consommer.

### Source utilisable

Une source est candidate si :

1. elle n'est pas désactivée (`DISABLED_SOURCES` ou `plugins.disabled_sources`) ;
2. elle est présente dans le registre ;
3. sa clé est disponible ;
4. son circuit n'est pas ouvert ;
5. sa santé n'est pas `down` ;
6. pour une source payante, le plafond global n'est pas atteint ;
7. son quota quotidien n'est pas épuisé.

---

## 4. Budget et quotas

- Compteurs persistés dans `data/budget.json`.
- Remise à zéro au changement de date.
- Réservation **avant** l'appel : un échec ou un timeout consomme quand même le quota.
- `paid_used` = somme des quotas consommés.
- `paid_cap` = `settings.sources.paid_daily_cap` ; `0` signifie illimité.
- Plafond atteint : toutes les payantes deviennent inutilisables, retour au groupe gratuit.

Le plafond s'administre dans **Sources** ou via `POST /admin/settings`.

---

## 5. Exécution et fusion

Le pipeline applique :

- jusqu'à **6 workers** ;
- **10 s** par source ;
- **12 s** au total ;
- un fallback gratuit si le groupe payant ne renvoie aucun résultat.

La fusion RRF :

- normalise les URLs (schéma, hôte, `www`, slash final, paramètres de tracking) ;
- calcule `poids / (60 + rang)` ;
- déduplique par URL canonique ;
- limite à **3 résultats par domaine** ;
- nettoie le HTML, tronque les snippets à 500 caractères et les contenus à 3 000 caractères.

La limite demandée est `max(max_results * 3, 10)` avant nettoyage.

---

## 6. Contrat d'un adaptateur

Un adaptateur de source expose une fonction de recherche :

```python
search(query: str, max_results: int, time_range: str | None = None) -> list[dict]
```

Chaque résultat doit contenir au minimum :

```json
{"title": "...", "url": "https://...", "snippet": "..."}
```

Règles :

- URL non vide, schéma `http` ou `https`, hôte présent ;
- réponse non-liste ignorée avec un avertissement ;
- déduplication par URL normalisée ;
- erreurs classées (`auth`, `quota`, `network`, `parse`, `unknown`) ;
- timeout court et gestion des statuts HTTP.

Tavily et You.com acceptent un pool de clés `_2` à `_9`. Les autres sources utilisent une clé unique.

---

## 7. Sources retirées ou hors périmètre

Les éléments suivants ne sont **pas** des sources actives :

- GitHub (module conservé, non routé) ;
- YouTube (module conservé, non routé) ;
- Perplexity, DuckDuckGo, **SerpApi**, YaCy, Just Scrape, Bright Data,
  Agent Reach.

Le prompt système peut encore mentionner d'anciennes sources : c'est un reliquat documentaire, pas une capacité disponible.

---

## 8. Réglages utiles

| Réglage | Effet |
|---|---|
| `DISABLED_SOURCES` | Désactive des sources au démarrage |
| `plugins.disabled_sources` | Désactive des sources depuis l'UI |
| `source_groups.<outil>` | Force un groupe |
| `sources.paid_daily_cap` | Plafond quotidien payant |
| `SEARXNG_URL` | Instance SearXNG |
| `SEARXNG_LANGUAGE`, `SEARXNG_SAFESEARCH`, `SEARXNG_ENGINES` | Comportement SearXNG |

Les timeouts du registre sont informatifs : le pipeline impose ses propres limites de 10 s et 12 s.

---

## 9. Interface d'administration

Deux pages complémentaires, sans doublon :

| Page | Accès | Rôle |
|---|---|---|
| **Sources** | gratuit | Observer : KPI, état, latence, erreurs, quotas, pool, canary, dernière utilisation |
| **Sources** | Premium | Tout le gratuit + **Pools & rotation**, **Routage** et actions de pilotage |

La grille affiche le logo, le nom, la description, le groupe et le type
(`gratuit` / `clé`). Le détail s'ouvre dans un **tiroir** : état,
succès/erreurs, latence, quota, pool, canary, dernière utilisation et dernière
erreur.

Le gratuit est une vue **lecture seule** : aucune action. Le Premium reprend
cette vue et ajoute les sections **Pools & rotation** et **Routage**, ainsi que
les actions dans le tiroir (activer/désactiver, changer de groupe, tester) et le
plafond payant dans la bannière. Le bouton **Historique** renvoie vers
**Métriques → Sources** pour les appels, erreurs et percentiles.
