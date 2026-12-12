"""Tests du resolveur unique de secrets (env prioritaire, puis settings.json)."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from core import secrets


@pytest.fixture()
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"api_keys": {"EXA_API_KEY": "exa-from-settings"}}), encoding="utf-8")
    monkeypatch.setattr(secrets, "_SETTINGS_PATH", path)
    monkeypatch.setattr(secrets, "_cache", {})
    monkeypatch.setattr(secrets, "_cache_mtime", 0.0)
    for name in secrets.KNOWN_KEYS:
        monkeypatch.delenv(name, raising=False)
    return path


def test_env_has_priority_over_settings(store, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("EXA_API_KEY", "exa-from-env")
    assert secrets.get_secret("EXA_API_KEY") == "exa-from-env"


def test_settings_used_when_env_absent(store):
    assert secrets.get_secret("EXA_API_KEY") == "exa-from-settings"
    assert secrets.has_secret("EXA_API_KEY") is True


def test_missing_secret_is_empty(store):
    assert secrets.get_secret("BRAVE_API_KEY") == ""
    assert secrets.has_secret("BRAVE_API_KEY") is False


def test_placeholders_are_rejected(store):
    store.write_text(json.dumps({"api_keys": {
        "BRAVE_API_KEY": "your-brave-key",
        "TAVILY_API_KEY": "***",
        "JINA_API_KEY": "  ",
    }}), encoding="utf-8")
    secrets._cache.clear()
    for name in ("BRAVE_API_KEY", "TAVILY_API_KEY", "JINA_API_KEY"):
        assert secrets.get_secret(name) == "", name
        assert secrets.has_secret(name) is False


def test_set_secret_writes_store_and_environment(store, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    secrets.set_secret("TAVILY_API_KEY", "tvly-new")
    data = json.loads(store.read_text(encoding="utf-8"))
    assert data["api_keys"]["TAVILY_API_KEY"] == "tvly-new"
    assert secrets.get_secret("TAVILY_API_KEY") == "tvly-new"
    assert os.environ["TAVILY_API_KEY"] == "tvly-new"
    mode = stat.S_IMODE(store.stat().st_mode)
    assert mode & 0o077 == 0, oct(mode)


def test_set_secret_preserves_other_keys(store):
    secrets.set_secret("BRAVE_API_KEY", "brave-new")
    data = json.loads(store.read_text(encoding="utf-8"))
    assert data["api_keys"]["EXA_API_KEY"] == "exa-from-settings"
    assert data["api_keys"]["BRAVE_API_KEY"] == "brave-new"


def test_blank_value_removes_secret(store):
    secrets.set_secret("EXA_API_KEY", "")
    assert secrets.get_secret("EXA_API_KEY") == ""
    data = json.loads(store.read_text(encoding="utf-8"))
    assert "EXA_API_KEY" not in data["api_keys"]


def test_mask_never_leaks(store, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("EXA_API_KEY", "abcdef1234567890")
    masked = secrets.mask("EXA_API_KEY")
    assert masked.startswith("abcd")
    assert "1234567890" not in masked
    assert secrets.mask("BRAVE_API_KEY") == ""


def test_masked_suffix_is_placeholder():
    assert secrets._is_placeholder("gsk_***")
    assert secrets._is_placeholder("nvap***")
    assert not secrets._is_placeholder("gsk_realkeyvalue")


def test_declared_keys_cover_registry():
    from sources.router import _SOURCE_API_KEYS

    for tool, env_name in _SOURCE_API_KEYS.items():
        if env_name is None:
            continue
        assert env_name in secrets.KNOWN_KEYS, f"{tool}: {env_name} inconnue du resolveur"


def test_get_secret_pool_ordre_dedup_placeholders(store, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("YOUCOM_API_KEY", "k1")
    monkeypatch.setenv("YOUCOM_API_KEY_2", "k2")
    monkeypatch.setenv("YOUCOM_API_KEY_3", "k2")
    monkeypatch.setenv("YOUCOM_API_KEY_4", "your-key-here")
    assert secrets.get_secret_pool("YOUCOM_API_KEY") == ["k1", "k2"]
