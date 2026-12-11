# Changelog

Toutes les évolutions notables du logiciel. Format inspiré de
[Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), versionnage
[SemVer](https://semver.org/lang/fr/).

## [1.0.0] - 2026-12-10

Première version distribuable.

### Inclus

- Recherche web multi-sources avec rotation équitable et groupes payant/gratuit.
- Chat agentique (JSON et SSE), threads persistants, résumés glissants.
- RAG sur corpus versionné : base lecture seule, overlay add/override/tombstone,
  déduplication, historique et export.
- Deepsearch corpus + web avec synthèse citée, budget LLM et repli extractif.
- API multi-tenant : clés, scopes, plans (`basic`, `standard`, `unlimited`),
  concurrence, quotas, OAuth2, `request_id`, webhooks.
- Admin : Dashboard, Activité, Métriques, Logs, Service, Corpus, Deepsearch,
  Sources, Clients, Paramètres, Feedback qualité.
- Feedback 👍/👎 avec journal sans contenu et file de correction.
- Observabilité : journal d'appels, spans, rollup horaire, alertes, santé
  serveur.
- Sécurité : secrets en coffre 0600, argon2, 2FA, CSRF, SSRF, rédaction des
  logs, anonymisation IP, rétention.
- Exploitation : Docker Compose, sauvegarde/restauration, `doctor`, smoke test,
  déploiement avec rollback.

### Notes de mise à jour

Aucune migration manuelle : les migrations 002 et 003 s'appliquent au démarrage
et sont enregistrées dans `data/schema_version.json`.
