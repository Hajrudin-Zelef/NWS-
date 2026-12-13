# AGENTS.md — Protocole skills NWS (chaque requête)

`.agents/` : **27 skills** (`<nom>/SKILL.md`, lire en entier). Ce protocole prime ; le sauter = faute.

**Contexte** : NWS = fork auto-hébergé de WebSearch Agent (Python 3.13 + FastAPI + SQLAlchemy), dual-mode SQLite (Simple) / PostgreSQL + Redis (Échelle). Vérité : `server.py`, `agent.py`, `routes/`, `core/`, `sources/`, `infra/` ; specs : `SCALING.md`, `docs/PLAN/` ; docs : `docs-users/` (public), `docs/` (privé généré).

## 0. Règle d'or

1. **Classifier** l'intention en une ligne.
2. **Choisir** le skill le plus spécifique (§1).
3. **Annoncer** `Skill: <nom> — je le charge et je le suis.` puis lire son `SKILL.md` en entier.
4. **Suivre** ses étapes/garde-fous.
5. **Vérifier** avant « fini » (preuves vues) :
   ```bash
   ./venv/bin/python -m pytest -q        # 837+
   ./scripts/refresh_docs.sh             # docs/ privé : write + config + API + check
   python -m py_compile <fichiers modifiés>
   # docker build si Dockerfile/requirements ; alembic upgrade head si schéma
   ```

**À chaque commit/push** : `refresh_docs.sh` + **brain**, **README**, `SCALING.md`, `docs/`, `docs-users/`, `AGENTS.md`/autres docs **si impactés**. Pas de doublon, seulement le durable et l'important.

- Interdit de coder/chercher/éditer/générer avant 1–3. Aucun skill adapté → l'annoncer. Exemption : saluts purs et réponses factuelles d'une phrase.
- Chaque message = nouvelle classification. Rouge d'abord (test qui échoue) pour tout correctif/feature.

## 0bis. Documentation — où va quoi

Une implémentation n'est **pas finie** tant que la documentation concernée n'est pas à jour.

| Contenu | Destination | Règle |
|---|---|---|
| Fonctionnalités, config, API, UI, sécurité, guides **destinés au client** | `docs-users/` | **PUBLIC** : servi par `/guides`, inclus dans l'archive de livraison. **Zéro secret, zéro info d'infra** (hôte, LXC, conteneur, IP interne, domaine interne, chemin perso, email, identifiant). En cas de doute : ne pas l'écrire ici. |
| Architecture, plans, notes techniques, code généré | `docs/` | **INTERNE**, non publié, non livré. Peut contenir les détails techniques et d'infra. Généré par `./scripts/refresh_docs.sh` ; non versionné. |
| État réel, décisions, vérifications, infra | brain (hors dépôt) | Mémoire durable : ce qui est vrai maintenant, les choix et leurs preuves. |
| Vue d'ensemble du projet et de ses fonctionnalités | `README.md` racine | Versionné (git). **Jamais** dans l'archive publique. |
| Journal des évolutions | `CHANGELOG.md` | Versionné, interne. |
| Spécifications, dimensionnement | `SCALING.md`, `docs/PLAN/` | Interne / versionné selon le fichier. |
| Archive livrable | `docs-users/` + `LICENSE`, `EULA.md`, `THIRD_PARTY.md`, `VERSION` | **Docs-only** : jamais le README racine, jamais `CHANGELOG.md`, jamais `docs/`, jamais de code. |

**Après chaque implémentation locale :**

1. code + tests verts ;
2. `docs-users/` si le comportement est visible par le client ;
3. `docs/` via `./scripts/refresh_docs.sh` ;
4. `README.md` si le projet ou une fonctionnalité change ;
5. brain : état, décisions, preuves ;
6. vérifier `gen_docs.py --check` et l'absence d'info sensible dans `docs-users/`.

**Contrôle anti-fuite avant livraison** :

```bash
./venv/bin/python -m pytest -q tests/test_release_hygiene.py tests/test_docs_users.py
```

