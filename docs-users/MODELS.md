# MODELS — Fournisseurs, catalogue et budgets

> Voir aussi : [AGENT](./AGENT.md), [DEEPSEARCH](./DEEPSEARCH.md), [CONFIGURATION](./CONFIGURATION.md)

> **Le client choisit ses modèles et providers.** Les listes de ce document sont
> des **exemples validés pour les tests** et des entrées par défaut du catalogue.
> Elles ne sont ni exhaustives ni imposées : un client peut utiliser un autre
> modèle via LiteLLM (`litellm:custom`), un endpoint custom (`CUSTOM_LLM_*`) ou
> le catalogue OpenCode.

---

## 1. Deux chemins LLM

| Chemin | Usage | Provider |
|---|---|---|
| OpenCode Zen/Go | Chemin nominal de `/chat` et `/deepsearch` | OpenCode |
| Pool historique | Repli ou compatibilité | OpenRouter / DeepSeek / LiteLLM |

Le chat utilise `model_override` fourni par la route. Si aucun modèle n'est imposé, le pool historique peut être utilisé.

> **OpenCode est un défaut d'installation, pas une obligation.** Les modèles
> gratuits **Groq / NIM / Cetas** sont des providers indépendants. Le client
> peut choisir un autre modèle ou provider.

---

## 2. OpenCode

- Catalogue Zen/Go fusionné.
- En-tête `x-opencode-session` pour la session.
- Politique de raisonnement : effort `none`, `minimal` ou `low`.
- Modèle par défaut : `deepseek-v4.1-flash` (provider `go`).
- Les modèles du catalogue OpenCode marqués `free` peuvent être indisponibles hors OpenCode.
- Les modèles dont le prix de sortie dépasse **1,20 $ / 1M tokens** sont écartés.

### Paliers

| Palier | Condition indicative |
|---|---|
| `free` | Gratuit dans le catalogue OpenCode ; peut être indisponible hors OpenCode |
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

Le budget est vérifié et débité par le chat et le deepsearch. Il est visible
dans **Premium → Modèles** (dépensé, plafond, reste, jauge et alerte à 80 %).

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

Deux vues :

- **Gratuit — Modèles** : modèle courant + choix parmi les modèles **gratuits**
  (`Groq`, `NIM`, `Cetas`). Pas de budgets ni de timeouts.
- **Premium — Modèles** : catalogue complet (Mistral, OpenCode, LiteLLM,
  endpoint custom) + budgets, timeouts, **test réel**, **état des providers**
  et **budget mensuel**.

| Endpoint | Usage |
|---|---|
| `GET /admin/models` | Modèle courant, catalogue (champ `free`), réglages, budget |
| `POST /admin/models` | Changer le modèle du chat et les budgets/timeouts |
| `POST /admin/models/test` | Test réel court : latence, tokens, coût estimé |
| `GET /admin/models/providers` | Providers : clé configurée, endpoint, modèles, blocage |
| `GET /admin/api/models/catalog` | Catalogue Zen/Go |
| `GET/POST /admin/api/deepsearch/settings` | Modèle et budget deepsearch |

Le test envoie un prompt minimal (`Réponds uniquement par: OK`, 8 tokens) et
n'expose jamais de secret. Un provider bloqué (401 répété) est signalé.

---

## 8. LiteLLM et providers externes

> Les entrées ci-dessous sont des **exemples testés** (2026-12-12) et des
> valeurs par défaut. Le client reste libre de choisir un autre modèle ou
> provider. La disponibilité dépend de son compte et de son abonnement.

Exemples de modèles (non exhaustif) :
- **gratuits** : Groq, NIM, Cetas ;
- **Premium** : Mistral, LiteLLM et endpoint custom.

### Groq (natif, gratuit)
- `groq:openai/gpt-oss-120b` — le plus capable
- `groq:openai/gpt-oss-20b` — le plus rapide
- `groq:qwen/qwen3.8-27b` — code (preview)

> Ne pas utiliser `llama-3.3-70b-versatile` ni `llama-3.1-8b-instant` :
> retirés pour les comptes free/dev depuis le 16/08/2026.

### NVIDIA NIM (natif, free endpoint)
- `nim:nvidia/nemotron-3.5-bolt-e4b` — rapide par défaut
- `nim:nvidia/nemotron-3.5-lightning-30b-a3b` — plus de qualité, reste rapide
- `nim:poolside/laguna-xs-2.1` — code léger
- `nim:minimaxai/minimax-m3.1-flash`

> Testé le 2026-12-12 : `openai/gpt-oss-20b`, `google/gemma-4-31b-it` et
> `meta/muse-glimmer-30b` sont **EOL (410)** sur NIM et retirés du catalogue.
> Les modèles vision ne sont pas proposés.

### Mistral via LiteLLM
- `litellm:mistral/mistral-large-latest` — flagship, 1M de contexte
- `litellm:mistral/mistral-small-latest` — rapide et économique
- `litellm:mistral/codestral-latest` — code
- `litellm:mistral/devstral-latest` — agentique code

> Éviter `mistral-medium-latest` (déprécié).

### Cetas / FreeLLMAPI (natif)
- `cetas:auto` — gateway OpenAI-compatible (`CETAS_URL`), modèle `auto`,
  clé `FREELLM_API_KEY`.
- Endpoints gateway : `/chat/completions`, `/responses`, `/messages`
  (Anthropic), `/embeddings`.
- Si un modèle précis est requis, utiliser `litellm:custom` ou
  `CUSTOM_LLM_URL`/`CUSTOM_LLM_MODEL`.

### Autres providers LiteLLM
- `litellm:custom` — modèle défini par `LITELLM_MODEL`
  (`anthropic/...`, `openai/...`, `xai/...`, `dashscope/...`, etc.)

Pour un provider LiteLLM :
1. Renseigner sa clé dans **Clés API** (`MISTRAL_API_KEY`, `ANTHROPIC_API_KEY`,
   `OPENAI_API_KEY`, `XAI_API_KEY`, `QWEN_API_KEY`, etc.).
2. Renseigner `LITELLM_MODEL` avec le nom LiteLLM du modèle
   (`mistral/mistral-large-latest`, `anthropic/...`, `openai/...`, etc.).
3. Choisir **LiteLLM (modèle personnalisé)** dans **Modèles**.

Pour un endpoint custom : `CUSTOM_LLM_URL` + `CUSTOM_LLM_MODEL` +
`CUSTOM_LLM_API_KEY`. Le client utilise le SDK LiteLLM installé, sans proxy
obligatoire ; un proxy reste possible via `LITELLM_URL` + alias de modèle.

Le routage s’applique au **chat** et à la **synthèse DeepSearch**.

## 9. Diagnostic

- **Aucun modèle disponible** : vérifier la clé du provider (`OPENCODE_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `NIM_API_KEY`, `FREELLM_API_KEY`), puis le catalogue.
- **Modèle refusé par le plan** : changer de plan ou choisir un tier autorisé.
- **Réponse vide** : le modèle a répondu sans contenu ; une nouvelle tentative est faite.
- **Coût anormal** : consulter **Métriques → Budget** et le journal d'appels.
- **Modèle gratuit indisponible** : vérifier la clé du provider gratuit (Groq/NIM/Cetas) et le catalogue.
- **Tester un modèle** : **Premium → Modèles → Tester le modèle**. Le résultat
  affiche le provider, la latence, les tokens et le coût estimé ; un échec
  indique la cause (clé absente, timeout, refus du provider) sans secret.
