# JETONS JWT — Authentification par jetons (style OAuth2) et sécurité des accès

> Voir aussi : [API](./API.md), [CLIENTS_PLANS](./CLIENTS_PLANS.md), [SECURITY](./SECURITY.md)

> **Important** : ce mécanisme est un échange de jetons JWT maison, pas
> OAuth2 standard. Les bibliothèques OAuth2 génériques ne sont pas compatibles.

---

## 1. Vue d'ensemble

L'API accepte trois modes :

1. **Clé API** `ws_...` : simple, adaptée aux intégrations serveur.
2. **Jetons JWT (style OAuth2)** : recommandé pour les applications qui veulent des jetons courts et des scopes.
3. **Anonyme** : compatibilité, limité par IP.

L'interface admin utilise un quatrième mécanisme distinct : une session cookie.

| Mode | Credential | Durée | Scopes |
|---|---|---|---|
| Clé API | `ws_...` | Jusqu'à révocation | Ceux du client |
| JWT (style OAuth2) | `eyJ...` | 1 h | Ceux du client |
| Anonyme | Aucun | — | Aucun |
| Session admin | Cookie `admin_session` | 24 h | Admin complet |

---

## 2. Clé API

```http
X-API-Key: ws_votre_cle
```

ou :

```http
Authorization: Bearer ws_votre_cle
```

La clé identifie un client. Ses scopes, son plan et son rate limit s'appliquent. Une clé ne donne pas automatiquement tous les droits.

Création et révocation : [CLIENTS_PLANS](./CLIENTS_PLANS.md).

---

## 3. Jetons JWT (style OAuth2)

> Endpoint non standard : `POST /oauth/token` accepte un JSON
> `{client_id, client_secret}` et ne suit pas le flux *authorization code*.

### Obtenir un jeton

```http
POST /oauth/token
Content-Type: application/json

{
  "client_id": "...",
  "client_secret": "..."
}
```

Réponse :

```json
{
  "access_token": "eyJ...",
  "token_type": "Bearer",
  "expires_in": 3600,
  "client_id": "...",
  "scopes": ["read", "write"]
}
```

### Utiliser un jeton

```http
Authorization: Bearer eyJ...
```

### Rafraîchir

```http
POST /oauth/token/refresh
Content-Type: application/json

{"refresh_token": "eyJ..."}
```

Le endpoint accepte un **access token expiré depuis 15 minutes maximum**. Il n'y a pas de refresh token distinct.

Le rafraîchissement peut être désactivé ; il renvoie alors `404`.

### Détails du JWT

- Algorithme : HS256.
- Émetteur : `websearch-agent`.
- Durée : 3 600 s.
- Les scopes effectifs sont relus en base, pas dans le jeton.
- Un client désactivé perd immédiatement l'accès.

---

## 4. Scopes

| Scope | Accès |
|---|---|
| `read` | `/search`, `/rag/*`, `/deepsearch`, lectures de threads |
| `write` | `/chat`, suppression de thread |
| `admin` | Alternative à `read` pour `/metrics` |

Scopes par défaut d'un nouveau client : `read`, `write`.

Réponses :

- credential absent ou invalide : `401` avec `WWW-Authenticate` ;
- scope manquant : `403 {"detail":"Scope insuffisant."}`.

---

## 5. Plans et limites

| Plan | Rate limit | Concurrence | Streaming | Deepsearch |
|---|---:|---:|---|---|
| `basic` | 30/min | 2 | non | non |
| `standard` | 300/min | 6 | oui | oui |
| `unlimited` | illimité | 16 | oui | oui |

Le `rate_limit` explicite du client prime sur celui du plan. Un changement de plan réaligne la limite.

Détails : [CLIENTS_PLANS](./CLIENTS_PLANS.md).

---

## 6. Sessions admin

### Connexion

```http
POST /admin/api/login
Content-Type: application/json

{"username": "admin", "password": "...", "totp_code": "123456"}
```

La réponse contient un cookie `admin_session` et un `csrf_token`.

### Cookie

- `HttpOnly`
- `SameSite=Strict`
- `Secure` en production
- TTL 24 h
- stockage Redis en Échelle, mémoire en Simple

### CSRF

Toute mutation admin (`POST`, `PUT`, `DELETE`) exige :

```http
X-CSRF-Token: ...
```

Le jeton est renouvelé après chaque mutation réussie.

### Déconnexion

```http
POST /admin/api/logout
```

### 2FA

- TOTP, fenêtre ±30 s.
- Optionnelle : si `ADMIN_TOTP_SECRET` est absent, elle n'est pas exigée.
- Activation via `/admin/security/2fa`.

---

## 7. Rotation et révocation

- **Clé API** : régénération via l'admin ; l'ancienne clé cesse immédiatement de fonctionner.
- **Secret client** : régénération ; l'ancien secret ne permet plus d'obtenir de jeton.
- **JWT** : expire en 1 h ; la révocation du client invalide l'usage.
- **Session admin** : suppression d'une session ou déconnexion globale.

---

## 8. Exemples

### Python

```python
import requests

BASE = "https://example.com"

token = requests.post(
    f"{BASE}/oauth/token",
    json={"client_id": "...", "client_secret": "..."},
    timeout=10,
).json()["access_token"]

r = requests.post(
    f"{BASE}/chat",
    headers={"Authorization": f"Bearer {token}"},
    json={"message": "Bonjour"},
    timeout=60,
)
print(r.json()["response"])
```

### JavaScript

```javascript
const base = "https://example.com";

const tokenResponse = await fetch(`${base}/oauth/token`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ client_id: "...", client_secret: "..." })
});
const { access_token } = await tokenResponse.json();

const chat = await fetch(`${base}/chat`, {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    "Authorization": `Bearer ${access_token}`
  },
  body: JSON.stringify({ message: "Bonjour" })
});
console.log((await chat.json()).response);
```

### cURL

```bash
TOKEN=$(curl -s -X POST https://example.com/oauth/token \
  -H "Content-Type: application/json" \
  -d '{"client_id":"...","client_secret":"..."}' | jq -r .access_token)

curl -s -X POST https://example.com/chat \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"message":"Bonjour"}'
```

---

## 9. Bonnes pratiques

1. Utiliser les jetons JWT pour les applications navigateur ou distribuées.
2. Accorder le minimum de scopes.
3. Stocker les secrets côté serveur, jamais dans le frontend.
4. Renouveler les clés périodiquement.
5. Désactiver un client inutilisé plutôt que de le laisser actif.
6. Activer la 2FA admin.
7. Ne jamais journaliser un jeton ou un secret.
8. Utiliser HTTPS.

---

## 10. Diagnostic

| Symptôme | Cause probable |
|---|---|
| `401` | Clé ou jeton absent/invalide, client désactivé |
| `403` scope | Scope manquant en base |
| `401` admin | Session absente ou expirée |
| `403` CSRF | En-tête `X-CSRF-Token` absent/périmé |
| `429` | Rate limit ou concurrence |
| Jeton invalide après redémarrage | `JWT_SECRET` non stable |

Pour un `JWT_SECRET` stable, laisser l'application le générer dans `data/.env` ou le définir explicitement.
