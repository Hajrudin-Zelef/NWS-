"""Tests du socle infra — résolution et validation du mode de déploiement."""

from __future__ import annotations

import pytest

from infra import mode


def _clear(monkeypatch):
    for name in (
        "NWS_MODE",
        "DATABASE_URL",
        "REDIS_URL",
        "WEB_CONCURRENCY",
        "NWS_INSTANCE_COUNT",
    ):
        monkeypatch.delenv(name, raising=False)


def test_default_is_simple_single_worker(monkeypatch):
    _clear(monkeypatch)
    dep = mode.resolve_mode()
    assert dep.mode == mode.SIMPLE
    assert dep.effective_workers == 1
    assert dep.is_shared is False
    assert mode.validate() is not None


def test_auto_detect_scale_from_backends(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@h:5432/db")
    monkeypatch.setenv("REDIS_URL", "redis://h:6379/0")
    dep = mode.resolve_mode()
    assert dep.mode == mode.SCALE
    assert dep.is_shared is True


def test_explicit_scale_without_backends_fails(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("NWS_MODE", "scale")
    with pytest.raises(SystemExit):
        mode.validate()


def test_explicit_scale_with_sqlite_fails(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("NWS_MODE", "scale")
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///data/nws.db")
    monkeypatch.setenv("REDIS_URL", "redis://h:6379/0")
    with pytest.raises(SystemExit):
        mode.validate()


def test_multi_worker_simple_refused(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("NWS_MODE", "simple")
    monkeypatch.setenv("WEB_CONCURRENCY", "2")
    with pytest.raises(SystemExit):
        mode.validate()


def test_multi_instance_simple_refused(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("NWS_INSTANCE_COUNT", "3")
    with pytest.raises(SystemExit):
        mode.validate()


def test_scale_multi_worker_allowed(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("NWS_MODE", "scale")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@h:5432/db")
    monkeypatch.setenv("REDIS_URL", "redis://h:6379/0")
    monkeypatch.setenv("WEB_CONCURRENCY", "4")
    monkeypatch.setenv("NWS_INSTANCE_COUNT", "2")
    dep = mode.validate()
    assert dep.is_shared is True
    assert dep.effective_workers == 8
