"""Endpoint de diagnostic admin : version, schéma, disque, dernière sauvegarde."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes import guards
from routes.admin import router


def _client(monkeypatch, admin: bool) -> TestClient:
    monkeypatch.setattr(guards, "is_admin_request", lambda request: admin)
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_diagnostic_requires_admin(monkeypatch):
    assert _client(monkeypatch, False).get("/admin/api/diagnostic").status_code == 401


def test_diagnostic_returns_version_schema_and_disk(monkeypatch):
    body = _client(monkeypatch, True).get("/admin/api/diagnostic").json()

    assert body["version"]
    assert "commit" in body
    assert set(body["schema"]) >= {"applied", "pending"}
    assert body["disk"]["total_mb"] > 0
    assert body["docs"] == "/guides"