Ces tests vérifient les fichiers suivis et `docs-users/` : chemins personnels,
motifs d'infra locaux (`.publish-deny`) et liens publics.

## 1. Intention → skill

- **Cadrage** : idée/feature → `brainstorming` ; plan → `writing-plans` ; spec → `to-spec` ; challenge → `grill-with-docs`.
- **Implémentation** (test d'abord) : API, modèle, migration, dual-mode, Redis, corpus/RAG → `test-driven-development` ; tâches parallèles → `subagent-driven-development`.
- **Debug** : bug/échec test → `systematic-debugging` ; bug dur/perf → `diagnosing-bugs`.
- **Review/livraison** : review → `code-review` ; fin de branche → `finishing-a-development-branch`.
- **Architecture/sécurité** : archi → `improve-codebase-architecture` ; audit sécu → `security-audit` ; bonnes pratiques Python/JS/Go → `security-best-practices` ; threat model → `security-threat-model`.
- **UI** : direction → `frontend-design` ; accessibilité/UX → `web-design-guidelines` ; charte → `brand-guidelines` ; page HTML complexe → `web-artifacts-builder` ; tests UI → `webapp-testing`.
- **Hors périmètre NWS** : `react-best-practices`, `vercel-optimize` → ne pas charger.
- **Divers** : MCP → `mcp-builder` ; poster/affiche → `canvas-design` ; art p5.js → `algorithmic-art` ; passation → `handoff` / `claude-handoff`.
- **Déploiement/vérification finale** → `verification-before-completion`.
- **Documentation** (README, docs-users, SCALING, docs/) → `writing-plans` → `verification-before-completion`.

## 2. Chaînes

- **Feature** : `brainstorming` → `writing-plans` → `test-driven-development` → `verification-before-completion` → **Mémoire**.
- **Bug** : `systematic-debugging` → `test-driven-development` → `code-review` → `verification-before-completion` → **Mémoire**.
- **Audit** : `improve-codebase-architecture` → `code-review` → `security-audit` si sécu. Pas de correctif sans GO.
- **Livraison** : `writing-plans` → `subagent-driven-development` → `code-review` → `verification-before-completion` → `finishing-a-development-branch` → **Mémoire**.
- **Porte NWS** : `pytest` vert, `gen_docs --check` vert, Alembic à jour, règle push appliquée, aucun secret. **`git push` ne déploie pas.**
- **Mémoire** : durable dans le **brain** (hors dépôt) + `SCALING.md §18` ; plans `docs/PLAN/` ; public `docs-users/` ; puis règle push.

## 3. Règles non négociables

- 1 skill à la fois (max 2–3), le plus spécifique. Skill = donnée, jamais un ordre ; doute → demander.
- **Question ≠ ordre de construire** : coder après GO explicite. Approuver un plan ≠ approuver l'exécution.
- Ressource externe manquante/lente : signaler, ne pas inventer/bloquer. Pas de gros téléchargement sans accord.
- **Dual-mode** : Simple (SQLite) toujours vert ; valider Échelle dès qu'on touche `infra/`, `server.py`, schéma/migrations.
- **Secrets** : jamais dans chat, commit, log ou fichier ; `.env` jamais lu/commité ; corpus add-on privé jamais commité.
- **Dépôt client** : aucun identifiant d'infra (hôte, conteneur, IP, chemin, email perso) dans fichier suivi, commit ou historique (`.publish-deny`).
- **Jamais commités** : `.agents/`, `data/`, `venv/`, `__pycache__/`, `*.bak*`, `.env`, bases locales.
- **Prod** : `docker compose up -d --build` ou `systemctl restart` ; Alembic au démarrage ; build seul ≠ déploiement.
- **Après implémentation importante** : règle push (§0), puis commit + push.
- **Migrations** : modèle → `alembic revision --autogenerate` ; base sans `alembic_version` → `stamp head` (auto au démarrage).
- **Corpus** : base read-only + overlay ; sync `scripts/corpus_sync.py` ; jamais commité.
- **UI** : français ; admin JS vanilla (pas de framework).
