# TESTING — Suite de tests et garanties

> Voir aussi : [CONTRIBUTING](./CONTRIBUTING.md), [ARCHITECTURE](./ARCHITECTURE.md), [TROUBLESHOOT](./TROUBLESHOOT.md)

---

## 1. Commander la suite

```bash
./venv/bin/python -m pytest -q -p no:cacheprovider
```

La suite contient environ **70 fichiers** et **669 tests**. Les tests réseau sont mockés : aucun accès Internet n'est requis.

---

## 2. Isolation

`tests/conftest.py` isole les sources de vérité runtime :

- bases SQLite temporaires (`THREADS_DB_PATH`, `API_CALLS_DB`) ;
- index et overlay corpus temporaires ;
- répertoire de logs temporaire ;
- secrets vidés ;
- budget remis à zéro ;
- circuits, santé et pool de modèles réinitialisés ;
- `settings.json` vidé avant chaque test.

Toute nouvelle source de vérité runtime doit être ajoutée à cette isolation, sinon un test peut polluer un autre ou les données locales.

---

## 3. Carte des tests

| Domaine | Fichiers | Ce qui est protégé |
|---|---:|---|
| Corpus / RAG | 13 | Index, overlay, tombstones, dedup, export, sync, routes |
| Sources / routage | 12 | Registre, groupes, rotation, santé, adaptateurs, budget |
| Journal / observabilité | 6 | `api_calls`, spans, logs, rédaction, alertes, UI |
| Auth / sécurité / plans | 13 | OAuth, clés, CSRF, scopes, TOTP, SSRF, rate limit |
| Config / docs | 6 | Settings, génération et qualité des docs |
| API / agent / LLM | 16 | Routes, chat, streaming, modèles, parser, mémoire |
| Cache / garde-fous | 3 | Cache, absence de `print`, absence d'`except` muet |

---

## 4. Tests de garde

| Test | Règle |
|---|---|
| `test_no_silent_errors.py` | Aucun `except` sans log ni `raise`, sauf `# silent-ok:` |
| `test_no_prints.py` | Aucun `print()` hors `__main__`, scripts et tests |
| `test_docs_coverage.py` | Les générateurs de docs sont à jour |
| `test_docs_quality.py` | Chaque doc générée a ses sections non vides, sans TODO |
| `test_observability_ui.py` | Contrat DOM/JS de l'onglet Observabilité |
| `test_docs.py` | Règles d'exposition de `/docs` et `/openapi.json` |
| `test_settings_contract.py` | Schéma et contrats des réglages |
| `test_rag_contract.py` | Contrat de l'API RAG |

---

## 5. Documentation générée

Après tout changement de code :

```bash
./venv/bin/python scripts/gen_docs.py --write
./venv/bin/python scripts/gen_api_docs.py
./venv/bin/python scripts/gen_config_docs.py
```

Ne jamais éditer un fichier de `docs/` à la main. Modifier le générateur ou le code source.

---

## 6. CI

Deux workflows existent :

- `tests.yml` : lint, tests, `gitleaks` ;
- `deploy.yml` : tests puis déploiement SSH.

Limites actuelles à connaître :

- `tests.yml` utilise `unittest discover`, qui ne collecte pas `conftest.py` ni la majorité des tests pytest ;
- `deploy.yml` exécute pytest mais avec `continue-on-error`, donc un échec ne bloque pas le déploiement.

En local, toujours utiliser **pytest**. C'est la seule commande qui applique l'isolation et les garde-fous.

---

## 7. Ajouter un test

1. Choisir le fichier de domaine existant.
2. Isoler toute nouvelle source de vérité dans `conftest.py`.
3. Écrire le test avant le correctif.
4. Vérifier qu'il échoue.
5. Implémenter.
6. Vérifier qu'il passe.
7. Lancer la suite complète.
8. Régénérer la documentation.

---

## 8. Vérification avant livraison

```bash
./venv/bin/python -m pytest -q -p no:cacheprovider
./venv/bin/python scripts/gen_docs.py --check
./venv/bin/python scripts/gen_config_docs.py --check
```

Attendre une sortie sans échec avant de considérer le travail terminé.
