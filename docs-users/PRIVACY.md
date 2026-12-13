# PRIVACY — Données, anonymisation et rétention

> Voir aussi : [SECURITY](./SECURITY.md), [OBSERVABILITY](./OBSERVABILITY.md), [CONFIGURATION](./CONFIGURATION.md)

---

## 1. Principe

Le système distingue :

- les **conversations**, stockées pour permettre les follow-up ;
- les **métadonnées d'appels**, sans prompt ni réponse ;
- les **journaux**, rédigés et à rétention bornée ;
- les **secrets**, hors git et protégés.

---

## 2. Données stockées

| Donnée | Emplacement | Contenu |
|---|---|---|
| Threads | `data/threads.db` | Titre, dates, résumé |
| Messages | `data/threads.db` | Rôle, contenu complet, métadonnées |
| Clients | `data/threads.db` | Hashes de clés, scopes, plan, compteurs |
| Journal client | `data/threads.db` | Requête tronquée, outils, modèles, IP tronquée |
| Journal d'appels | `data/api_calls.db` | Métadonnées, tokens, coût, sources |
| Budget sources | `data/budget.json` | Compteurs quotidiens |
| Budget LLM | `data/llm_usage.json` | Consommation mensuelle |
| Usage deepsearch | `data/deepsearch_usage.jsonl` | Hash de question, modèle, coût |
| Logs | `data/logs/*.jsonl` | Événements rédigés |
| Overlay corpus | `data/corpus-overlay/` | Ajouts, surcharges, historique |

---

## 3. Ce qui n'est pas stocké

- Le prompt complet et la réponse complète ne sont **pas** stockés dans `api_calls`.
- Les clés API et secrets clients ne sont **pas** stockés en clair.
- Les logs ne contiennent pas de secret après rédaction.
- Le deepsearch journalise un hash de question, pas la question brute, dans `deepsearch_usage.jsonl`.

> Les conversations restent stockées en clair dans `threads.db`. La protection repose sur les permissions du volume, pas sur un chiffrement applicatif.

---

## 4. Anonymisation des IP

- IPv4 : dernier octet mis à zéro.
- IPv6 : préfixe /48.
- Adresse invalide : vide.
- Chaîne `X-Forwarded-For` : chaque IP est masquée.
- Anonymisation active par défaut (`privacy.anonymize_ip`).
- Backfill idempotent au démarrage.
- L'anonymisation peut être déclenchée manuellement via `POST /admin/api/activity/anonymize-ips`.
- `client_logs.ip_address` applique le même masque.

---

## 5. Rédaction des logs

Motifs rédigés :

- clés GitHub ;
- clés `sk-` ;
- en-têtes `Bearer` ;
- mots de passe en ligne de commande.

Champs sensibles rédigés par nom :

`authorization`, `cookie`, `token`, `password`, `secret`, `api_key`, `totp_secret`, etc.

Les messages, exceptions et stacks sont rédigés. Le payload JSON est construit avec une liste blanche.

---

## 6. Rétention

| Donnée | Durée par défaut |
|---|---|
| Logs | 30 jours |
| Journal d'appels | 30 jours |
| Snapshots métriques | 7 jours |
| Conversations | Purge manuelle (`scripts/purge_data.py`), défaut 30 jours |
| Usage deepsearch | Append-only |
| Overlay corpus | Historique non borné |

La rétention du journal est réglable via `privacy.retention_days` (1 à 365).
La purge des conversations et des `client_logs` utilise `PRIVACY_RETENTION_DAYS`
(défaut 30).

---

## 7. Droits et suppression

- `DELETE /threads/{id}` supprime un thread et ses messages.
- **RGPD par app** : `GET /admin/clients/{id}/gdpr-export` exporte l'app, ses
  conversations, logs, appels et audit. `POST /admin/clients/{id}/gdpr-delete`
  supprime ces données (confirmation `SUPPRIMER`), avec sauvegarde préalable et
  option `delete_client` pour supprimer aussi l'app.
- `DELETE /admin/data/history` supprime toutes les conversations.
- `POST /admin/danger/reset` réinitialise les réglages en conservant les clés et la sécurité.
- L'historique du corpus peut être restauré, mais les suppressions ne sont pas effacées de git.

Purge des données anciennes :

```bash
./venv/bin/python scripts/purge_data.py --days 30
./venv/bin/python scripts/purge_data.py --days 30 --dry-run
```

Suppression complète des conversations et `client_logs` :

```bash
./venv/bin/python scripts/purge_data.py --all
```

Compléter si nécessaire par la purge de `data/api_calls.db`, `data/logs/`,
`data/deepsearch_usage.jsonl` et des sauvegardes.

---

## 8. Bonnes pratiques

1. Informer les utilisateurs que les conversations sont stockées.
2. Ne pas saisir de données sensibles dans le chat.
3. Activer l'anonymisation des IP.
4. Réduire la rétention si nécessaire.
5. Protéger `data/` et les sauvegardes.
6. Chiffrer les sauvegardes : elles contiennent `.env` et les conversations.
7. Ne jamais joindre un journal brut à un ticket public sans vérification.
