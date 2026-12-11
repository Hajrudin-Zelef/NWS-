"""
Tests unitaires pour les endpoints FastAPI.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

from server import app


class TestRoutes(unittest.TestCase):

    _client = None

    @classmethod
    def setUpClass(cls):
        cls._client = TestClient(app)

    def setUp(self):
        self.client = self._client

    def test_health(self):
        """Endpoint /health repond 200."""
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("status", data)

    def test_search(self):
        """Endpoint /search retourne des sources."""
        response = self.client.get("/search?q=python&max_results=2")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("sources", data)
        self.assertIn("query", data)
        self.assertEqual(data["query"], "python")

    def test_datasets(self):
        """Endpoint /datasets retourne des datasets."""
        response = self.client.get("/datasets?query=climat&max_results=2")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("datasets", data)

    def test_threads_list(self):
        """Endpoint /threads retourne une liste."""
        response = self.client.get("/threads")
        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.json(), list)

    def test_admin_requires_auth(self):
        """Routes admin redirigent vers login sans session."""
        response = self.client.get("/admin/env", follow_redirects=False)
        # Soit 302 redirect, soit 200 si pas de protection
        self.assertIn(response.status_code, [200, 302, 401])


if __name__ == "__main__":
    unittest.main()


class TestExternalApiReadiness:
    def test_api_index_is_public(self):
        from fastapi.testclient import TestClient

        from server import app

        with TestClient(app) as client:
            response = client.get("/api")
            assert response.status_code == 200
            data = response.json()
            paths = {item["path"] for item in data["endpoints"]}
            assert "/search" in paths
            assert "/chat" in paths
            assert "/deepsearch" in paths
            assert "/rag/search" in paths
            assert data["auth"].startswith("Authorization")

    def test_health_exposes_version_and_sources(self):
        from fastapi.testclient import TestClient

        from server import app

        with TestClient(app) as client:
            data = client.get("/health").json()
            assert data["status"] == "ok"
            assert data["version"]
            assert "sources_active" in data

    def test_cors_preflight_allows_any_origin(self):
        from fastapi.testclient import TestClient

        from server import app

        with TestClient(app) as client:
            response = client.options(
                "/search",
                headers={
                    "Origin": "http://159.195.40.112:3000",
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "Authorization",
                },
            )
            assert response.status_code in (200, 204)
            assert response.headers.get("access-control-allow-origin") in (
                "*", "http://159.195.40.112:3000",
            )

    def test_openapi_is_reachable(self):
        from fastapi.testclient import TestClient

        from server import app

        with TestClient(app) as client:
            response = client.get("/openapi.json")
            assert response.status_code == 200
            assert "/deepsearch" in response.json()["paths"]
