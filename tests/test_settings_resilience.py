"""
settings.json illisible (droits, montage) : le chat ne doit jamais tomber.

Constate le 2026-11-20 : settings.json passe en root:600, `_load_settings` ne
rattrapait pas l'OSError, et chaque POST /chat renvoyait 500.
"""

import json

from core import settings


def _reset(monkeypatch, path=None):
    monkeypatch.setattr(settings, "_settings_cache", {})
    monkeypatch.setattr(settings, "_settings_mtime", 0)
    monkeypatch.setattr(settings, "_settings_last_check", 0.0)
    if path is not None:
        monkeypatch.setattr(settings, "_SETTINGS_FILE", str(path))


def _deny(_path):
    raise PermissionError(13, "Permission denied")


def test_permission_error_returns_defaults(monkeypatch):
    """Un fichier illisible ne remonte pas : on repart des valeurs par defaut."""
    monkeypatch.setattr(settings.os.path, "getmtime", _deny)
    _reset(monkeypatch)

    assert settings._load_settings() == {}
    assert settings._get_setting("chat", "model", "fallback") == "fallback"


def test_permission_error_keeps_previous_cache(monkeypatch):
    """Le cache precedent reste servi au lieu d'etre vide."""
    monkeypatch.setattr(settings.os.path, "getmtime", _deny)
    _reset(monkeypatch)
    monkeypatch.setattr(settings, "_settings_cache", {"ai": {"search_speed": "fast"}})

    assert settings._load_settings() == {"ai": {"search_speed": "fast"}}


def test_valid_file_still_loads(monkeypatch, tmp_path):
    """Le chemin nominal n'est pas casse par le garde-fou."""
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"chat": {"model": "eco"}}), encoding="utf-8")
    _reset(monkeypatch, path)

    assert settings._get_setting("chat", "model") == "eco"
