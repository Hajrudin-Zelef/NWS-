# SECURITY — Sécurité, menaces et durcissement

> Voir aussi : [OAUTH](./OAUTH.md), [PRIVACY](./PRIVACY.md), [CONFIGURATION](./CONFIGURATION.md), [DEPLOYMENT](./DEPLOYMENT.md)

---

## 1. Modèle de confiance

| Zone | Acteurs | Confiance |
|---|---|---|
| Internet | Clients API anonymes ou authentifiés, navigateurs admin | Non fiable |
| Reverse proxy | Nginx, terminaison TLS | Semi-fiable |
| Application | FastAPI, agent, sources, corpus | Fiable |
| Hôte | Fichiers `data/`, volumes Docker, secrets | Critique |

Les frontières importantes sont : l'entrée HTTP, l'exécution d'outils et de requêtes sortantes, l'accès admin, l'écriture dans l'overlay du corpus et la lecture des secrets.

---

## 2. Authentification et autorisation

### Modes

| Mode | Usage | Vérification |
|---|---|---|
| Cookie `admin_session` | Interface et API admin | Session opaque (mémoire en Simple, Redis en Échelle), 24 h |
| Clé API `ws_...` | Intégrations serveur | Hash SHA-256 en base |
| Jetons JWT (style OAuth2) | Intégrations avec rotation | HS256, `iss=websearch-agent`, 1 h |
| Anonyme | Compatibilité | Limité par IP, désactivable |
| Lien corpus `/c/{token}` | Partage d'un chunk | HMAC signé, non énumérable |

### Scopes

- `read` : `/search`, `/rag/*`, `/deepsearch`, lectures de threads.
- `write` : `/chat`, suppression de thread.
- `admin` : alternative à `read` pour `/metrics` ; **ne protège pas** `/admin/*`.

Les scopes effectifs sont lus en base à chaque requête, pas dans le JWT. Un client désactivé perd immédiatement l'accès.

### Sessions admin

- Cookie `HttpOnly`, `SameSite=Strict`, `Secure` en production (`ADMIN_COOKIE_SECURE=false` uniquement pour un HTTP direct local).
- En Simple, un redémarrage déconnecte les admins ; en Échelle, les sessions sont dans Redis.
- 2FA TOTP optionnelle ; si `ADMIN_TOTP_SECRET` est absent, la 2FA n'est pas exigée.
- Anti-brute-force : 5 tentatives de connexion par 5 minutes et par IP.
- CSRF : toute mutation admin (`POST`, `PUT`, `DELETE`) exige `X-CSRF-Token`, renouvelé après succès.

> **Simple** : un seul worker (sessions, CSRF et rate limit en mémoire).
> **Échelle** : PostgreSQL + Redis, plusieurs workers/instances pris en charge.

---

## 3. Défenses en profondeur

### Entrées HTTP

- Corps limité à **10 Ko** ; au-delà, `413`.
- Longueurs validées par Pydantic : message `/chat` 500 caractères, requête `/search` 500, `/rag/search` 2000.
- En-têtes de sécurité : `nosniff`, `DENY`, `no-referrer`, `Permissions-Policy`, CSP en production, HSTS optionnel.
- CORS : `*` sans credentials par défaut ; configurer `CORS_ORIGINS` pour restreindre.
- `X-Request-ID` validé ou remplacé par un UUID.

### Secrets

- `.env` et `data/` ne sont pas versionnés.
- `settings.json` est écrit en `0600`.
- Les logs rédigent les motifs de clés (`sk-`, `ghp_`, `github_pat_`, `Bearer`, `sshpass`) et les champs sensibles (`authorization`, `cookie`, `password`, `secret`, `api_key`, `totp_secret`).
- L'API admin `GET /admin/env/{key}/reveal` est réservée à la session admin et refuse les secrets critiques.
- Les clés clients sont stockées sous forme de hash SHA-256 ; le secret n'est affiché qu'à la création ou à la régénération.

### SSRF et requêtes sortantes

Les URLs fournies par l'utilisateur ou par un webhook sont validées avant fetch :

- schémas autorisés : `http`, `https` ;
- refus des adresses privées, loopback, link-local, CGNAT et ULA IPv6 ;
- résolution DNS contrôlée pour éviter le rebinding ;
- redirections limitées et revalidées.

La lecture de page passe par un extracteur qui applique cette validation. Les webhooks suivent les mêmes règles.

### Corpus

- La base `/corpus` est en lecture seule.
- Les mutations vont dans `data/corpus-overlay` avec confinement de chemins (`..`, chemins absolus et `.git` refusés).
- Les écritures sont atomiques (`tempfile` + `fsync` + `replace`).
- Les suppressions de la base sont des tombstones réversibles, pas des écritures dans la base.
- Les chunks publics utilisent un jeton HMAC, avec `noindex` et rate limit.

### Isolation d'exécution

- Le conteneur tourne en UID non-root, avec `no-new-privileges` et système de fichiers racine en lecture seule.
- `data/` est un volume inscriptible ; `/corpus` est monté en lecture seule.
- Les outils sont exécutés dans un pool de threads borné.

---

## 4. Menaces et mitigations

| Menace | Mitigation |
|---|---|
| Vol de clé API | Hash en base, révocation, rotation, scopes minimaux |
| Vol de session admin | Cookie HttpOnly/SameSite, 2FA, TTL 24 h, invalidation |
| CSRF | Jeton HMAC lié à la session sur les mutations |
| Brute-force login | 5 tentatives / 5 min / IP |
| Abus de débit | Rate limit client/IP, concurrence, plans |
| SSRF via URL | Validation IP/DNS, redirections contrôlées |
| Injection de prompt | Prompts système, marqueurs de refus, sources bornées |
| Fuite de secrets dans les logs | Rédaction par motif et par champ |
| Corruption du corpus | Overlay, tombstones, historique, vérification, déduplication |
| Fuite de données personnelles | Anonymisation IP, rétention, absence de prompt/réponse dans `api_calls` |

---

## 5. Durcissement recommandé

1. Placer l'application derrière Nginx et **ne pas exposer directement** le port applicatif.
2. Utiliser `ENVIRONMENT=production` et `PUBLIC_API_ANONYMOUS=false` ; garder `PUBLIC_DOCS=true` pour publier la référence API, ou `false` pour la fermer.
3. Activer la 2FA admin et un mot de passe fort (Argon2id).
4. Définir `CORS_ORIGINS` avec les origines réellement utilisées.
5. Restreindre l'accès à SearXNG au réseau local.
6. Monter `/corpus` en lecture seule et sauvegarder `data/` et l'overlay.
7. Vérifier les permissions de `.env` et `data/settings.json` (`0600`, propriétaire du service) ; un avertissement est journalisé au démarrage sinon.
8. Faire tourner un seul worker Uvicorn, ou externaliser sessions/CSRF/rate limit.
9. Surveiller les alertes 5xx, p95, budget et erreurs d'authentification.
10. Faire des sauvegardes chiffrées : elles contiennent `.env` et les conversations.

---

## 6. Signaler une vulnérabilité

Ne pas ouvrir d'issue publique contenant un secret, une URL interne ou un payload exploitable. Fournir :

- version ou commit ;
- endpoint concerné ;
- étapes de reproduction minimales ;
- impact observé ;
- correctif suggéré si disponible.

Les secrets exposés doivent être **révoqués immédiatement** avant toute analyse plus poussée.
