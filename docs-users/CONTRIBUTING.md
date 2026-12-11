# CONTRIBUTING — Contribuer au projet

> Voir aussi : [TESTING](./TESTING.md), [ARCHITECTURE](./ARCHITECTURE.md), [CONFIGURATION](./CONFIGURATION.md)

---

## 1. Langue et style

- Documentation, messages et interface en **français**.
- Commits avec préfixe conventionnel : `feat(...)`, `fix(...)`, `docs(...)`, `chore(...)`, `test(...)`.
- Pas de commentaire évident dans le code ; commenter uniquement une décision non triviale.
- Suivre les conventions existantes plutôt que d'introduire un nouveau style.

---

## 2. Avant de coder

1. Lire le document de domaine concerné.
2. Vérifier les contrats existants (API, RAG, sources, confidentialité).
3. Écrire le test avant le code.
4. Vérifier que le test échoue.
5. Implémenter le minimum.
6. Vérifier que le test passe.
7. Lancer la suite complète.

---

## 3. Fichiers et sauvegardes

- Les sauvegardes locales utilisent `fichier.bak-<motif>`.
- Les `.bak-*` sont ignorés par git, par la génération de docs et exclus de l'image.
- Ne pas versionner `.env`, `data/`, les bases, les logs ni les secrets.
- Ne jamais committer une clé, un token ou un mot de passe, même dans un exemple.
- Les secrets de documentation doivent être des placeholders évidents.

---

## 4. Documentation

- `docs/` est généré : ne pas éditer à la main.
- `docs-users/` est manuel et public : maintenir la précision et l'absence de secret.
- Toute modification de code impose :

```bash
./venv/bin/python scripts/gen_docs.py --write
./venv/bin/python scripts/gen_api_docs.py
./venv/bin/python scripts/gen_config_docs.py
```

- Un nouveau document public doit être ajouté à `docs-users/README.md` et au module de documentation.
- Ne pas dupliquer une information entre deux documents : créer un lien.

---

## 5. Tests

```bash
./venv/bin/python -m pytest -q -p no:cacheprovider
```

- Utiliser pytest, pas `unittest discover`.
- Isoler les bases, corpus, logs, secrets et budgets dans `conftest.py`.
- Ne pas dépendre d'un appel réseau réel.
- Ajouter un test pour chaque correction de bug.

---

## 6. Revue

Une revue vérifie deux axes :

1. **Standards** : conventions du dépôt, style, sécurité, tests.
2. **Spécification** : le changement correspond au besoin documenté.

Points d'attention :

- secrets et données personnelles ;
- chemins absolus ou internes ;
- compatibilité des endpoints ;
- rétention et confidentialité ;
- documentation générée à jour ;
- absence d'`except` muet ou de `print`.

---

## 7. Commit

```bash
git status
git diff
git add <fichiers>
git commit -m "feat(corpus): ajouter la restauration d'un chunk"
```

- Un commit par lot cohérent.
- Ne pas committer `data/`, `venv/`, `*.bak-*`.
- Vérifier le diff avant de pousser.
- Ne pas pousser de jeton dans l'URL du remote.

---

## 8. Sécurité

- Ne pas affaiblir une validation pour faire passer un test.
- Ne pas désactiver la rédaction des logs.
- Ne pas exposer de endpoint admin sans session.
- Ne pas ajouter de secret dans le frontend.
- Signaler toute vulnérabilité de manière privée.

---

## 9. Livraison

1. Tests verts.
2. Documentation régénérée.
3. Vérification manuelle des endpoints modifiés.
4. `git status` propre.
5. Commit clair.
6. Push selon la procédure du dépôt.
