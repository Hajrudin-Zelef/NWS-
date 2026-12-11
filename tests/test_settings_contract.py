"""
Contrat du module Parametres.

Couvre les bugs constates le 2026-11-20 : CSRF a usage unique, fuite des cles
via GET /admin/settings, ecrasement de section, reset destructeur, reglages
morts (nom/langue/date), et mod?le de chat non configurable.
"""

import asyncio
import json

import pytest

import core.prompts as prompts
from core import settings as settings_mod


class FakeRequest:
    def __init__(self, payload):
        self._payload = payload

    async def json(self):
        return self._payload


@pytest.fixture
def settings_file(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings_mod, "_SETTINGS_FILE", str(path))
    monkeypatch.setattr(settings_mod, "_settings_cache", {})
    monkeypatch.setattr(settings_mod, "_settings_mtime", 0)
    monkeypatch.setattr(settings_mod, "_settings_last_check", 0.0)
    return path


def _write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    settings_mod._settings_last_check = 0.0


# ---------------------------------------------------------------------------
# CSRF
# ---------------------------------------------------------------------------

def test_csrf_token_is_stable_and_reusable():
    from routes.auth import generate_csrf_token, validate_csrf_token

    token = generate_csrf_token("session-a")
    assert token == generate_csrf_token("session-a")
    assert validate_csrf_token("session-a", token) is True
    assert validate_csrf_token("session-a", token) is True  # multi-usage
    assert validate_csrf_token("session-b", token) is False
    assert validate_csrf_token("session-a", "faux") is False


# ---------------------------------------------------------------------------
# GET /admin/settings : jamais de secrets
# ---------------------------------------------------------------------------

def test_get_settings_strips_api_keys(settings_file):
    from routes.admin import get_settings

    _write(settings_file, {"api_keys": {"OPENCODE_API_KEY": "oc_sk_secret"}, "ai": {}})
    payload = asyncio.run(get_settings())
    assert "api_keys" not in payload
    assert "oc_sk_secret" not in json.dumps(payload)


# ---------------------------------------------------------------------------
# POST /admin/settings : fusion par cle + validation
# ---------------------------------------------------------------------------

def test_partial_update_keeps_sibling_keys(settings_file):
    from routes.admin import update_settings

    _write(settings_file, {"ai": {"response_style": "detailed", "name": "LEO"}})
    asyncio.run(update_settings(FakeRequest({"ai": {"name": "Neva"}})))
    saved = json.loads(settings_file.read_text())
    assert saved["ai"]["name"] == "Neva"
    assert saved["ai"]["response_style"] == "detailed"


def test_unknown_section_and_key_are_ignored(settings_file):
    from routes.admin import update_settings

    _write(settings_file, {})
    asyncio.run(
        update_settings(
            FakeRequest({"inconnu": {"x": 1}, "ai": {"pwn": "x", "name": "ok"}})
        )
    )
    saved = json.loads(settings_file.read_text())
    assert "inconnu" not in saved
    assert saved["ai"] == {"name": "ok"}


def test_invalid_value_is_rejected(settings_file):
    from fastapi import HTTPException
    from routes.admin import update_settings

    _write(settings_file, {"general": {"language": "fr"}})
    with pytest.raises(HTTPException):
        asyncio.run(
            update_settings(FakeRequest({"general": {"language": "klingon"}}))
        )
    assert json.loads(settings_file.read_text())["general"]["language"] == "fr"


def test_numbers_are_clamped(settings_file):
    from routes.admin import update_settings

    _write(settings_file, {})
    asyncio.run(
        update_settings(
            FakeRequest(
                {"models": {"max_tokens_tool_selection": 99_999}}
            )
        )
    )
    saved = json.loads(settings_file.read_text())
    assert saved["models"]["max_tokens_tool_selection"] == 8000


def test_webhook_url_is_checked_before_write(settings_file):
    from fastapi import HTTPException
    from routes.admin import update_settings

    _write(settings_file, {"developer": {"webhooks_enabled": False}})
    with pytest.raises(HTTPException):
        asyncio.run(
            update_settings(
                FakeRequest({"developer": {"webhook_url": "http://127.0.0.1/hook"}})
            )
        )


