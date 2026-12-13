# MIGRATIONS — Schémas, migrations et sauvegarde

> Voir aussi : [DATA_MODEL](./DATA_MODEL.md), [DEPLOYMENT](./DEPLOYMENT.md), [PRIVACY](./PRIVACY.md)

---

## 1. Migrations SQLite

Les migrations applicatives sont exécutées au démarrage. Leur application est enregistrée
dans `data/schema_version.json` par `migrations/registry.py` ; `scripts/migrate.py
--status` affiche l'état, `scripts/migrate.py` applique les migrations en attente
(utilisé par `scripts/upgrade.sh`).

### `002_drop_plaintext_keys.py`

- Reconstruit la table `clients` sans les colonnes `api_key` et `client_secret` en clair.
- Conserve uniquement `api_key_hash` et `client_secret_hash`.
- Refuse de migrer si une ligne n'a pas de hash.
- Un échec est **bloquant** : le serveur refuse de démarrer.
- Aucun backup automatique n'est fait avant la reconstruction.

### `003_client_plan.py`

- Ajoute la colonne `plan` si elle manque.
- Mappe certains noms de clients vers `standard` ou `unlimited`.
- Réaligne le `rate_limit` correspondant.
- Idempotente, mais réappliquée à chaque démarrage : elle peut écraser un changement de plan effectué dans l'admin sur ces clients nommés.

### `004_client_plugin_permissions.py`

- Ajoute `allowed_plugins` et `allowed_tools` sur `clients` (listes JSON).
- Accorde les scopes `connector:read` et `mcp:tools` aux clients existants.
- Idempotente. Si la base est déjà gérée par Alembic, la migration délègue
  l'ajout des colonnes à la révision `b7c1d2e3f4a5` pour éviter un doublon.

---

## 2. Migrations du corpus

Le corpus n'utilise pas de migration de contenu. L'index SQLite passe en schéma v2 par suppression/recréation des tables v1, puis reconstruction depuis les fichiers.

---

## 3. Sauvegarde

### Ce qu'il faut sauvegarder

| Élément | Critique |
|---|---|
| `data/threads.db` (+ `-wal`, `-shm`) | Oui |
| `data/api_calls.db` | Oui |
| `data/corpus.sqlite` | Oui |
| `data/corpus-overlay/` | Oui |
| `data/settings.json` | Oui |
| `data/.env` | Oui |
| `data/budget.json` | Moyen |
| `data/llm_usage.json` | Moyen |
| `data/deepsearch_usage.jsonl` | Moyen |
| `data/logs/` | Selon la rétention |
| `.env` de déploiement | Oui |
| `nginx.conf`, compose, service | Oui |

### Précautions

- Les bases SQLite en WAL doivent être copiées avec leurs fichiers annexes ou via `sqlite3 .backup`.
- Ne pas faire `VACUUM` sur une base vivante.
- Chiffrer les archives : elles contiennent `.env` et les conversations.
- Vérifier les permissions après restauration (`0600` pour les secrets).
- Tester une restauration sur un environnement isolé.

---

## 4. Restauration

1. Arrêter le service.
2. Sauvegarder l'état courant.
3. Restaurer les fichiers.
4. Vérifier les permissions.
5. Redémarrer.
6. Vérifier `/health`, les threads, le corpus et les clients.
7. Contrôler les logs au démarrage.

---

## 5. Rétention

| Donnée | Durée |
|---|---|
| Logs | 30 jours |
| Journal d'appels | 30 jours |
| Métriques | 7 jours |
| Conversations | Aucune purge |
| Deepsearch usage | Append-only |
| Overlay corpus | Historique non borné |

---

## 6. Bonnes pratiques

1. Sauvegarder avant toute migration.
2. Ne pas éditer une base à la main sans copie.
3. Versionner les migrations.
4. Tester une migration sur une copie.
5. Documenter les changements de schéma.
6. Vérifier que les migrations sont idempotentes.

---

## 7. Migration Simple → Échelle (SQLite → PostgreSQL)

Pour passer du mode Simple au mode Échelle sans perdre les données :

```bash
# 1. arrêter l'application
# 2. sauvegarder les bases SQLite (cp data/*.db data/backup-…)
python scripts/migrate_simple_to_scale.py --database-url "$DATABASE_URL"
# 3. basculer NWS_MODE=scale + DATABASE_URL + REDIS_URL, puis redémarrer
```

- Copie `clients`, `threads`, `messages`, `client_logs` (upsert idempotent).
- Options : `--dry-run`, `--force` (destination non vide), `--batch-size`.
- Vérifie les `COUNT(*)` source/destination.
- **SQLite est conservé** comme sauvegarde.
- `api_calls` et les métriques restent locaux (SQLite par instance).

---

## 8. Schéma SQLAlchemy (Alembic)

Le schéma des tables portées (`threads`, `messages`, `clients`, `client_logs`)
est géré par **Alembic** :

- révision initiale : `alembic/versions/` ;
- configuration : `alembic.ini` + `alembic/env.py` (URL via `infra.db.sync_url()`) ;
- **au démarrage**, l'application applique le schéma :
  - base vide → `upgrade head` (création) ;
  - tables présentes sans `alembic_version` → `stamp head` (adoption d'une base
    existante, sans recréer les tables) ;
  - `alembic_version` présent → `upgrade head` (migrations en attente).

Commandes utiles :

```bash
alembic upgrade head                       # appliquer les migrations
alembic revision --autogenerate -m "..."   # nouvelle migration après un changement
alembic current                            # version appliquée
```

Les migrations SQLite historiques `002`/`003`/`004` restent prises en charge
pour les anciennes installations (mode Simple) ; Alembic devient la référence
pour les évolutions de schéma. Tests dédiés : `tests/test_alembic.py` et
`tests/test_migrations.py`.
