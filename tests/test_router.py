"""
Tests unitaires pour sources/router.py.

Contrat : 1 outil par requete, groupe + tirage.
"""

import os
import sys
import unittest

# Ajouter le répertoire parent au path pour importer les sources
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sources import SOURCES
from sources.registry import REGISTRY
from sources.router import route_query


class TestRouterQueries(unittest.TestCase):
    """Tests des requetes de demonstration (contrat : 1 outil, groupe)."""

    def check(self, query, level=None, group=None):
        r = route_query(query)
        self.assertEqual(len(r["tools"]), 1, "1 seul outil attendu pour %r" % query)
        self.assertIn(r["tools"][0], REGISTRY, "outil inconnu route: %s" % r["tools"][0])
        if level is not None:
            self.assertEqual(r["level"], level, query)
        if group is not None:
            self.assertEqual(r["group"], group, query)
        return r

    def test_python(self):
        self.check("python", level=1, group="gratuit")

    def test_w3c_definition(self):
        self.check("qu'est-ce que le W3C", level=1, group="autre")

    def test_comparaison_react_vue(self):
        r = self.check("comparaison entre React et Vue.js pour un projet SPA")
        self.assertGreater(r["complexity_score"], 25)

    def test_meilleur_framework_ai(self):
        self.check("quel est le meilleur framework AI en 2026 et pourquoi", level=3, group="gratuit")

    def test_github_langchain(self):
        self.check("github langchain", level=1, group="gratuit")

    def test_actualites_ia(self):
        self.check("actualites IA", level=1, group="autre")

    def test_dataset_climat(self):
        r = self.check("dataset climat", level=1, group="data")
        self.assertEqual(r["tools"], ["datasets_search"])

    def test_sql_vs_nosql(self):
        self.check("difference entre SQL et NoSQL", level=2, group="gratuit")

    def test_installer_docker(self):
        self.check("comment installer Docker sur Ubuntu", level=3, group="gratuit")

    def test_histoire_philosophie(self):
        self.check("histoire de la philosophie grecque", level=2, group="gratuit")

    def test_securite_apis(self):
        self.check("recherche sur la securite des APIs REST", level=2, group="gratuit")

    def test_bonjour(self):
        r = self.check("bonjour", level=1, group="gratuit")
        self.assertEqual(r["complexity_score"], 0)


class TestSingleToolRouting(unittest.TestCase):
    """Un seul outil par requete, groupe attendu."""

    def test_python_un_seul_outil_groupe_gratuit(self):
        r = route_query("python")
        self.assertEqual(len(r["tools"]), 1)
        self.assertEqual(r["group"], "gratuit")

    def test_dataset_groupe_data(self):
        self.assertEqual(route_query("dataset climat")["group"], "data")

    def test_actualites_groupe_autre(self):
        self.assertEqual(route_query("actualites IA")["group"], "autre")

    def test_news_canonique_si_utilisable(self):
        r = route_query("actualites IA")
        self.assertEqual(r["tools"], ["news_search"])

    def test_definition_canonique_si_utilisable(self):
        r = route_query("qu'est-ce que le W3C")
        self.assertEqual(r["tools"], ["wikipedia_search"])

    def test_pick_differe_ne_tire_pas(self):
        r = route_query("python", pick_tool=False)
        self.assertEqual(r["tools"], [])
        self.assertEqual(r["group"], "gratuit")


class TestTemporalFreshness(unittest.TestCase):
    """Requetes temporelles : routees comme les autres (pas de boost)."""

    def test_route_temporal_prioritizes_fresh(self):
        """Une requete temporelle est routee comme les autres : 1 outil valide."""
        r = route_query("qui a gagner la coupe du monde 2026")
        self.assertEqual(len(r["tools"]), 1)
        self.assertIn(r["tools"][0], REGISTRY)

    def test_route_non_temporal_unchanged(self):
        """Une requete non-temporelle est routee sans erreur, outils valides."""
        r_normal = route_query("histoire de la philosophie grecque")
        self.assertEqual(len(r_normal["tools"]), 1)
        self.assertIn(r_normal["tools"][0], REGISTRY)

if __name__ == "__main__":
    unittest.main()
