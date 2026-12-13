"""P0 admin : defauts des flags et catalogue gratuit en lecture seule."""

from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

from routes.auth import _login_attempts, _sessions
from server import app

pytestmark = pytest.mark.no_premium_license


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


def test_developer_payload_exposes_effective_flags():
    client = _client()
    _csrf(client)
    body = client.get("/admin/developer").json()
    flags = body["feature_flags"]
    assert flags["streaming"] is True
    assert flags["rag"] is True
    assert flags["deepsearch"] is True
    assert flags["debug"] is False
    assert body["webhook_retries"] == 2


def test_catalog_visible_but_read_only_without_premium():
    client = _client()
    _csrf(client)
    catalog = client.get("/admin/plugins/catalog")
    assert catalog.status_code == 200
    assert catalog.json()["premium"] is False

    install = _post(
        client,
        "/admin/plugins/catalog/webhook/install",
        json={"config": {"base_url": "https://example.com/hook"}},
    )
    assert install.status_code == 402
