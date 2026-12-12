# SOURCE_HEALTH — Santé, circuit et télémétrie des sources

> Voir aussi : [SEARCH_SOURCES](./SEARCH_SOURCES.md), [OBSERVABILITY](./OBSERVABILITY.md), [ADMIN_UI](./ADMIN_UI.md)

---

## 1. Objectif

Le système évite de marteler une source en échec. Trois mécanismes complémentaires décident si une source peut être appelée :

1. **la santé** (état durable) ;
2. **le circuit breaker** (protection rapide) ;
3. **les quotas** (budget).

La décision finale est centralisée dans `usable()`.

---

## 2. Santé

| État | Signification |
|---|---|
| `ok` | Réponses récentes avec résultats |
| `degraded` | Résultats vides ou erreurs isolées |
| `down` | Trop d'échecs consécutifs |
| `unknown` | Pas encore assez de données |

Règles :

- `down` après **3 erreurs** ou **5 réponses vides** consécutives ;
- récupération après **300 s** ;
- `usable()` refuse une source `down`.

---

## 3. Circuit breaker

| Paramètre | Valeur |
|---|---|
| Ouverture | 3 échecs ou 5 vides |
| Durée d'ouverture | 60 s |
| Semi-ouvert | Après expiration |
| Fermeture | Premier succès en semi-ouvert |

États exposés par les métriques : `closed`, `open`, `half_open`.

Le circuit et la santé sont indépendants. Un circuit peut être semi-ouvert alors que la santé reste `down` : dans ce cas, la source reste exclue jusqu'à la récupération de santé (environ 300 s).

---

## 4. Quotas

- Seules les sources payantes du registre ont un quota.
- Les compteurs sont dans `data/budget.json`.
- Réservation avant appel, non remboursée en cas d'échec.
- Remise à zéro quotidienne.
- Le plafond global (`sources.paid_daily_cap`) peut rendre toutes les payantes indisponibles.

Une source épuisée est ignorée jusqu'au lendemain, sans erreur 500.

---

## 5. Télémétrie

Chaque appel produit un événement de télémétrie :

- `ok` si au moins un résultat ;
- `empty` si zéro résultat ;
- `error` si exception.

L'événement met à jour :

- les statistiques de la source ;
- le circuit breaker ;
- l'état de santé ;
- le journal JSONL.

Les événements sont visibles dans **Métriques → Sources** et dans `/admin/api/sources/health`.

---

## 6. Rotation des clés

Pour les fournisseurs à pool :

- `401`, `402`, `403` : clé considérée morte pour le processus ;
- `429` : pause de 300 s ;
- `alive()` filtre les clés indisponibles.

Une clé morte n'est pas réhabilitée sans redémarrage. Les pools sont pris en charge par Tavily, You.com, Parallel et Oxylabs ; les autres sources utilisent une clé unique.

---

## 7. Métriques et snapshots

- Compteurs mémoire par source.
- Snapshots SQLite toutes les 60 s.
- Rétention : 7 jours.
- Fichier : `METRICS_DB_PATH`.

Les snapshots alimentent les graphiques de l'onglet **Métriques** et l'historique `/admin/metrics/history`.

La vue **Sources Analytics** expose l'état courant : succès, réponses vides,
erreurs, latence, quota, pool, canary et dernière utilisation. Elle s'appuie
sur `/admin/sources`, `/admin/router` et `/admin/sources/pools`.
En gratuit, elle est en **lecture seule** ; en Premium, elle ajoute
**Pools & rotation**, **Routage** et les actions de pilotage.
L'endpoint `/admin/api/sources/health` reste disponible pour un diagnostic
automatisé (santé, budget, quotas).

---

## 8. Diagnostic

### Une source n'apparaît pas

Vérifier :

- présence dans le registre ;
- clé disponible ;
- source désactivée ;
- santé `down` ;
- circuit ouvert ;
- quota épuisé ;
- plafond payant atteint.

### Une source échoue systématiquement

1. Tester depuis **⭐ Premium → Sources → carte → Tester** (un appel réel,
   potentiellement facturé).
2. Vérifier les logs `source.call.error`.
3. Contrôler la clé et le quota fournisseur.
4. Vérifier la connectivité sortante et le DNS.
5. Redémarrer si une clé a été marquée morte.

### Toutes les sources payantes sont ignorées

Le plafond `sources.paid_daily_cap` est probablement atteint. Le système bascule sur SearXNG. Vérifier `data/budget.json` et le réglage dans **Sources**.
