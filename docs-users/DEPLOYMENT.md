# DEPLOYMENT — Déploiement et maintenance

> Voir aussi : [INSTALL](./INSTALL.md), [CONFIGURATION](./CONFIGURATION.md), [MIGRATIONS](./MIGRATIONS.md), [SECURITY](./SECURITY.md)

---

## 1. Modes de déploiement

| Mode | Écoute | Services |
|---|---|---|
| Docker Compose | `0.0.0.0:4500` | Agent, SearXNG, Nginx |
| Systemd + Uvicorn | `127.0.0.1:4500` | Agent, reverse proxy externe |
| Manuel | `127.0.0.1:4500` | Agent seul |

En production, ne pas exposer directement le port applicatif : placer Nginx devant et restreindre SearXNG au réseau local.

### Modes de données : Simple (SQLite) / Échelle (PostgreSQL + Redis)

| | Simple (défaut) | Échelle |
|---|---|---|
| Persistance | SQLite (`data/threads.db`) | PostgreSQL |
| État partagé | mémoire | Redis |
| Workers | 1 | plusieurs (workers/instances) |
| Configuration | aucune | `NWS_MODE=scale`, `DATABASE_URL`, `REDIS_URL`, `WEB_CONCURRENCY` |

- **Garde-fou** : plusieurs workers (ou plusieurs instances) sans PostgreSQL+Redis →
  l'application **refuse de démarrer** avec un message explicite.
- **Migration Simple → Échelle** :
  `python scripts/migrate_simple_to_scale.py --database-url "$DATABASE_URL"`
  (idempotent ; `--dry-run`, `--force`, `--batch-size`). SQLite est conservé
  comme sauvegarde, jamais supprimé.
- **Journal d'appels / métriques** : restent en SQLite local, par instance (non
  partagés entre workers) — voir [OBSERVABILITY](./OBSERVABILITY.md).

### Corpus en Échelle

- Le **corpus de base** et l'**index** sont un artefact **read-only** identique
  sur toutes les instances : volume partagé, image, ou objet téléchargé +
  checksum.
- L'**overlay** est **read-only par défaut** (v1). Pour l'édition multi-instance :
  volume partagé + **leader lock** (un seul écrivain).
- Reconstruction de l'index : **hors ligne**, ou par l'instance **leader**.
- Le corpus fourni (add-on payant) est livré par un **canal privé** ; il n'est
  jamais inclus dans l'image ni dans le dépôt. Voir [CORPUS](./CORPUS.md).

---

## 2. Docker

### Démarrer

```bash
./install.sh                 # première installation
# ou, si .env existe déjà :
docker compose -f docker-compose.yml up -d --build websearch-agent searxng
python3 scripts/doctor.py
```

### Construire l'image

```bash
docker build -t websearch-agent:latest .
```

L'index PyPI par défaut est `https://pypi.org/simple`. Derrière un miroir
(réseau restreint), surchargez-le **sans modifier le Dockerfile** :

```bash
docker build \
  --build-arg PIP_INDEX_URL=https://<votre-miroir>/simple/ \
  -t websearch-agent:latest .
```

L'image embarque `infra/` et `alembic/` (migrations appliquées au démarrage).
Le `HEALTHCHECK` interroge `GET http://127.0.0.1:4500/health` (IPv4 : `/health`
répond `405` en `HEAD`, et `localhost` peut résoudre en IPv6). `.dockerignore`
exclut `**/__pycache__/`, `/corpus/` et les artefacts de données.

### Mettre à jour

```bash
git pull --ff-only
./scripts/upgrade.sh      # sauvegarde + migrations + health
```

`./scripts/deploy.sh` fait la même chose avec conservation de l'image précédente
et rollback automatique si `/health` échoue. En cas d'incident :
`./scripts/rollback.sh backups/<archive>.tar.gz`.

### Logs

```bash
docker compose -f docker-compose.yml logs -f websearch-agent
docker compose -f docker-compose.yml logs -f searxng
docker compose -f docker-compose.yml logs -f nginx
python3 scripts/support-bundle.sh   # diagnostic à transmettre au support
```

### Arrêter

```bash
docker compose down
```

Les données sont des montages de l'hôte (`DATA_HOST_DIR`, défaut `./data` ; corpus via `CORPUS_HOST_DIR`) : `docker compose down` ne les supprime pas. `down -v` ne touche que les volumes nommés (SearXNG, certbot).

### Mode premium (optionnel)

Le premium (`/rag`, `/deepsearch`) s'appuie sur un service **`nws-premium`**
séparé, livré comme **image privée** (hors dépôt). Overlay Compose :

```bash
docker compose -f docker-compose.yml -f docker-compose.premium.yml up -d
```

Prérequis dans `.env` :

```dotenv
NWS_PREMIUM_PUBLIC_KEY=<clé publique Ed25519 DER/SPKI base64>
NWS_PREMIUM_JWT_SECRET=<secret partagé>
```

Le service partage `/app/data` (licence, settings) et monte le corpus en lecture
seule. Sans licence active, `/rag` et `/deepsearch` renvoient `402`. L'image
`nws-premium` n'est pas dans le dépôt public.

### Bind mounts de développement

Le fichier `docker-compose.override.yml` monte :

