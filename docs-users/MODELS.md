# MODELS — Fournisseurs, catalogue et budgets

> Voir aussi : [AGENT](./AGENT.md), [DEEPSEARCH](./DEEPSEARCH.md), [CONFIGURATION](./CONFIGURATION.md)

---

## 1. Deux chemins LLM

| Chemin | Usage | Provider |
|---|---|---|
| OpenCode Zen/Go | Chemin nominal de `/chat` et `/deepsearch` | OpenCode |
| Pool historique | Repli ou compatibilité | OpenRouter / DeepSeek / LiteLLM |

Le chat utilise `model_override` fourni par la route. Si aucun modèle n'est imposé, le pool historique peut être utilisé.

---

## 2. OpenCode

- Catalogue Zen/Go fusionné.
- En-tête `x-opencode-session` pour la session.
- Politique de raisonnement : effort `none`, `minimal` ou `low`.
- Modèle par défaut : `deepseek-v4.1-flash` (provider `go`).
- Les modèles gratuits sont marqués indisponibles hors OpenCode.
- Les modèles dont le prix de sortie dépasse **1,20 $ / 1M tokens** sont écartés.

### Paliers

| Palier | Condition indicative |
|---|---|
| `free` | Gratuit, souvent indisponible hors OpenCode |
| `eco` | Entrée ≤ 0,20 $ / 1M |
| `standard` | Entrée ≤ 1,50 $ / 1M |
| `high` | Au-delà |

Le palier du modèle doit être autorisé par le plan du client.

---

## 3. Pool historique

Le pool historique contient une dizaine de modèles classés par tier. La sélection est :

- aléatoire pondérée ;
- filtrée par tier ;
- ajustée par `ai.search_speed` (1, 2 ou 3 modèles, avec multiplicateur de timeout) ;
- protégée par un disjoncteur d'authentification (401 → provider bloqué 600 s).

Le pool est un mécanisme de repli : il ne doit pas être considéré comme le chemin principal.

---

## 4. Budget

| Élément | Valeur |
|---|---|
| Budget mensuel | 20 $ par défaut |
| Alerte | 80 % |
| Blocage | 100 % |
| Fichier | `data/llm_usage.json` |
| Réglage | `deepsearch.monthly_budget_usd` ou `LLM_MONTHLY_BUDGET_USD` |

Le budget est vérifié et débité par le deepsearch. Le chat estime et journalise son coût, mais ne débite pas le fichier de budget dans l'implémentation actuelle.

---

## 5. Tokens

| Élément | Valeur |
|---|---|
| Tokens outil | 300 |
| Tokens synthèse | 500 |
| Marge de raisonnement | 1 200 |
| Reprise maximale | 4 000 |
| Contexte thread | 16 000 |

Le comptage utilise `tiktoken` avec un repli `len / 4`.

---

## 6. Timeouts

Les modèles du pool ont des timeouts de 8 à 15 s, multipliés par 0,7 à 1,5 selon `search_speed`.

Un timeout déclenche le modèle suivant ou le fallback.

---

## 7. Administration

| Endpoint | Usage |
|---|---|
| `GET /admin/models` | Modèle courant, catalogue, réglages |
| `POST /admin/models` | Changer le modèle du chat |
| `GET /admin/api/models/catalog` | Catalogue Zen/Go |
| `GET/POST /admin/api/deepsearch/settings` | Modèle et budget deepsearch |

---

## 8. Diagnostic

- **Aucun modèle disponible** : vérifier la clé `OPENCODE_API_KEY` ou `OPENROUTER_API_KEY`, puis le catalogue.
- **Modèle refusé par le plan** : changer de plan ou choisir un tier autorisé.
- **Réponse vide** : le modèle a répondu sans contenu ; une nouvelle tentative est faite.
- **Coût anormal** : consulter **Métriques → Budget** et le journal d'appels.
- **Modèle gratuit indisponible** : comportement attendu hors OpenCode.
