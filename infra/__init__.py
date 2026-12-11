"""NWS infrastructure layer.

Ce package regroupe les adaptateurs d'infrastructure (mode de déploiement,
base de données, Redis, état partagé, verrous de leader). Le code métier
(routes, agent) ne dépend que des interfaces exposées ici, jamais d'un
fournisseur concret.

Aucun import lourd n'est fait à la racine : les dépendances (SQLAlchemy,
Redis) sont importées paresseusement par les modules concernés.
"""
