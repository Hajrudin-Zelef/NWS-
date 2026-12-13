"""P1 — Modeles : test reel, providers et budget."""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

import pytest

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


def test_models_payload_includes_budget():
    client = _client()
    _csrf(client)
    body = client.get("/admin/models").json()
    assert "budget" in body
    for key in ("month", "spent_usd", "cap_usd", "remaining_usd", "alert"):
        assert key in body["budget"]


def test_providers_endpoint_never_returns_key_values():
    client = _client()
    _csrf(client)
    response = client.get("/admin/models/providers")
    assert response.status_code == 200
    providers = response.json()["providers"]
    assert providers
    ids = {item["id"] for item in providers}
    assert {"openrouter", "groq", "cetas"} <= ids
    for item in providers:
        assert isinstance(item["configured"], bool)
        assert item["key_env"]
        assert "api_key" not in item
        assert "token" not in item


def test_model_test_requires_model():
    client = _client()
    response = _post(client, "/admin/models/test", json={})
    assert response.status_code == 400


def test_model_test_rejects_unknown_model(monkeypatch):
    client = _client()
    monkeypatch.setattr("core.model_catalog.find", lambda *args, **kwargs: None)
    response = _post(client, "/admin/models/test", json={"model": "inconnu-xyz"})
    assert response.status_code == 400


def test_model_test_success(monkeypatch):
    client = _client()
    meta = {
        "id": "modele-test",
        "provider": "groq",
        "input_price": 1.0,
        "output_price": 2.0,
        "tier": "eco",
    }
    monkeypatch.setattr("core.model_catalog.find", lambda *args, **kwargs: meta)

    fake_response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="OK"))],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=2),
    )

    async def fake_completion(_meta, _timeout):
        return fake_response

    monkeypatch.setattr("core.model_probe._run_completion", fake_completion)

    response = _post(client, "/admin/models/test", json={"model": "modele-test"})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["model"] == "modele-test"
    assert body["provider"] == "groq"
    assert body["prompt_tokens"] == 10
    assert body["completion_tokens"] == 2
    assert body["cost_usd"] == pytest.approx(0.000014)
    assert body["latency_ms"] >= 0


def test_model_test_reports_error_without_secret(monkeypatch):
    client = _client()
    meta = {"id": "modele-test", "provider": "groq", "tier": "eco"}
    monkeypatch.setattr("core.model_catalog.find", lambda *args, **kwargs: meta)

    async def failing(_meta, _timeout):
        raise RuntimeError("GROQ_API_KEY non definie")

    monkeypatch.setattr("core.model_probe._run_completion", failing)

    response = _post(client, "/admin/models/test", json={"model": "modele-test"})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert "GROQ_API_KEY" in body["message"]
    assert "sk-" not in body["message"]
