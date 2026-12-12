# GLOSSAIRE — Termes du projet

> Voir aussi : [SEARCH_SOURCES](./SEARCH_SOURCES.md), [CORPUS](./CORPUS.md)

---

## A

**Agent** — Boucle qui reçoit une question, choisit un modèle et des outils, exécute des recherches puis synthétise une réponse citée.

**Adaptateur** — Module d'intégration d'une source de recherche.

**API key** — Clé `ws_...` identifiant un client. Stockée sous forme de hash.

**Argon2id** — Fonction de hachage utilisée pour le mot de passe admin.

## B

**BM25** — Score de pertinence utilisé par SQLite FTS5.

**Base corpus** — Répertoire documentaire en lecture seule (`CORPUS_DIR`).

## C

**Chunk** — Unité documentaire Markdown avec frontmatter, indexée séparément.

**Circuit breaker** — Protection qui coupe une source après trop d'échecs.

**Corpus** — Base documentaire locale utilisée par le RAG.

**CSRF** — Protection des mutations admin par jeton.

## D

**Datasets** — Catalogue de jeux de données publics.

**Deepsearch** — Recherche approfondie multi-sources avec synthèse.

**DSML** — Format de balisage utilisé par certains modèles pour les appels d'outils.

## F

**FTS5** — Extension SQLite de recherche plein texte.

## G

**Groupe** — Catégorie de sources : `payant`, `gratuit`, `data`, `autre`.

## H

**Health** — État d'une source : `ok`, `degraded`, `down`, `unknown`.

## J

**JWT** — Jeton signé (style OAuth2), durée 1 h.

## L

**Licence d'instance** — Autorisation premium signée (`nws-prem-…`) liée à
l'installation, vérifiée hors-ligne ; débloque `/rag` et `/deepsearch`.

**LLM** — Grand modèle de langage utilisé pour le raisonnement et la synthèse.

## M

**MoE** — Mixture of Experts ; ici, routage par intention et sélection de sources.

## N

**nws-prem-** — Préfixe des clés de licence premium NWS (payload v3 signé Ed25519).

## O

**Overlay** — Couche mutable du corpus pour les ajouts, surcharges et tombstones.

**OAuth2** — Flux d'authentification par `client_id` et `client_secret` ; implémentation non standard (`/oauth/token`).

## P

**Plan** — Niveau d'accès d'un client : `basic`, `standard`, `unlimited`.

**Premium** — Fonctions payantes de l'instance (`/rag`, `/deepsearch`,
enrichissement corpus), activées par une licence d'instance.

**Prompt système** — Instructions permanentes données au modèle.

## Q

**Quota** — Nombre maximal d'appels quotidiens pour une source payante.

## R

**RAG** — Retrieval-Augmented Generation ; recherche documentaire avant génération.

**Rate limit** — Limite de débit par client ou par IP.

**RRF** — Reciprocal Rank Fusion ; fusion des résultats de plusieurs sources.

## S

**Scope** — Permission d'un client : `read`, `write`, `admin`.

**SearXNG** — Méta-moteur open source utilisé comme source gratuite.

**SSE** — Server-Sent Events ; streaming de la réponse chat.

**SSRF** — Server-Side Request Forgery ; accès non autorisé à des ressources internes.

**Snapshot** — Mesure périodique des métriques.

## T

**Thread** — Conversation persistée avec ses messages.

**Tombstone** — Marqueur qui masque un chunk de base sans le supprimer.

**TOTP** — Mot de passe à usage unique basé sur le temps, utilisé pour la 2FA.

## V

**Versionné** (corpus) — Détection d'entités comme `v2`, `2026`, etc. pour éviter de servir une version obsolète.

## W

**Webhook** — Notification HTTP envoyée après un événement.

**WAL** — Write-Ahead Logging, mode SQLite utilisé par les bases.
