# TROUBLESHOOT — Guide de dépannage

> Voir aussi : [INSTALL](./INSTALL.md), [DEPLOYMENT](./DEPLOYMENT.md), [CONFIGURATION](./CONFIGURATION.md), [SECURITY](./SECURITY.md)

---

## 1. Le serveur ne démarre pas

### Vérifier les logs

```bash
docker compose logs --tail=200 websearch-agent
sudo journalctl -u websearch-agent -n 200 --no-pager
```

### Causes fréquentes

| Cause | Vérification |
|---|---|
| Port occupé | `ss -ltnp | grep 4500` |
| Dépendance manquante | `pip install -r requirements.lock.txt` |
| Migration 002 échouée | Logs `CRITICAL` au démarrage |
| Mot de passe admin absent en production | `ENVIRONMENT=production` et `ADMIN_PASSWORD_HASH` |
| Fichier de configuration illisible | Permissions de `data/settings.json` |
| `JWT_SECRET` instable | Vérifier `data/.env` |

En production, un échec de la migration 002 est **bloquant** : le serveur refuse de démarrer.

---

## 2. Erreur 401 admin

- Vérifier le cookie `admin_session`.
- Se reconnecter.
- Vérifier que l'horloge système est correcte (TOTP).
- Vérifier `ADMIN_USER` et le hash du mot de passe.
- Un redémarrage invalide les sessions en mémoire.

---

## 3. Erreur 403 CSRF

- L'en-tête `X-CSRF-Token` est absent ou périmé.
- Recharger la page admin pour récupérer un jeton.
- Vérifier que le client envoie les cookies (`credentials: include`).
- Vérifier que la mutation passe bien par `/admin`.

---

## 4. Erreur 429

| Type | Signification |
|---|---|
| Rate limit | Trop de requêtes sur 60 s |
| Concurrence | Trop de requêtes simultanées |

- Attendre ou réduire la concurrence.
- Vérifier le plan du client.
- Vérifier `MAX_CONCURRENT_LLM`.
- Les 429 de concurrence renvoient `Retry-After: 2`.
- Les 429 de rate limit n'ont pas d'en-tête `Retry-After`.

---

## 5. Aucun résultat de recherche

1. Vérifier `/health`.
2. Vérifier **Sources** : source active, clé présente, santé, circuit.
3. Vérifier le quota et le plafond payant.
4. Tester la source depuis **⭐ Premium → Sources → carte → Tester**.
5. Vérifier les logs `source.call.empty` ou `source.call.error`.
6. Vérifier que `DISABLED_SOURCES` ne bloque pas la source.
7. Vérifier la connectivité sortante et le DNS.

Rappel : en chat et `/search`, une seule source est sélectionnée par requête. Le fallback gratuit n'est déclenché que si le groupe payant renvoie zéro résultat.

---

## 6. Erreurs LLM

### Aucun modèle disponible

- Vérifier `OPENCODE_API_KEY` ou `OPENROUTER_API_KEY`.
- Vérifier le catalogue dans **Modèles**.
- Vérifier le plan et le tier du modèle.
- Vérifier le budget.

### Réponse vide

- Le modèle a répondu sans contenu.
- Une nouvelle tentative est faite.
- Vérifier les logs `llm.error`.
- Changer de modèle si le problème persiste.

### 401 fournisseur

- Clé invalide ou expirée.
- Le provider peut être bloqué 600 s après un 401.
- Corriger la clé puis redémarrer si nécessaire.

### Budget épuisé

- `402` sur `/deepsearch`.
- Vérifier `data/llm_usage.json`.
- Augmenter le budget ou attendre le mois suivant.

---

## 7. Corpus et RAG

### Index vide

- Vérifier `CORPUS_DIR`.
- Lancer :

```bash
./venv/bin/python sources/corpus.py
```

- Vérifier les logs de construction.
- Vérifier que le corpus contient des fichiers `.md` avec frontmatter.

### Tous les résultats sont vides

- Vérifier `RAG_MIN_RATIO` et `RAG_MIN_MATCHED`.
- Vérifier `RAG_QUALITY_MIN_BM25`.
- Vérifier la version demandée (une version absente donne un résultat vide).
- Vérifier `RAG_CROSSLINGUAL`.

### Un chunk a disparu

- Vérifier les tombstones dans `data/corpus-overlay/deletions.json`.
- Consulter l'historique du corpus.
- Restaurer via **Corpus → Explorateur** ou l'API admin.

### Index corrompu

- Sauvegarder `data/corpus-overlay/`.
- Supprimer `data/corpus.sqlite`.
- Reconstruire l'index.
- Ne pas supprimer l'index si le corpus est absent : le garde-fou anti-effacement bloque la purge.

---

## 8. Docker

### Le conteneur redémarre en boucle

```bash
docker compose logs --tail=200 websearch-agent
docker compose config
```

Vérifier :

- les variables obligatoires ;
- les permissions de `data/` ;
- les chemins de montage ;
- le healthcheck.

### Le conteneur ne voit pas une modification Python

Le code est monté en bind dans l'override. Redémarrer :

```bash
docker compose restart websearch-agent
```

Un rebuild n'est nécessaire qu'après un changement de dépendances.

### SearXNG inaccessible

- Vérifier le port 8080.
- Vérifier `SEARXNG_URL`.
- Vérifier que l'instance répond.
- Vérifier les logs `searxng`.

---

## 9. Performance

### Réponses lentes

- Vérifier le modèle utilisé.
- Vérifier les timeouts.
- Vérifier le nombre de sources.
- Vérifier le cache.
- Vérifier la charge CPU/mémoire.

### Mémoire élevée

- Réduire `MAX_CONCURRENT_LLM`.
- Réduire la taille des caches.
- Vérifier les fuites dans les threads.
- Redémarrer périodiquement si nécessaire.

### Beaucoup de 429

- Réduire la concurrence côté client.
- Augmenter la limite du plan.
- Vérifier `CONCURRENCY_WAIT_SECONDS`.

---

## 10. Sécurité

### Clé exposée

1. Révoquer immédiatement la clé chez le fournisseur.
2. Régénérer le secret côté application.
3. Vérifier les logs et les accès.
4. Ne pas réécrire l'historique git sans procédure.

### IP suspecte

- Consulter **Activité Premium** (top IP / journal) ou les logs.
- Vérifier les 401/403.
- Réduire les scopes.
- Désactiver le client.
- Anonymiser les IP si nécessaire.

### Documentation publique

La documentation `/guides` est publique. Ne jamais y mettre :

- clé, token, mot de passe ;
- URL interne ;
- email personnel ;
- nom de client réel ;
- chemin absolu sensible.

---

## 11. Diagnostic rapide

```bash
# Santé
curl -s http://127.0.0.1:4500/health

# Index API
curl -s http://127.0.0.1:4500/api

# Logs récents
curl -s "http://127.0.0.1:4500/admin/logs/v2?limit=50" \
  -H "Cookie: admin_session=..."

# Statut des sources
curl -s http://127.0.0.1:4500/admin/api/sources/health \
  -H "Cookie: admin_session=..."

# Test d'une source
curl -s -X POST http://127.0.0.1:4500/admin/sources/tavily/test \
  -H "Cookie: admin_session=..." \
  -H "X-CSRF-Token: ..." \
  -H "Content-Type: application/json" \
  -d '{"q":"test"}'
```

Les commandes admin exigent une session valide et, pour les mutations, un jeton CSRF.
