# AGENT — Boucle de raisonnement et exécution

> Voir aussi : [ARCHITECTURE](./ARCHITECTURE.md), [SEARCH_SOURCES](./SEARCH_SOURCES.md), [MODELS](./MODELS.md), [API](./API.md)

---

## 1. Rôle

`agent.py` est le chef d'orchestre conversationnel. Il reçoit une question, choisit un modèle et des outils, exécute les recherches, puis produit une synthèse citée. Il expose deux points d'entrée :

- `run_agent_async` : réponse complète en JSON ;
- `run_agent_stream` : réponse progressive en SSE.

Le chat de l'application (`POST /chat`) passe par ce module. Le deepsearch a son propre pipeline (`DEEPSEARCH.md`).

---

## 2. Flux d'une requête `/chat`

1. **Validation** : message de 1 à 500 caractères, `thread_id` optionnel, `stream` et `model` optionnels.
2. **Authentification** : client `write`, session admin ou anonyme selon la configuration.
3. **Thread** : création si absent, vérification d'appartenance au client.
4. **Plan et modèle** : modèle demandé > réglage `chat.model` > défaut du catalogue. Le tier doit être autorisé par le plan.
5. **Concurrence** : un slot global et un slot par client ; au-delà, `429` avec `Retry-After: 2`.
6. **Routage** : détection d'intention et de complexité, choix d'un groupe de sources et d'une source.
7. **Cache** : une réponse identique récente peut être servie sans appel LLM.
8. **Contexte** : historique du thread fenêtré à 16 000 tokens, résumé glissant si nécessaire.
9. **LLM** : appel avec les outils autorisés, exécution parallèle des tool calls.
10. **Synthèse** : second appel qui rédige la réponse finale à partir des résultats.
11. **Persistance** : message utilisateur et réponse assistant enregistrés, résumé éventuel, webhook.
12. **Réponse** : `{response, refused, thread_id}` ou flux `meta`/`delta`/`done`.

---

## 3. Routage

Le routeur (`sources/router.py`) combine :

- **13 intentions** : recherche générale, explication, comparaison, actualité, code, données, recommandation, procédure, définition, histoire, technique, finance, science.
- **Score de complexité** : base 25, ajusté par la longueur, la structure, les connecteurs logiques, les demandes de comparaison ou de synthèse, la temporalité et les quantités. Score borné à 100.
- **Niveaux** : 1 (< 40), 2 (< 65), 3 (>= 65). Le niveau pilote le **tier de modèle**, pas le nombre de sources.
- **Groupe** : `data` pour une intention de données, `autre` pour une définition ou une actualité, sinon le groupe actif (`payant` s'il est disponible, sinon `gratuit`).
- **Source** : une source canonique peut être imposée (`news` → flux RSS, `definition` → Wikipédia), sinon tirage équitable pondéré dans le groupe.

En chat et `/search`, **une seule source** est sélectionnée par requête. `route_multi` en ajoute jusqu'à trois pour le deepsearch et l'enrichissement.

---

## 4. Outils

Le registre d'outils décrit les fonctions que le modèle peut appeler (recherche web, encyclopédie, actualités, données, lecture de page, etc.). Les outils réellement proposés au modèle sont filtrés :

- par le routage (seuls les outils pertinents sont exposés) ;
- par les plugins désactivés ;
- par les clés disponibles ;
- par la santé, le circuit et les quotas.

Les appels d'outils sont dédupliqués avant exécution. Le pool d'exécution utilise jusqu'à **6 workers**. Les résultats sont nettoyés, validés, dédupliqués et fusionnés par RRF.

En cas d'échec :

1. les outils restants sont retentés avec un pool réduit ;
2. si le groupe était payant, une source gratuite peut être ajoutée en secours ;
3. si tous les modèles échouent, une seconde tentative est faite avec le pool historique.

---

## 5. Synthèse et refus

La synthèse reçoit les résultats nettoyés et un prompt qui impose :

- de répondre uniquement à partir des sources ;
- de citer les sources par URL ;
- de ne pas inventer de faits ;
- d'utiliser le style configuré (`concise`, `balanced`, `detailed`).

Une réponse vide, trop courte ou contenant des balises d'outil résiduelles est considérée comme invalide. Les marqueurs de refus sont configurables ; une réponse de moins de 10 caractères peut être classée comme refus.

---

## 6. Streaming

`POST /chat` avec `"stream": true` renvoie `text/event-stream` :

```text
event: meta
data: {"model":"...","thread_id":"..."}

event: delta
data: {"text":"..."}

event: done
data: {"thread_id":"...","refused":false}
```

En-têtes associés : `Cache-Control: no-cache`, `Connection: keep-alive`, `X-Accel-Buffering: no`. Le message final est persisté à la fin du flux. Une déconnexion client interrompt la génération.

---

## 7. Mémoire de thread

- Seuil de résumé : **12 000 tokens**.
- Minimum : 6 messages.
- Résumé : 900 caractères maximum, stocké dans `threads.summary`.
- Contexte : résumé + messages récents, plafonné à 16 000 tokens.
- La suppression d'un thread supprime ses messages en cascade.

---

## 8. Limites et valeurs par défaut

| Élément | Valeur |
|---|---|
| Message `/chat` | 1 à 500 caractères |
| Contexte thread | 16 000 tokens |
| Seuil de résumé | 12 000 tokens |
| Cache agent | 300 s, 200 entrées |
| Workers d'outils | 6 (4 en secours) |
| Sources extraites | 10 maximum |
| Tokens outil | 300 |
| Tokens synthèse | 500 |
| Marge de raisonnement | 1 200 tokens |

Ces valeurs peuvent être ajustées par les réglages `models.*` lorsque l'interface le permet.
