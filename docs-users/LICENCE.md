# Licence

WebSearch Agent est un **logiciel propriétaire**. Il est fourni avec un droit
d'utilisation non exclusif et non transférable, limité au périmètre et à la durée
de la licence accordée au client.

## Documents de référence

- `LICENSE` — texte de licence (racine du dépôt).
- `EULA.md` — contrat de licence utilisateur final (racine du dépôt).
- `THIRD_PARTY.md` — composants tiers et leurs licences (racine du dépôt).
- `CHANGELOG.md` — évolutions et versions (racine du dépôt).

## Restrictions

Sont interdits sans autorisation écrite préalable :

- la redistribution, la revente ou la mise à disposition du logiciel à un tiers ;
- la publication du code source ou d'une version modifiée ;
- le retrait des mentions de copyright et de licence.

## Modules premium

Certaines fonctions (`/rag`, `/deepsearch`) et le **corpus fourni** sont des
modules **premium** soumis à une licence d'instance distincte. Leur activation
exige une clé `nws-prem-…` valide. Toute activation sans licence, tout
contournement du contrôle de licence, toute copie ou redistribution de
l'artefact premium (module ou corpus) est interdit.

## Composants tiers

Le logiciel s'appuie sur des paquets open source. Leurs licences restent la
propriété de leurs auteurs et sont listées dans `THIRD_PARTY.md`, généré par
`scripts/licenses.py`. Aucune dépendance AGPL ou GPL-only n'est utilisée ; les
composants MPL (certifi, tqdm, tld) sont compatibles avec une distribution
propriétaire moyennant conservation des notices.

## Services externes

Les fournisseurs LLM, moteurs de recherche et SearXNG sont contractés
directement par le client. Leurs conditions et coûts ne relèvent pas de la
licence du logiciel.