# ---------------------------------------------------------------------------
# Reset : ne detruit jamais les secrets
# ---------------------------------------------------------------------------

def test_reset_preserves_api_keys(tmp_path, monkeypatch):
    import routes.admin as admin_mod

    monkeypatch.setattr(admin_mod, "BASE_DIR", tmp_path)
    (tmp_path / "data").mkdir()
    data_file = tmp_path / "data" / "settings.json"
    data_file.write_text(
        json.dumps(
            {
                "api_keys": {"OPENCODE_API_KEY": "oc_sk_x"},
                "security": {"two_factor_enabled": True},
                "ai": {"name": "LEO"},
            }
        )
    )
    monkeypatch.setattr(settings_mod, "_SETTINGS_FILE", str(data_file))
    monkeypatch.setattr(settings_mod, "_settings_cache", {})
    monkeypatch.setattr(settings_mod, "_settings_mtime", 0)
    monkeypatch.setattr(settings_mod, "_settings_last_check", 0.0)

    asyncio.run(admin_mod.reset_settings())
    saved = json.loads(data_file.read_text())
    assert saved["api_keys"]["OPENCODE_API_KEY"] == "oc_sk_x"
    assert saved["security"]["two_factor_enabled"] is True
    assert "ai" not in saved


# ---------------------------------------------------------------------------
# Sources : une seule verite, env + settings
# ---------------------------------------------------------------------------

def test_disabled_sources_merges_env_and_settings(settings_file, monkeypatch):
    from sources.router import _disabled_source_names

    _write(settings_file, {"plugins": {"disabled_sources": ["news"]}})
    monkeypatch.setenv("DISABLED_SOURCES", "wikipedia")
    assert _disabled_source_names() == {"wikipedia", "news"}


# ---------------------------------------------------------------------------
# Prompt : nom, langue, date, outils coupes
# ---------------------------------------------------------------------------

def test_prompt_injects_user_context(monkeypatch):
    values = {
        ("general", "displayname"): "Sam",
        ("general", "fullname"): "Sam Doe",
        ("general", "language"): "en",
        ("general", "timezone"): "Europe/Paris",
        ("ai", "name"): "Neva",
        ("plugins", "disabled_sources"): ["news"],
        ("agent", "system_prompt"): "",
        ("plugins", "enabled_modules"): [],
    }
    monkeypatch.setattr(
        prompts, "_get_setting", lambda s, k, d=None: values.get((s, k), d)
    )
    monkeypatch.delenv("DISABLED_SOURCES", raising=False)

    text = prompts._get_system_prompt()
    assert "Ton nom est Neva." in text
    assert "Tu parles a Sam (Sam Doe)." in text
    assert "always answer in English" in text
    assert "Date du jour :" in text
    assert "OUTILS DESACTIVES" in text
    assert "news" in text


def test_prompt_uses_agent_section_and_modules(monkeypatch):
    values = {
        ("agent", "system_prompt"): "PROMPT CUSTOM",
        ("plugins", "enabled_modules"): ["engineering"],
        ("general", "language"): "fr",
    }
    monkeypatch.setattr(
        prompts, "_get_setting", lambda s, k, d=None: values.get((s, k), d)
    )
    monkeypatch.delenv("DISABLED_SOURCES", raising=False)

    text = prompts._get_system_prompt()
    assert text.startswith("PROMPT CUSTOM")
    assert "MODULES ACTIFS" in text


# ---------------------------------------------------------------------------
# Acces : production ferme l'anonyme, la session admin reste acceptee
# ---------------------------------------------------------------------------

def test_chat_requires_auth_in_production(monkeypatch):
    from fastapi.testclient import TestClient

    import routes.api as api_mod
    import server

    monkeypatch.setattr(api_mod, "ENVIRONMENT", "production")
    monkeypatch.setattr(api_mod, "PUBLIC_API_ANONYMOUS", False)

    client = TestClient(server.app, raise_server_exceptions=False)
    response = client.post("/chat", json={"message": "bonjour"})
    assert response.status_code == 401
