"""Cookie de session admin : Secure par défaut en production, surchargeable."""

from __future__ import annotations

from routes.admin import _cookie_secure


def test_cookie_secure_follows_environment(monkeypatch):
    monkeypatch.delenv("ADMIN_COOKIE_SECURE", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "production")
    assert _cookie_secure() is True

    monkeypatch.setenv("ENVIRONMENT", "development")
    assert _cookie_secure() is False


def test_cookie_secure_can_be_overridden_for_direct_http(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("ADMIN_COOKIE_SECURE", "false")
    assert _cookie_secure() is False

    monkeypatch.setenv("ADMIN_COOKIE_SECURE", "true")
    assert _cookie_secure() is True
