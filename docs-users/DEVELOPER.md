# DEVELOPER — Réglages développeur

> Voir aussi : [WEBHOOKS](./WEBHOOKS.md), [OBSERVABILITY](./OBSERVABILITY.md), [CONFIGURATION](./CONFIGURATION.md), [SECURITY](./SECURITY.md)

---

## 1. Accès

Les réglages développeur sont dans **Paramètres → Développeur** (Premium).
Ils couvrent :

- les webhooks sortants ;
- le niveau, le format et la redaction des logs ;
- les feature flags ;
- le cache, le système et la maintenance.

---

## 2. Webhooks

| Réglage | Effet |
|---|---|
| Activer | Envoie les événements vers l'URL cible |
| URL | Récepteur HTTP/HTTPS validé contre le SSRF |
| Secret HMAC | Signe chaque livraison (`X-NWS-Signature`) |
| Événements | Filtre exact, `préfixe.*` ou `*` |
| Retries | Tentatives supplémentaires (0 à 5) |

Le bouton **Tester** envoie `webhook.test`, quel que soit le filtre. Détails :
[WEBHOOKS](./WEBHOOKS.md).

---

## 3. Logs

| Réglage | Valeurs | Effet |
|---|---|---|
| Niveau | DEBUG, INFO, WARNING, ERROR | Verbosité des loggers applicatifs |
| Format | `json` (défaut), `text` | JSONL structuré ou logs lisibles |
| Redaction | activée (défaut) | Masque les emails et les PII |
| Sampling | 0 à 100 % | Échantillonne INFO/DEBUG ; WARNING+ toujours conservés |

- Les **secrets sont toujours masqués**, même si la redaction des PII est
  désactivée.
- En mode `text`, les flux JSONL applicatifs sont désactivés : les vues
  structurées (logs détaillés, dernier modèle servi) peuvent être vides.
- L'audit reste structuré.
- Les réglages s'appliquent au démarrage et après sauvegarde, sans redémarrage.

Fichiers : `data/logs/*.jsonl` et journaux historiques dans `data/`.

---

## 4. Feature flags

Les flags sont des **interrupteurs** : ils ne donnent jamais de droits
supplémentaires, ils peuvent seulement désactiver une fonction déjà autorisée
par le plan ou la licence.

| Flag | Défaut | Effet |
|---|---|---|
| `streaming` | activé | Autorise les réponses SSE sur `/chat` |
| `rag` | activé | Autorise l'enrichissement corpus de `/search` |
| `deepsearch` | activé | Autorise `/deepsearch` et l'outil MCP |
| `anonymous` | selon l'environnement | Autorise `/chat` et `/search` sans clé |
| `debug` | désactivé | Passe les loggers en DEBUG |

Un flag désactivé renvoie `403` (ou `402` si Premium/licence manque).

---

## 5. Cache, clés et système

- **Vider les caches** : purge le cache agent et le cache de recherche.
- **Clés & providers** : nombre de clés configurées, état des providers
  (configuré, clé absente, bloqué). Les valeurs ne sont jamais affichées.
- **Limites effectives** : concurrence LLM, attente, rate-limit par défaut,
  timeouts outils et synthèse (lecture seule).
- **Système** : version, commit, mode de base, état Redis, uptime.
- **API** : liens OpenAPI/Docs (si activés), exemples cURL, **playground**
  en lecture (`/health`, `/search`, `/datasets`, `/metrics`) et **inspecteur**
  des dernières requêtes.
- **Rafraîchir** relit l'état courant.

---

## 6. Maintenance

| Action | Effet |
|---|---|
| Sauvegarder | Crée une archive tar.gz + SHA256 dans `data/backups/` |
| Réindexer le corpus | Reconstruit l'index FTS5 |
| Migrations | Affiche l'état et applique les migrations en attente (confirmation `MIGRER`) |
| Vacuum | Compacte la base SQLite (confirmation `VACUUM`) |
| Réinitialiser dev | Remet les réglages développeur par défaut |

La sauvegarde complète et la purge sont détaillées dans [DATA](./DATA.md).

---

## 7. Endpoints

| Méthode | Endpoint | Usage |
|---|---|---|
| `GET` | `/admin/developer` | Réglages + caches + système + usage |
| `POST` | `/admin/developer` | Mettre à jour les réglages |
| `POST` | `/admin/developer/webhook/test` | Envoyer un webhook de test |
| `GET` | `/admin/developer/webhook/deliveries` | Journal des livraisons |
| `POST` | `/admin/developer/cache/clear` | Vider les caches |
| `GET` | `/admin/developer/system` | Informations système |
| `POST` | `/admin/developer/reset` | Réinitialiser les réglages dev |
| `GET` | `/admin/developer/migrations` | État des migrations |
| `POST` | `/admin/developer/migrations/apply` | Appliquer (confirmation `MIGRER`) |
| `POST` | `/admin/developer/vacuum` | Vacuum SQLite (confirmation `VACUUM`) |
| `GET` | `/admin/developer/requests` | Dernières requêtes API (inspecteur) |
| `POST` | `/admin/developer/playground` | Appel interne en lecture (health/search/datasets/metrics) |

---

## 8. Sécurité

- Ne jamais coller un secret dans un champ non prévu.
- L'URL de webhook est validée contre le SSRF à chaque livraison.
- Les logs ne contiennent ni prompt complet ni secret.
- Le mode `debug` est temporaire : le désactiver après diagnostic.
- **Rotation des clés providers** : elle se fait chez le fournisseur
  (OpenAI, Groq, Tavily…), car NWS ne peut pas régénérer une clé distante. La
  rotation globale ne concerne que les clés API des apps ; remplacer ensuite la
  valeur dans **Clés API**.
