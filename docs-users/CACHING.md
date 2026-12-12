# CACHING — Caches et invalidation

> Voir aussi : [AGENT](./AGENT.md), [API](./API.md), [LIMITS](./LIMITS.md)

---

## 1. Caches applicatifs

| Cache | TTL | Taille | Clé | Portée |
|---|---:|---:|---|---|
| Réponses agent | 300 s | 200 | `client|query|outils` | `/chat` par client |
| Recherche `/search` | 60 s | 1 000 | requête + paramètres + groupe + enrichissement | `/search` |
| Résultat négatif `/search` | 2 s | — | requête | `/search` |
| Catalogue de modèles | 6 h | — | fournisseur | Global |
| Traduction cross-lingue | 24 h | 1 000 | texte + sens | RAG |
| Deepsearch | 300 s | 500 | payload avec modèle | Deepsearch |
| Settings | 30 s | — | fichier | Global |
| Flux RSS | 10 min | par flux | URL du flux | Actualités |

---

## 2. Cache agent

- TTL : 300 s.
- Taille : 200 entrées.
- Clé : `client_id` + requête + outils routés.
- **Isolation** : aucune réponse n'est partagée entre deux clients.
- Un hit renvoie la réponse avec `cached: true`.
- Le cache est vidé par `POST /admin/cache/clear`.

Le cache agent est distinct du cache de `/search`.

---

## 3. Cache `/search`

- TTL : 60 s.
- Taille : 1 000 entrées.
- Single-flight : une seule requête identique est exécutée à la fois.
- Résultat négatif mémorisé 2 s.
- En-tête `X-Cache: HIT` ou `MISS`.
- La clé inclut les paramètres, le groupe et le mode d'enrichissement.
- Le tirage de source n'a lieu qu'après un miss : un hit ne consomme pas la rotation.

`POST /admin/cache/clear` ne vide **pas** ce cache.

---

## 4. Cache de modèles

- Catalogue OpenCode Zen/Go mis en cache 6 h.
- Fichier de cache configurable par `MODELS_CACHE_PATH`.
- Écriture atomique.
- Un rafraîchissement peut être demandé via `GET /admin/api/models/catalog?refresh=true`.

---

## 5. Cache cross-lingue

- Cache de traduction 24 h, 1 000 entrées.
- Quotas par étage de traduction.
- Pause de 300 s sur `429`.
- Disjoncteur après 3 échecs.
- En cas d'échec, la requête d'origine continue.

---

## 6. Cache deepsearch

- TTL : 300 s.
- Taille : 500 entrées.
- Éviction FIFO.
- Clé : hash du payload **sans le modèle**.

Changer de modèle peut donc renvoyer une réponse mise en cache.

---

## 7. Invalidation

| Action | Effet |
|---|---|
| `POST /admin/cache/clear` | Vide le cache agent |
| Modification d'un chunk | Met à jour l'index, pas les caches de réponse |
| Modification de settings | Prise en compte après 30 s |
| Redémarrage | Vide tous les caches mémoire |
| Changement de source | Effectif au prochain miss |

---

## 8. Diagnostiquer un cache

1. Vérifier `X-Cache` sur `/search`.
2. Vérifier `cached` dans les réponses agent et deepsearch.
3. Comparer deux requêtes identiques espacées de moins de 60 s.
4. Vérifier le TTL dans les réglages.
5. Redémarrer si un cache incohérent persiste.

---

## 9. Pièges connus

- Le cache deepsearch ignore le modèle.
- Le cache `/search` n'est pas vidé par le bouton admin.
- Un cache de 300 s peut masquer une modification de source.
- Les réponses mises en cache ne reflètent pas les changements de prompt ou de modèle.
