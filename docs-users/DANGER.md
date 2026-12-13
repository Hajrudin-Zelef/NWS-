# DANGER — Zone danger

> Voir aussi : [DATA](./DATA.md), [SECURITY](./SECURITY.md), [PRIVACY](./PRIVACY.md), [DEPLOYMENT](./DEPLOYMENT.md)

---

## 1. Avertissement

La **Zone danger** regroupe des actions **irréversibles** sur les données, les
apps et la sécurité du compte. Chaque action destructive demande la saisie
exacte de `SUPPRIMER` et un clic de confirmation.

> Une question n'est pas une confirmation. Lire chaque description avant
> d'agir.

Chaque action destructive crée **une sauvegarde automatique** avant exécution
et écrit une ligne dans le **journal d'audit**. L'interface impose un **délai de
grâce de 3 secondes** (recharger la page annule l'action).

Accès : **Paramètres → Zone danger**. Les actions sont aussi disponibles via
les endpoints `/admin/danger/*` (session admin + CSRF + confirmation).

---

## 2. Actions

| Action | Effet | Réversible |
|---|---|---|
| Déconnecter tous les appareils | Ferme toutes les sessions sauf la session courante | — |
| Réinitialiser les préférences | Remet les réglages à leur valeur par défaut | Non |
| Supprimer toutes les conversations | Efface threads et messages | Non |
| Purger les journaux | Efface `client_logs` et les fichiers de logs | Non |
| Réinitialiser l'usage | Remet compteurs, métriques et coûts à zéro | Non |
| Supprimer toutes les apps | Supprime les clients API et leurs logs | Non |
| Régénérer toutes les clés API | Les anciennes clés cessent immédiatement de fonctionner | Non |
| Désactiver la 2FA | Retire la double authentification du compte admin | À réactiver ensuite |
| Vider l'overlay corpus | Supprime les ajouts et surcharges locales du corpus | Non |
| Réinitialisation usine | Conversations, clients, logs et usage ; licence, clés et sécurité conservées | Non |
| Vacuum SQLite | Compacte la base (mode Simple) | Non |
| Reset schéma | Recrée les tables (nécessite `ALLOW_DB_RESET=1`, confirmation `RESET`) | Non |

---

## 3. Avant d'agir

1. **Sauvegarder** : **Paramètres → Données → Créer une sauvegarde**.
2. Vérifier que la sauvegarde est listée et lisible.
3. Prévenir les utilisateurs des apps concernées.
4. Pour une rotation de clés : prévoir la mise à jour des intégrations.
5. Pour la 2FA : vérifier l'accès à l'application d'authentification.
6. Pour désactiver la 2FA, saisir le **code de récupération**
   `ADMIN_RECOVERY_CODE` : sans cette variable, l'action est refusée.

La réinitialisation usine **ne supprime pas** la licence, les clés API LLM ni
les réglages de sécurité. Elle ne remplace pas une sauvegarde.

Le **journal d'audit** de la zone danger est visible dans **Paramètres → Zone
danger** (`GET /admin/danger/audit`) et conserve les 50 dernières actions.

---

## 4. Endpoints

Tous les appels exigent une session admin valide et le jeton CSRF.

| Méthode | Endpoint | Confirmation |
|---|---|---|
| `POST` | `/admin/danger/disconnect-all` | Non |
| `POST` | `/admin/danger/reset` | Non |
| `POST` | `/admin/danger/purge-logs` | `SUPPRIMER` |
| `POST` | `/admin/danger/reset-usage` | `SUPPRIMER` |
| `POST` | `/admin/danger/delete-clients` | `SUPPRIMER` |
| `POST` | `/admin/danger/rotate-keys` | `SUPPRIMER` |
| `POST` | `/admin/danger/reset-2fa` | `SUPPRIMER` |
| `POST` | `/admin/danger/factory-reset` | `SUPPRIMER` |
| `POST` | `/admin/danger/wipe-corpus-overlay` | `SUPPRIMER` |
| `GET` | `/admin/danger/audit` | — |
| `POST` | `/admin/danger/vacuum` | `VACUUM` |
| `POST` | `/admin/danger/reset-db` | `RESET` + `ALLOW_DB_RESET=1` |

---

## 5. Après une action

- Vérifier `/health` et la page **Données**.
- Tester une connexion API avec une clé valide si des clés ont été régénérées.
- Réactiver la 2FA si elle a été désactivée.
- Consulter les logs et l'activité pour détecter une anomalie.