- `./data` ;
- `core/`, `sources/`, `routes/`, `migrations/`, `admin/` ;
- `server.py`, `agent.py`, `clients.py`, `threads.py` ;
- le corpus en lecture seule.

Un redémarrage suffit pour du Python. Un rebuild est requis pour les dépendances.
Les scripts `install.sh`, `scripts/deploy.sh` et `scripts/upgrade.sh` utilisent
`-f docker-compose.yml` : l'override de développement est ignoré.

---

## 3. Systemd

```bash
sudo cp websearch-agent.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now websearch-agent
sudo systemctl status websearch-agent
```

Vérifier dans l'unité :

- l'utilisateur ;
- le répertoire de travail ;
- le chemin du venv ;
- l'hôte et le port.

Après modification de l'unité :

```bash
sudo systemctl daemon-reload
sudo systemctl restart websearch-agent
```

---

## 4. Reverse proxy et TLS

Copier `nginx.conf.example` vers `nginx.conf` et remplacer les domaines et les
upstreams par les vôtres. Le fichier réel `nginx.conf` n'est pas versionné :
chaque installation garde sa configuration.



Nginx termine TLS et transmet :

- `X-Real-IP` ;
- `X-Forwarded-For` ;
- `X-Forwarded-Proto`.

Points à vérifier :

- certificat couvrant tous les domaines servis ;
- `location` dédiée pour le SSE (`proxy_buffering off`, `X-Accel-Buffering: no`) ;
- en-têtes de sécurité ;
- taille maximale du corps ;
- délais de lecture adaptés au streaming.

Ne pas faire confiance à `X-Forwarded-For` si l'application est joignable directement.

---

## 4bis. Publier une version

1. Mettre à jour `VERSION` et `CHANGELOG.md`.
2. Construire et archiver :

```bash
./scripts/release.sh 1.1.0
```

Le script refuse un dépôt sale, construit `websearch-agent:1.1.0`, produit
`dist/websearch-agent-1.1.0.tar.gz` et `dist/SHA256SUMS`.

3. Étiqueter et pousser : `git tag -a v1.1.0 -m "Release 1.1.0"` puis
   `git push origin v1.1.0`.
4. Pour installer une version étiquetée :
   `VERSION=1.1.0 docker compose -f docker-compose.yml -f docker-compose.release.yml up -d`.
5. Pour distribuer l'image, la pousser vers votre registre (GHCR, Docker Hub…).
   `./scripts/release.sh 1.1.0 --dry-run` vérifie sans rien construire.

---

## 5. Mise à jour

```bash
# 1. Sauvegarder
./backup.sh

# 2. Récupérer le code
git pull

# 3. Dépendances
source venv/bin/activate
pip install -r requirements.txt

# 4. Redémarrer
sudo systemctl restart websearch-agent
```

Après un changement de code :

```bash
./venv/bin/python scripts/gen_docs.py --write
./venv/bin/python scripts/gen_api_docs.py
./venv/bin/python scripts/gen_config_docs.py
```

---

## 6. Sauvegarde

### À sauvegarder

- `data/threads.db` avec `-wal` et `-shm` ;
- `data/api_calls.db` ;
- `data/corpus.sqlite` ;
- `data/corpus-overlay/` ;
- `data/settings.json` ;
- `data/.env` ;
- `data/budget.json`, `data/llm_usage.json` ;
- `.env`, `nginx.conf`, compose, unit systemd.

### Précautions

- Chiffrer les archives : elles contiennent des secrets et des conversations.
- Ne pas copier une base WAL sans ses fichiers annexes.
- Ne pas faire `VACUUM` sur une base vivante.
- Tester la restauration.

`backup.sh` ne couvre pas tous les fichiers runtime. Vérifier son contenu avant de s'y fier.

---

## 7. Maintenance

### Quotidien

- Vérifier `/health`.
- Consulter les erreurs récentes.
- Vérifier le budget LLM.
- Vérifier les sources `down`.

### Hebdomadaire

- Vérifier l'espace disque.
- Contrôler la rotation des logs.
- Vérifier les certificats TLS.
- Vérifier les sauvegardes.

### Mensuel

- Mettre à jour les dépendances.
- Tester une restauration.
- Revoir les clients et les scopes.
- Vérifier la rétention.
- Auditer les accès admin.

---

## 8. Rétention

| Donnée | Durée |
|---|---|
| Logs | 30 jours |
| Journal d'appels | 30 jours |
| Métriques | 7 jours |
| Conversations | Aucune purge |
| Deepsearch usage | Append-only |

---

## 9. CI/CD

Deux workflows existent :

- `tests.yml` : lint, tests, `gitleaks` ;
- `deploy.yml` : tests puis déploiement SSH.

Limites actuelles :

- `tests.yml` utilise `unittest discover`, qui ne collecte pas la majorité des tests pytest ;
- `deploy.yml` ne bloque pas le déploiement en cas d'échec des tests.

En local, toujours lancer pytest avant de déployer.

---

## 10. Diagnostic post-déploiement

```bash
curl -s http://127.0.0.1:4500/health
curl -s http://127.0.0.1:4500/api
docker compose ps
docker compose logs --tail=100 websearch-agent
sudo journalctl -u websearch-agent -n 100 --no-pager
```

Vérifier ensuite :

- la connexion admin ;
- une requête `/chat` ;
- une requête `/search` ;
- le corpus ;
- les métriques.
