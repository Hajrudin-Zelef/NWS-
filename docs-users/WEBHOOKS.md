# WEBHOOKS — Événements sortants

> Voir aussi : [CONFIGURATION](./CONFIGURATION.md), [SECURITY](./SECURITY.md), [OBSERVABILITY](./OBSERVABILITY.md)

---

## 1. Principe

L'application peut envoyer des notifications HTTP après certains événements.

Configuration :

- `developer.webhooks_enabled` : active l'envoi ;
- `developer.webhook_url` : URL cible.

Les webhooks sont **désactivés par défaut**.

---

## 2. Événements

| Événement | Déclencheur |
|---|---|
| `chat.completed` | Réponse chat terminée |
| `chat.error` | Erreur pendant le chat |
| `search.completed` | Recherche terminée |
| `alert.*` | Alerte d'observabilité |

---

## 3. Payload

```json
{
  "event": "chat.completed",
  "timestamp": "2026-01-01T12:00:00Z",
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
- Valider `User-Agent` et la source si nécessaire.
- Répondre `200` immédiatement, puis traiter en asynchrone.
- Prévoir des retries côté récepteur.
- Ne pas journaliser le payload complet s'il contient des données personnelles.
- Désactiver les webhooks s'ils ne sont pas utilisés.
