"""Phase 6 : Développeur, Données, Zone danger."""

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


def test_developer_payload_has_new_fields():
    client = _client()
    _csrf(client)
    body = client.get("/admin/developer").json()
    for key in ("webhook_events", "webhook_retries", "log_format", "log_redaction",
                "feature_flags", "cache", "system", "usage"):
        assert key in body


def test_data_overview_and_usage():
    client = _client()
    _csrf(client)
    overview = client.get("/admin/data/overview")
    assert overview.status_code == 200
    assert "sizes" in overview.json()
    usage = client.get("/admin/data/usage?days=7")
    assert usage.status_code == 200
    assert "calls" in usage.json()


def test_purge_dry_run():
    client = _client()
    response = _post(client, "/admin/data/purge", json={"days": 30, "dry_run": True})
    assert response.status_code == 200
    assert response.json()["dry_run"] is True


def test_danger_requires_typed_confirmation():
    client = _client()
    response = _post(client, "/admin/danger/purge-logs", json={})
    assert response.status_code == 400
    response = _post(client, "/admin/danger/purge-logs", json={"confirm": "oui"})
    assert response.status_code == 400


def test_cache_clear_endpoint():
    client = _client()
    response = _post(client, "/admin/developer/cache/clear")
    assert response.status_code == 200
    assert "agent_entries" in response.json()
