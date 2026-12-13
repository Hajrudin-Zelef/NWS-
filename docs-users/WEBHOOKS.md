# WEBHOOKS — Événements sortants

> Voir aussi : [CONFIGURATION](./CONFIGURATION.md), [SECURITY](./SECURITY.md), [OBSERVABILITY](./OBSERVABILITY.md)

---

## 1. Principe

L'application peut envoyer des notifications HTTP après certains événements.

Configuration :

- `developer.webhooks_enabled` : active l'envoi ;
- `developer.webhook_url` : URL cible ;
- `developer.webhook_events` : liste des événements à livrer ;
- `developer.webhook_retries` : nombre de tentatives supplémentaires (0 à 5) ;
- `WEBHOOK_SECRET` (ou `developer.webhook_secret`) : secret HMAC partagé.

Les webhooks sont **désactivés par défaut**.

---

## 2. Événements

| Événement | Déclencheur |
|---|---|
| `chat.completed` | Réponse chat terminée |
| `chat.error` | Erreur pendant le chat |
| `search.completed` | Recherche terminée |
| `alert.*` | Alerte d'observabilité |

Seuls les événements sélectionnés dans `developer.webhook_events` sont livrés.
La correspondance accepte :

- un nom exact (`chat.completed`) ;
- un préfixe suivi de `.*` (`alert.*` livre `alert.disk`, `alert.cpu`…) ;
- `*` pour tout recevoir.

Une liste vide ne livre **aucun** événement. Le bouton **Tester** envoie
toujours `webhook.test`, quel que soit le filtre.

---

## 3. Payload

```json
{
  "event": "chat.completed",
  "timestamp": 1767268800.0,
  "data": {
    "thread_id": "...",
    "model": "...",
    "cached": false,
    "duration_ms": 1234,
    "sources": 3
  }
}
```

Le contenu exact dépend de l'événement. Aucun prompt complet ni secret n'est envoyé.

---

## 4. Sécurité

- L'URL est validée contre le SSRF : schémas `http`/`https`, refus des adresses privées et loopback.
- Les redirections sont limitées et revalidées.
- Timeout court (5 s).
- Maximum 3 redirections.
- **Signature HMAC** : si un secret est configuré, les en-têtes
  `X-NWS-Signature: sha256=<hmac>` et `X-NWS-Timestamp` sont ajoutés.
  La signature couvre `<timestamp>.<body>`.
- **Retries** : `developer.webhook_retries` tente à nouveau sur erreur réseau
  ou réponse `5xx` (0 à 5 tentatives supplémentaires, backoff 0,5 s / 1 s).
  La valeur par défaut `2` correspond à 3 tentatives au total.
- Le récepteur doit répondre rapidement en `2xx`.

Un webhook qui échoue ne bloque pas la requête principale.

---

## 5. Tester

1. Utiliser un service de test de webhook.
2. Renseigner l'URL dans **Paramètres → Développeur**.
3. Activer les webhooks.
4. Envoyer un message dans le chat.
5. Vérifier la réception et le payload.

---

## 6. Bonnes pratiques

- Utiliser HTTPS.
- Vérifier la signature HMAC et l'horodatage.
- Valider `User-Agent` et la source si nécessaire.
- Répondre `200` immédiatement, puis traiter en asynchrone.
- Prévoir des retries côté récepteur.
- Ne pas journaliser le payload complet s'il contient des données personnelles.
- Désactiver les webhooks s'ils ne sont pas utilisés.
