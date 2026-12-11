"""
Secrets en cache : une lecture ratee de settings.json ne doit pas vider les cles.

Constate le 2026-11-20 : settings.json passe en root:600, `_load_store` remettait
le cache a zero, `get_secret("OPENCODE_API_KEY")` echouait, et /chat renvoyait
500 alors que la cle avait deja ete chargee au demarrage.
"""

from types import SimpleNamespace

from core import secrets


class _UnreadablePath:
    def stat(self):
        raise PermissionError(13, "Permission denied")

    def read_text(self, encoding=None):
        raise PermissionError(13, "Permission denied")


class _StatOnlyPath:
    def stat(self):
        return SimpleNamespace(st_mtime=42.0)

    def read_text(self, encoding=None):
        raise PermissionError(13, "Permission denied")


def _seed(monkeypatch):
    monkeypatch.setattr(secrets, "_cache", {"OPENCODE_API_KEY": "cached-key"})
    monkeypatch.setattr(secrets, "_cache_mtime", 1.0)


def test_stat_failure_keeps_cache(monkeypatch):
    _seed(monkeypatch)
    monkeypatch.setattr(secrets, "_SETTINGS_PATH", _UnreadablePath())

    assert secrets.get_secret("OPENCODE_API_KEY") == "cached-key"


def test_read_failure_keeps_cache(monkeypatch):
    _seed(monkeypatch)
    monkeypatch.setattr(secrets, "_SETTINGS_PATH", _StatOnlyPath())

    assert secrets.get_secret("OPENCODE_API_KEY") == "cached-key"
