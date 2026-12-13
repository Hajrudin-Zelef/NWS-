"""Développeur enrichi : limits, migrations, vacuum, sampling."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

from routes.auth import _login_attempts, _sessions
from server import app


def _client() -> TestClient:
    _sessions.clear()
    _login_attempts.clear()
    return TestClient(app)


def _csrf(client: TestClient) -> str:
    import pyotp

    from routes.auth import ADMIN_TOTP_SECRET

    payload = {"username": "admin", "password": "admin123"}
    if ADMIN_TOTP_SECRET:
        payload["totp_code"] = pyotp.TOTP(ADMIN_TOTP_SECRET).now()
    return client.post("/admin/api/login", json=payload).json().get("csrf_token", "")


def _post(client: TestClient, path: str, **kwargs):
    return client.post(path, headers={"X-CSRF-Token": _csrf(client)}, **kwargs)


def test_developer_payload_has_limits_api_migrations():
    client = _client()
    _csrf(client)
    body = client.get("/admin/developer").json()
    for key in ("limits", "api", "migrations", "keys_summary", "log_sampling"):
        assert key in body
    assert "max_concurrent_llm" in body["limits"]
    assert "chat_curl" in body["api"]
    assert "pending" in body["migrations"]


def test_log_sampling_is_persisted():
    client = _client()
    response = _post(client, "/admin/developer", json={"log_sampling": 0})
    assert response.status_code == 200
    assert client.get("/admin/developer").json()["log_sampling"] == 0

    _post(client, "/admin/developer", json={"log_sampling": 100})
    assert client.get("/admin/developer").json()["log_sampling"] == 100


def test_migrations_and_vacuum_require_confirmation():
    client = _client()
    assert _post(
        client, "/admin/developer/migrations/apply", json={"confirm": "oui"}
    ).status_code == 400
    assert _post(
        client, "/admin/developer/vacuum", json={"confirm": "oui"}
    ).status_code == 400


def test_vacuum_sqlite():
    import clients

    created = clients.create_client("vacuum-test")
    client = _client()
    response = _post(client, "/admin/developer/vacuum", json={"confirm": "VACUUM"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["after_bytes"] >= 0
    clients.delete_client(created["id"])


def test_playground_health():
    client = _client()
    response = _post(client, "/admin/developer/playground", json={"path": "/health"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["status"] == 200
    assert "status" in body["body"]


def test_playground_rejects_unknown_path():
    client = _client()
    response = _post(client, "/admin/developer/playground", json={"path": "/admin/danger/reset"})
    assert response.status_code == 400


def test_playground_search_requires_query():
    client = _client()
    response = _post(client, "/admin/developer/playground", json={"path": "/search"})
    assert response.status_code == 400


def test_recent_requests_endpoint():
    client = _client()
    _csrf(client)
    response = client.get("/admin/developer/requests?limit=5")
    assert response.status_code == 200
    assert isinstance(response.json().get("requests"), list)
