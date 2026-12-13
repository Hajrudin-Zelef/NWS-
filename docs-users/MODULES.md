# MODULES — Modules métier

> Voir aussi : [PLUG-INS](./PLUGINS.md), [AGENT](./AGENT.md), [CONFIGURATION](./CONFIGURATION.md)

---

## 1. Principe

Un **module métier** ajoute des consignes spécialisées au prompt système de
l'agent. Il n'installe aucun connecteur et n'exécute aucun code : il oriente
le ton, les méthodes et les recherches de l'agent vers un domaine.

Les modules sont disponibles dans **Paramètres → Modules** (Premium).

---

## 2. Modules disponibles

| Module | Usage principal |
|---|---|
| Productivity | Tâches, planification, priorisation, mémoire de contexte |
| Design | Critiques, systèmes de design, UX, accessibilité |
| Marketing | Contenu, campagnes, performance, veille concurrentielle |
| Engineering | Standups, revue de code, architecture, incidents, documentation |
| Data | SQL, exploration, insights, visualisations |
| Finance | Analyse financière, budgets, reporting |
| Product management | Priorisation, specs, roadmap, retours utilisateurs |
| PDF viewer | Lecture et synthèse de documents PDF |
| Sales | Prospection, comptes, argumentaires, suivi |
| Operations | Processus, runbooks, coordination, qualité |
| Legal | Analyse de contrats, conformité, synthèse juridique |
| Enterprise search | Recherche interne, politiques, bases documentaires |
| Small business | Administration, clients, facturation, organisation |
| Human resources | Recrutement, entretien, politiques RH |
| Customer support | Réponses, escalade, base de connaissances |
| Bio research | Littérature scientifique, protocoles, synthèse |

---

## 3. Activer un module

1. Ouvrir **Paramètres → Modules**.
2. Activer le module souhaité.
3. Enregistrer : l'effet est immédiat sur les tours suivants.

Un module désactivé retire ses consignes du prompt. Les modules actifs sont
listés dans la section `MODULES ACTIFS` du prompt système.

---

## 4. Interaction avec les autres intégrations

| Élément | Effet |
|---|---|
| Module | Ajoute des consignes au prompt |
| Skill | Ajoute un prompt spécialisé sur un tour |
| Connecteur / MCP | Donne des outils à l'agent |
| Source de recherche | Fournit des résultats web |

Un module ne donne **aucun** accès à un service externe : pour cela, installer
un connecteur ou un serveur MCP dans [PLUG-INS](./PLUGINS.md).

---

## 5. Endpoints

| Méthode | Endpoint | Usage |
|---|---|---|
| `GET` | `/admin/modules` | Liste et état des modules |
| `POST` | `/admin/modules/{name}/toggle` | Activer / désactiver |

Les alias historiques `/admin/plugins` et `/admin/plugins/{name}/toggle`
restent acceptés.

---

## 6. Limites

- Les modules sont **Premium**.
- Aucun module n'exécute de code.
- Les consignes ne remplacent pas les garde-fous de sécurité.
- Un module très spécialisé peut réduire la polyvalence de l'agent : n'activer
  que ceux qui correspondent à l'usage réel.
