# DATA — Données, export, purge et sauvegardes

> Voir aussi : [PRIVACY](./PRIVACY.md), [MIGRATIONS](./MIGRATIONS.md), [CORPUS](./CORPUS.md), [SCRIPTS](./SCRIPTS.md)

---

## 1. Où vivent les données

| Donnée | Emplacement par défaut |
|---|---|
| Conversations, clients, logs | `data/threads.db` (SQLite) ou PostgreSQL |
| Journal d'appels API | `data/api_calls.db` |
| Métriques | `data/metrics.db` |
| Usage et coûts LLM | `data/llm_usage.json` |
| Logs applicatifs | `data/logs/*.jsonl` |
| Index corpus | `data/corpus.sqlite` |
| Overlay corpus | `data/corpus-overlay/` |
| Sauvegardes (UI admin) | `data/backups/` (`NWS_BACKUP_DIR` ; l'ancien `backups/` reste lu) |
| Réglages | `data/settings.json` |
| Secrets | `data/secrets.json` / `.env` |

En mode **Échelle**, les données structurées passent sur PostgreSQL et Redis.

---

## 2. Vue d'ensemble

**Paramètres → Données → Stockage** affiche la taille des bases, logs et
sauvegardes. Le bouton **Rafraîchir** relit l'état.

```http
GET /admin/data/overview
```

---

## 3. Export

**Paramètres → Données → Exportation** exporte les conversations en JSON,
CSV ou **Markdown**, avec un filtre de jours (`0` = tout).

```http
GET /admin/data/export?format=json&days=30
GET /admin/data/export?format=csv&days=0
```

L'export ne contient pas les secrets ni les clés API.

---

## 4. Import

**Paramètres → Données → Import** accepte un fichier JSON :

- **Conversations** : `{"threads": [{"title": "...", "messages": [{"role": "user", "content": "..."}]}]}`.
  Rôles autorisés : `user`, `assistant`, `system`, `tool`. Limites : 1 000
  conversations, 10 000 messages, 100 000 caractères par message.
- **Réglages** : sections `general`, `appearance`, `ai`, `agent`, `models`,
  `chat`, `privacy`, `alerts`, `search_enrich`, `sources`, `source_groups`.
  Les sections `api_keys`, `developer`, `security` et `license` sont **refusées**.

Cliquer sur **Valider** (simulation) avant **Importer**. Aucun secret n'est
importé.

---

## 5. Rétention et purge

1. Saisir un nombre de jours (30 par défaut).
2. Cliquer sur **Simuler** : aucune donnée n'est supprimée.
3. Vérifier le résultat.
4. Cliquer sur **Purger** pour appliquer.

```http
POST /admin/data/purge
{"days": 30, "dry_run": true}
```

La purge concerne les conversations, les logs et l'usage plus anciens que la
limite. La rétention globale se règle aussi via `privacy.retention_days` et
`PRIVACY_RETENTION_DAYS`.

La **purge automatique quotidienne** s'active avec `privacy.auto_purge` ; elle
applique `retention_days` une fois par jour.

> La simulation est fortement recommandée avant toute purge réelle.

---

## 6. Sauvegardes

- **Créer une sauvegarde** : archive `tar.gz` horodatée avec empreinte SHA256.
- **Lister les sauvegardes** : nom, taille, date, checksum.
- **Télécharger** une sauvegarde depuis l'admin.
- **Restaurer** : prépare une extraction **hors ligne** dans
  `data/restore-<date>/` après vérification du checksum ; le service doit être
  arrêté avant de remplacer `data/`.

```http
POST /admin/data/backup
GET  /admin/data/backups
```

Les bases SQLite sont copiées à chaud de façon cohérente (API de sauvegarde SQLite, WAL inclus).

Les sauvegardes ne quittent pas le serveur : copier régulièrement `data/backups/`
vers un stockage externe. Voir [DEPLOYMENT](./DEPLOYMENT.md) pour la
restauration.

---

## 7. Usage

**Paramètres → Données → Usage** affiche sur 30 jours : appels, tokens,
coût, appels LLM, erreurs et répartition par modèle.

```http
GET /admin/data/usage?days=7
```

Le budget mensuel et son alerte sont visibles dans **Premium → Modèles**.

---

## 8. Corpus

**Paramètres → Données → Corpus** permet de :

- **Réindexer** l'index FTS5 après un changement de fichiers ;
- **Dédupliquer** les documents identiques.

Ces actions ne suppriment pas les fichiers sources du corpus.

---

## 9. Confidentialité

**Paramètres → Données → Confidentialité** :

- **Anonymiser les IP** : IPv4 dernier octet à 0, IPv6 préfixe /48 ;
- **Rétention** : durée de conservation des conversations ;
- **Purge automatique** : exécution quotidienne de la rétention.

Le journal d'appels ne stocke que des métadonnées, jamais les prompts ou les
réponses. Détails : [PRIVACY](./PRIVACY.md).

---

## 10. Endpoints

| Méthode | Endpoint | Usage |
|---|---|---|
| `GET` | `/admin/data/overview` | Tailles et état |
| `GET` | `/admin/data/usage` | Usage API/LLM |
| `GET` | `/admin/data/export` | Export JSON/CSV |
| `DELETE` | `/admin/data/history` | Supprimer toutes les conversations |
| `POST` | `/admin/data/purge` | Purge avec simulation |
| `POST` | `/admin/data/import` | Importer conversations ou réglages |
| `POST` | `/admin/data/backup` | Créer une sauvegarde |
| `GET` | `/admin/data/backups` | Lister les sauvegardes |
| `GET` | `/admin/data/backups/{name}` | Télécharger une sauvegarde |
| `POST` | `/admin/data/backups/{name}/restore` | Préparer une restauration (`RESTAURER`) |

Les suppressions passent par **Paramètres → Données** ou **Zone danger**
([DANGER](./DANGER.md)).
