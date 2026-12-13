# PLUG-INS — Catalogue, installation et permissions

> Voir aussi : [MCP](./MCP.md), [MODULES](./MODULES.md), [WEBHOOKS](./WEBHOOKS.md), [SECURITY](./SECURITY.md)

---

## 1. Principe

Le catalogue de plug-ins regroupe les intégrations que vous ajoutez à NWS :

- **connecteurs** : services externes (Notion, GitHub, GitLab, Slack, bases de
  données, stockage objet, moteurs de recherche…) ;
- **serveurs MCP** : outils exposés par un serveur MCP distant ;
- **skills** : prompts spécialisés injectés à la demande sur `/chat` ;
- **intégrations natives** : webhook, RSS, fetch, mémoire, fichiers… ;
- **bundles** : connecteur et skills associés.

Aucun code tiers n'est exécuté. Les connecteurs sont déclaratifs et les skills
sont des prompts.

**À ne pas confondre** avec les **modules métier** ([MODULES](./MODULES.md)),
qui ajoutent des consignes au prompt, ni avec les **sources de recherche**
([SEARCH_SOURCES](./SEARCH_SOURCES.md)).

---

## 2. Types et états

| Type | Rôle | Configuration |
|---|---|---|
| `native` | Fonction intégrée | URL ou paramètres simples |
| `connector` | Appel sortant vers un service | Clé API ou jeton OAuth |
| `mcp` | Relais vers un serveur MCP distant | Endpoint HTTP + jeton |
| `skill` | Prompt spécialisé | Aucune |
| `bundle` | Connecteur + skills | Selon le bundle |

Un plug-in peut être **inclus** (déjà disponible), **installable** ou
**bientôt disponible**. Les secrets de configuration sont stockés côté serveur
et ne sont jamais renvoyés en clair.

---

## 3. Gratuit et Premium

- **Gratuit** : le catalogue est **visible en lecture seule**. Les boutons
  d'installation, de configuration, de test et de suppression sont masqués.
  Aucune connexion ne peut être installée : il n'y a donc pas de limite de
  connexions actives à appliquer.
- **Premium** : installation, configuration, test, activation/désactivation et
  suppression.

Toute mutation sans licence renvoie `402`.

---

## 4. Installer et configurer

1. Ouvrir **Paramètres → Plug-ins**.
2. Filtrer par type (connecteurs, skills, MCP) ou rechercher par nom.
3. Cliquer sur **Installer** (ou **Configurer** si déjà installé).
4. Renseigner les champs demandés (clé API, URL, jeton).
5. Cliquer sur **Tester** : NWS effectue un appel réel court avec garde-fou
   SSRF et timeout.
6. Activer ou désactiver le plug-in à tout moment.
7. **Supprimer** retire l'installation et efface les secrets associés.

Un plug-in installé mais désactivé n'est pas utilisable par les apps.

---

## 5. Permissions par application

L'installation est globale, mais son **usage est contrôlé par app** :

| Contrôle | Effet |
|---|---|
| Scope `connector:read` | Autorise les connecteurs |
| Scope `mcp:tools` | Autorise les serveurs MCP |
| `allowed_plugins` | Liste des connecteurs/serveurs autorisés (`*` = tous) |
| `allowed_tools` | Restreint les outils d'un serveur (`serveur:outil`, `serveur:*`) |

Une liste vide refuse tout. `tools/list` ne renvoie que les outils autorisés et
chaque appel est journalisé.

Configuration : **Apps → Scopes & restrictions**.

---

## 6. Skills à la demande

Les skills sont des prompts, **tous Premium**. Une fois installés et activés,
ils peuvent être appelés sur un tour de chat :

```json
POST /chat
{"message": "Résume ce document", "skill": "skill-resume"}
```

- `400` si le skill est inconnu ;
- `403` s'il n'est pas installé ou désactivé.

Les skills actifs sont aussi ajoutés au prompt système global.

---

## 7. Endpoints utiles

| Méthode | Endpoint | Usage |
|---|---|---|
| `GET` | `/admin/plugins/catalog` | Catalogue + état d'installation |
| `POST` | `/admin/plugins/catalog/{id}/install` | Installer / mettre à jour |
| `POST` | `/admin/plugins/catalog/{id}/toggle` | Activer / désactiver |
| `POST` | `/admin/plugins/catalog/{id}/test` | Tester la configuration |
| `DELETE` | `/admin/plugins/catalog/{id}` | Désinstaller |
| `GET` | `/admin/modules` | Modules métier (alias `/admin/plugins`) |

---

## 7bis. Plug-ins code (v2)

Les plug-ins code exécutent du Python fourni par un éditeur. Ils sont
**désactivés par défaut** et nécessitent un manifeste **signé Ed25519**.

### Signature

```bash
# 1. Générer une paire de clés (conserver la clé privée hors du dépôt)
python scripts/code_plugin_sign.py keygen

# 2. Exporter la clé publique côté serveur
export CODE_PLUGIN_PUBLIC_KEY="<clé publique>"

# 3. Signer le manifeste
python scripts/code_plugin_sign.py sign \
  --manifest manifest.json --code main.py \
  --key private.key --out manifest.signed.json
```

Manifeste :

```json
{
  "id": "hello",
  "name": "Hello",
  "version": "1.0.0",
  "entrypoint": "main.py",
  "permissions": [],
  "code_sha256": "…",
  "signature": "…"
}
```

Le code doit exposer `run(input)` et retourner une valeur JSON-sérialisable.

### Installation et exécution

```http
POST /admin/code-plugins/install
{"manifest": {...}, "code": "def run(value): ..."}

POST /admin/code-plugins/hello/run
{"input": {"x": 1}}

POST /admin/code-plugins/toggle
{"enabled": true}

POST /admin/code-plugins/kill
```

`GET /admin/code-plugins` liste l'état, la clé publique configurée et
l'isolation disponible. `DELETE /admin/code-plugins/{id}` supprime le plug-in.

### Isolation

- Sous-processus `python -I -S -B`, sans secret applicatif dans l'environnement.
- Limites : mémoire 256 Mo, CPU/timeout 5 s, fichiers 10 Mo, 64 descripteurs.
- Réseau : si la permission `network` n'est pas déclarée, exécution via
  `unshare -n` ; si l'isolation réseau n'est pas disponible, l'exécution est
  **refusée** (fail-closed). Sinon, déclarer `network` dans le manifeste.
- Le code est copié dans un dossier temporaire ; le dossier installé n'est pas
  modifié.

> Ce bac à sable est une isolation de processus, **pas une frontière de
> sécurité** contre du code malveillant. N'installer que des plug-ins signés
> par une source de confiance.

### Kill switch

- `code_plugins.enabled` dans les réglages (désactivé par défaut) ;
- variable `CODE_PLUGINS_KILL=1` pour couper immédiatement, même si le réglage
  est activé.

---

## 8. Sécurité et limites

- Secrets masqués dans l'API et les logs.
- URL validée contre le SSRF ; redirections refusées ou revalidées.
- Timeouts courts sur les tests et les appels.
- Aucun code tiers exécuté ; les plug-ins code sandboxés sont prévus en v2.
- Google Drive et Gmail acceptent un access token **ou** un refresh token
  (`client_id`, `client_secret`, `refresh_token`) renouvelé automatiquement.
- Les requêtes SQL sont limitées aux `SELECT`/`WITH` en lecture seule.
