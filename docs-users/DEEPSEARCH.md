# DEEPSEARCH — Recherche approfondie

> Voir aussi : [RAG_API](./RAG_API.md), [MODELS](./MODELS.md), [API](./API.md)

---

## 1. Principe

Le deepsearch combine plusieurs sources web et, si disponible, le corpus documentaire. Il produit une réponse synthétique citée.

Contrairement au chat, il utilise **plusieurs sources** et un pipeline de synthèse dédié.

La **recherche web simple** est gratuite : page **Recherche** de l'admin, via
`GET /search` (résultats web, sans LLM). Le **deepsearch** (corpus + synthèse
citée) est **Premium**.

---

## 2. Accès

- **Recherche web gratuite** : page **Recherche** de l'admin → `GET /search`.
  Résultats web (titre, URL, extrait), sans corpus ni synthèse LLM.
- **Licence d'instance premium obligatoire** : sans licence `nws-prem-…` active,
  `POST /deepsearch` (et l'appel admin) → **`402 Premium requis`**.
- `POST /deepsearch` : clé client avec scope `read`, **plan** autorisant le
  deepsearch **et** licence premium.
- `POST /admin/api/deepsearch/run` : session admin **et** licence premium.
- Plans : `standard` et `unlimited` ; `basic` est refusé en `403` (même avec licence).
- Budget épuisé : `402`.
- Concurrence saturée : `429` avec `Retry-After: 2`.

---

## 3. Requête

```json
{
  "question": "Quelles sont les limites du cache ?",
  "mode": "fast",
  "use_corpus": true,
  "use_web": true,
  "include_answer": true,
  "max_sources": 8,
  "corpus_limit": 6,
  "language": "fr"
}
```

| Champ | Contraintes |
|---|---|
| `question` | 3 à 500 caractères |
| `mode` | `fast` ou `deep` |
| `use_corpus` | booléen |
| `use_web` | booléen |
| `include_answer` | booléen |
| `max_sources` | 3 à 15, plafonné par le plan |
| `corpus_limit` | 1 à 10 |
| `time_range` | optionnel |
| `include_domains` / `exclude_domains` | optionnels |
| `language` | langue de la synthèse (optionnel) |
| `model` | optionnel |

> `mode=deep` élargit la moisson web (jusqu'à +4 sources, dans la limite du plan).
> `language` oriente la langue de la réponse synthétisée.

---

## 4. Traitement

1. Vérification du plan, du budget et de la concurrence.
2. Recherche RAG si `use_corpus` et couverture suffisante.
3. Sélection de plusieurs sources web si `use_web`.
4. Nettoyage et déduplication des sources.
5. Synthèse par LLM avec citations `[n]`.
6. Fallback extractif si le LLM échoue.
7. Journalisation de l'usage.

### Sources

- Le corpus est placé avant le web.
- Déduplication par URL et par signature de snippet.
- Les snippets de moins de 40 caractères sont ignorés.
- Maximum 3 résultats par domaine.
- Limite finale : `max_sources + corpus_limit`.

### Synthèse

- Le prompt impose de répondre uniquement depuis les sources.
- Les citations hors sources sont supprimées.
- Deux tentatives : 2 500 puis 4 000 tokens.
- Une réponse vide déclenche une nouvelle tentative.
- En cas d'échec total, une réponse extractive est produite avec `fallback=true`.

---

## 5. Réponse

```json
{
  "question": "...",
  "answer": "...",
  "sources": [],
  "queries": [],
  "coverage": 0.75,
  "fallback": false,
  "model": "...",
  "usage": {},
  "tools": [],
  "budget": {},
  "cached": false,
  "duration_ms": 1234
}
```

`coverage = min(1, sources / (max_sources + corpus_limit))`.

---

## 6. Cache

- TTL : 300 s.
- Taille : 500 entrées.
- Éviction FIFO.
- Clé : SHA-256 du payload **sans le modèle**.

Conséquence : changer de modèle peut renvoyer une réponse mise en cache.

---

## 7. Budget

- Fichier : `data/llm_usage.json`.
- Budget mensuel : réglage `deepsearch.monthly_budget_usd` ou `LLM_MONTHLY_BUDGET_USD`.
- Alerte à 80 %.
- Blocage à 100 % (`402`).
- Le coût est enregistré après la synthèse.
- L'usage est aussi ajouté au journal d'appels.

---

## 8. Modèles

Priorité :

1. `model` de la requête ;
2. réglage `deepsearch.model` ;
3. modèle par défaut du catalogue.

Le tier doit être autorisé par le plan. Les modèles gratuits sont marqués indisponibles hors OpenCode et les modèles trop chers sont écartés.

---

## 9. Administration

| Méthode | Chemin | Usage |
|---|---|---|
| `GET` | `/admin/api/deepsearch/settings` | Modèle, mode, budget |
| `POST` | `/admin/api/deepsearch/settings` | Mise à jour |
| `GET` | `/admin/api/deepsearch/usage` | Historique d'usage |
| `GET` | `/admin/api/models/catalog` | Catalogue des modèles |
| `POST` | `/admin/api/deepsearch/run` | Exécution depuis l'admin |

L'interface **Deepsearch** propose cinq onglets : Interroger, Historique, Modèles, Usage, Aide.

---

## 10. Limites

- Pas de streaming.
- `include_domains` et `exclude_domains` ne sont transmis qu'à Tavily.
- `time_range` dépend de la source.
- Le mode `deep` élargit la moisson web mais ne lance pas de second tour de recherche.
- Le cache inclut le modèle dans sa clé.
