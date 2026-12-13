# SCRIPTS — Scripts d'exploitation et de maintenance

> Voir aussi : [DEPLOYMENT](./DEPLOYMENT.md), [CORPUS_ADMIN](./CORPUS_ADMIN.md)

---

## 1. Sources

```bash
./venv/bin/python scripts/check_sources.py --live
./venv/bin/python scripts/test_sources.py
```

- `check_sources.py --live` effectue de vrais appels et peut consommer du quota.
- `test_sources.py` vérifie les adaptateurs sans facturation lorsque c'est possible.

---

## 2. Corpus

```bash
./venv/bin/python sources/corpus.py
./venv/bin/python scripts/corpus_repo_export.py --source /corpus --dry-run
./venv/bin/python scripts/corpus_sync.py --repo <repo> --corpus /corpus --apply
```

- `sources/corpus.py` reconstruit l'index.
- `corpus_repo_export.py` prépare une version exportable.
- `corpus_sync.py` synchronise une base depuis un dépôt, sans push.

---

## 3. Datasets

```bash
./venv/bin/python scripts/build_datasets_index.py
```

Réécrit `sources/datasets_index.json` à partir des annuaires publics.

---

## 4. Configuration

| Script | Rôle |
|---|---|
| `scripts/configure_mcporter.py` | Configure un client MCP local |
| `scripts/fix_frontmatter.py` | Corrige le frontmatter des chunks |
| `scripts/fix_frontmatter_local.py` | Variante locale |

Ces scripts modifient des fichiers : les exécuter après sauvegarde et vérifier le diff.

---

## 5. Import de collecte

```bash
./scripts/import-collect.sh
```

Importe une collecte dans le corpus. Vérifier les chemins et les permissions avant exécution.

---

## 6. Exploitation

| Script | Rôle |
|---|---|
| `install.sh` | Installation guidée (Docker, mot de passe généré, SearXNG) |
| `backup.sh` | Sauvegarde complète (bases WAL, JSON/JSONL, corpus-overlay, checksums) |
| `restore.sh` | Restauration vérifiée par checksums |
| `scripts/deploy.sh` | Déploiement avec sauvegarde et rollback automatique |
| `scripts/upgrade.sh` | Mise à jour : sauvegarde, migrations, redémarrage, health |
| `scripts/rollback.sh` | Retour arrière depuis une archive |
| `scripts/doctor.py` | Diagnostic (`.env`, disque, SQLite, SearXNG, clés) |
| `scripts/migrate.py` | État et application des migrations |
| `scripts/migrate_simple_to_scale.py` | Migration Simple→Échelle : copie SQLite vers PostgreSQL (idempotent) |
| `scripts/smoke.sh` | Vérification post-déploiement |
| `scripts/test-clean-boot.sh` | Démarrage sur base vide : login, guides, diagnostic |
| `scripts/licenses.py` | Génère `THIRD_PARTY.md` (composants tiers) |
| `scripts/release.sh` | Build étiqueté, archive source, `SHA256SUMS` |
| `scripts/publish.sh` | Copie propre vers un dépôt public (sans secrets ni plans) |
| `scripts/support-bundle.sh` | Archive de diagnostic sans secret |
| `scripts/purge_data.py` | Purge conversations et `client_logs` (`--days`, `--dry-run`, `--all`) |
| `scripts/code_plugin_sign.py` | Génère les clés et signe un manifeste de plug-in code |
| `scripts/setup-ssl.sh` | Préparation TLS |
| `scripts/ssl-wait.sh` | Attente de disponibilité TLS |

---

## 7. Bonnes pratiques

1. Lire l'aide (`--help`) avant un script destructif.
2. Sauvegarder `data/` et `data/corpus-overlay/`.
3. Tester avec `--dry-run` lorsque l'option existe.
4. Vérifier le diff après une correction automatique.
5. Ne pas lancer `check_sources.py --live` en production sans accord.
6. Ne pas exposer les sorties contenant des secrets.
