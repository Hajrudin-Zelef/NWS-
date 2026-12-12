"""Tests de la gestion des cles API depuis l'admin (magasin unique)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import secrets
from routes import admin as admin_module
from routes.admin import router


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    store = tmp_path / "settings.json"
    store.write_text(json.dumps({"api_keys": {}}), encoding="utf-8")
    monkeypatch.setattr(secrets, "_SETTINGS_PATH", store)
    monkeypatch.setattr(secrets, "_cache", {})
    monkeypatch.setattr(secrets, "_cache_mtime", 0.0)
    monkeypatch.setattr(admin_module, "ENV_FILE", tmp_path / ".env")
    for name in secrets.KNOWN_KEYS:
        monkeypatch.delenv(name, raising=False)
    app = FastAPI()
    app.include_router(router)
    return TestClient(app), store, tmp_path / ".env"


def test_api_key_goes_to_secret_store_not_dotenv(client):
    http, store, env_file = client
    response = http.post("/admin/env", json={"EXA_API_KEY": "exa-secret-value"})
    assert response.status_code == 200
    assert response.json()["saved"] == ["EXA_API_KEY"]
    assert json.loads(store.read_text())["api_keys"]["EXA_API_KEY"] == "exa-secret-value"
    assert not env_file.exists() or "EXA_API_KEY" not in env_file.read_text()
    assert secrets.get_secret("EXA_API_KEY") == "exa-secret-value"


def test_masked_placeholder_is_not_saved(client):
    http, store, _env_file = client
    response = http.post("/admin/env", json={"EXA_API_KEY": "gsk_***"})
    assert response.status_code == 200
    assert secrets.get_secret("EXA_API_KEY") == ""
    assert "EXA_API_KEY" not in json.loads(store.read_text()).get("api_keys", {})


def test_infra_variable_goes_to_dotenv(client):
    http, store, env_file = client
    http.post("/admin/env", json={"SEARXNG_URL": "http://searx.local"})
    assert "SEARXNG_URL=http://searx.local" in env_file.read_text()
    assert "SEARXNG_URL" not in json.loads(store.read_text())["api_keys"]


def test_env_listing_masks_secrets(client):
    http, store, _ = client
    http.post("/admin/env", json={"EXA_API_KEY": "exa-secret-value"})
    listing = http.get("/admin/env").json()
    assert listing["EXA_API_KEY"] == "exa-***"


def test_reveal_allows_managed_keys_and_blocks_admin_secrets(client, monkeypatch: pytest.MonkeyPatch):
    http, store, _ = client
    http.post("/admin/env", json={"EXA_API_KEY": "exa-secret-value"})

    class FakeAuth:
        @staticmethod
        def require_admin_session(request):
            return "token"

    monkeypatch.setattr(admin_module, "auth_mod", FakeAuth)
    assert http.get("/admin/env/EXA_API_KEY/reveal").json()["value"] == "exa-secret-value"
    for forbidden in ("ADMIN_TOTP_SECRET", "ADMIN_PASSWORD_HASH", "JWT_SECRET"):
        assert http.get(f"/admin/env/{forbidden}/reveal").status_code == 403


def test_api_keys_endpoint_uses_store(client):
    http, store, _ = client
    response = http.post("/admin/api-keys", json={"TAVILY_API_KEY": "tvly-x"})
    assert response.status_code == 200
    assert json.loads(store.read_text())["api_keys"]["TAVILY_API_KEY"] == "tvly-x"
