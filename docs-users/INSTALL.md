# INSTALL — Guide d'installation

> Voir aussi : [DEPLOYMENT](./DEPLOYMENT.md), [CONFIGURATION](./CONFIGURATION.md), [TROUBLESHOOT](./TROUBLESHOOT.md)

---

## 1. Prérequis

- Python **3.11+** (l'image officielle utilise Python 3.13).
- Docker et Docker Compose (recommandé).
- 1 Go de RAM minimum, 2 Go recommandés.
- Accès réseau sortant vers les fournisseurs LLM et les sources.
- Un domaine et un certificat TLS pour une exposition publique.

---

## 2. Installation Docker

```bash
git clone https://github.com/<votre-org>/NWS.git
cd NWS
./install.sh
```

Le script génère `.env` (0600), un mot de passe admin, le secret SearXNG, puis
démarre `websearch-agent` et `searxng`. Le compose démarre deux services :

- `websearch-agent` : application sur le port 4500 ;
- `searxng` : méta-moteur interne (joint par `http://searxng:8080`).

`nginx` reste optionnel (reverse proxy TLS). Sans TLS, l'installateur met
`ADMIN_COOKIE_SECURE=false` : l'admin fonctionne en HTTP direct, à réserver au
réseau local.

Vérification :

```bash
python3 scripts/doctor.py
./scripts/smoke.sh
curl http://127.0.0.1:4500/health
docker compose -f docker-compose.yml logs -f websearch-agent
```

Le fichier `docker-compose.override.yml` est chargé automatiquement en développement : le code est monté en bind et `./data` est la source de vérité. Un simple redémarrage suffit pour du Python ; un rebuild n'est nécessaire qu'après un changement de `requirements.txt` ou du `Dockerfile`.

---

## 3. Installation manuelle

```bash
git clone https://github.com/<votre-org>/NWS.git
cd NWS
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.lock.txt
cp .env.example .env
# Éditer .env
mkdir -p data
uvicorn server:app --host 127.0.0.1 --port 4500
```

En mode **Simple** (SQLite + mémoire), ne pas utiliser plusieurs workers. Pour
plusieurs workers, passer en **mode Échelle** (PostgreSQL + Redis) — voir
[DEPLOYMENT](./DEPLOYMENT.md) et [CONFIGURATION](./CONFIGURATION.md).

---

## 4. Installation avec `install.sh`

```bash
chmod +x install.sh
./install.sh
```

Le script propose trois modes :

1. Docker ;
2. manuel avec `uvicorn` ;
3. Docker + service systemd.

Il crée un `.env` en `0600`, génère un mot de passe admin si vous laissez le
champ vide, demande les clés et démarre `websearch-agent` + `searxng`. Le mot de
passe généré est affiché à la fin et reste dans `.env`.

Documentation client : `http://IP:4500/guides` (publique, sans session admin).

---

## 5. Configuration minimale

### Modèle

Le chat utilise OpenCode par défaut. Renseigner au minimum :

```dotenv
OPENCODE_API_KEY=...
```

Le pool historique accepte aussi :

```dotenv
PROVIDER=openrouter
OPENROUTER_API_KEY=...
```

ou :

```dotenv
PROVIDER=deepseek
DEEPSEEK_API_KEY=...
```

### Admin

```dotenv
ADMIN_USER=admin
ADMIN_PASSWORD_HASH=$argon2id$...
```

Un mot de passe en clair (`ADMIN_PASSWORD`) est migré automatiquement vers un hash Argon2id au démarrage. En production, un mot de passe vide ou faible empêche le démarrage.

### 2FA

```dotenv
ADMIN_TOTP_SECRET=...
```

Optionnelle mais recommandée.

### Sources

```dotenv
SEARXNG_URL=http://localhost:8080
TAVILY_API_KEY=...
BRAVE_API_KEY=...
```

Les autres clés sont optionnelles. Voir [SEARCH_SOURCES](./SEARCH_SOURCES.md).

### Corpus

```dotenv
CORPUS_DIR=/corpus
CORPUS_OVERLAY_DIR=/app/data/corpus-overlay
CORPUS_INDEX_PATH=/app/data/corpus.sqlite
```

Le dossier `/corpus` doit être monté en lecture seule.

Le corpus **n'est pas inclus** : fournissez le vôtre (copie/montage) ou, si vous
avez souscrit à l'add-on, récupérez l'artefact privé puis :

```bash
python scripts/corpus_sync.py --repo <depot> --corpus <base> --apply
```

L'index se construit au premier accès. Voir [CORPUS](./CORPUS.md).

> **Premium** : `/rag` et `/deepsearch` exigent une **licence d'instance**.
> Configurer `NWS_PREMIUM_PUBLIC_KEY` (clé publique, non secrète), puis activer
> la licence (`POST /premium/license/activate`, session admin). Sans licence,
> les routes renvoient `402`.

---

## 6. Vérifications

```bash
# Santé
curl -s http://127.0.0.1:4500/health

# Index d'API
curl -s http://127.0.0.1:4500/api

# Documentation OpenAPI
curl -s http://127.0.0.1:4500/openapi.json

# Sources
./venv/bin/python scripts/check_sources.py --live
```

`check_sources.py --live` effectue de vrais appels et peut consommer du quota.

---

## 7. Première connexion

1. Ouvrir `http://127.0.0.1:4500/admin`.
2. Se connecter avec les identifiants admin.
3. Créer un client dans **Apps** et conserver la clé et le secret.
4. Tester `/chat` ou `/search`.
5. Configurer les sources dans **Sources**.
6. Vérifier **Métriques** et **Logs**.

---

## 8. Mise à jour

```bash
git pull
source venv/bin/activate
pip install -r requirements.txt
sudo systemctl restart websearch-agent
```

ou :

```bash
docker compose up -d --build
```

Après un changement de code, régénérer la documentation :

```bash
./venv/bin/python scripts/gen_docs.py --write
./venv/bin/python scripts/gen_api_docs.py
./venv/bin/python scripts/gen_config_docs.py
```

---

## 9. Désinstallation

```bash
docker compose down
# Les volumes de données ne sont pas supprimés par défaut
```

Pour supprimer les données :

```bash
docker compose down -v
```

Cette opération est irréversible.
