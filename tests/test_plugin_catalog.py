"""Catalogue de plug-ins : modules, catalogue, installation."""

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
    response = client.post("/admin/api/login", json=payload)
    return response.json().get("csrf_token", "")


def _post(client: TestClient, path: str, **kwargs):
    return client.post(path, headers={"X-CSRF-Token": _csrf(client)}, **kwargs)


def test_modules_and_catalog():
    client = _client()
    _csrf(client)  # login admin
    response = client.get("/admin/modules")
    assert response.status_code == 200
    body = response.json()
    assert "modules" in body
    assert "plugins" not in body

    response = client.get("/admin/plugins/catalog")
    assert response.status_code == 200
    ids = {item["id"] for item in response.json()["plugins"]}
    assert {"webhook", "mcp-local", "context7", "notion", "postgresql", "skill-resume"} <= ids
    assert len(ids) >= 46


def test_install_toggle_test_uninstall():
    client = _client()
    response = _post(
        client,
        "/admin/plugins/catalog/webhook/install",
        json={"config": {"base_url": "https://example.com/hook"}},
    )
    assert response.status_code == 200, response.text
    assert response.json()["installed"] is True
    assert response.json()["enabled"] is True

    response = _post(
        client, "/admin/plugins/catalog/webhook/toggle", json={"enabled": False}
    )
    assert response.status_code == 200
    assert response.json()["enabled"] is False

    response = _post(client, "/admin/plugins/catalog/webhook/test")
    assert response.status_code == 200
    assert response.json()["ok"] is True

    response = client.request(
        "DELETE",
        "/admin/plugins/catalog/webhook",
        headers={"X-CSRF-Token": _csrf(client)},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "uninstalled"


def test_enabled_skill_is_injected_in_prompt(monkeypatch):
    from core import prompts

    def fake_setting(section, key, default=None):
        if (section, key) == ("plugins", "installed"):
            return {"skill-resume": {"enabled": True}}
        return default

    monkeypatch.setattr(prompts, "_get_setting", fake_setting)
    text = prompts._get_system_prompt([])
    assert "SKILLS ACTIFS" in text
    assert "résumé" in text.lower()
