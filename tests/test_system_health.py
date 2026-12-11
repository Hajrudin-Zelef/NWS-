"""Contrats du collecteur de santé système (cgroup v2 + /proc)."""

from __future__ import annotations

from core import system_health as sh


def test_snapshot_shape(monkeypatch):
    monkeypatch.setattr(sh, "_ping_searxng", lambda: {"ok": None, "ms": None})
    snap = sh.snapshot()
    assert isinstance(snap, dict)
    for key in ("cpu", "memory", "disk", "temperature", "load", "threads",
                "fds", "pids", "concurrency", "deps", "uptime_s"):
        assert key in snap, key
    assert "port" in snap
    assert "pct" in snap["cpu"]
    assert "pct" in snap["memory"]
    assert "pct" in snap["disk"]
    assert "ok" in snap["deps"]["db"]


def test_values_are_plausible(monkeypatch):
    monkeypatch.setattr(sh, "_ping_searxng", lambda: {"ok": None, "ms": None})
    snap = sh.snapshot()
    for section in ("memory", "disk"):
        pct = snap[section].get("pct")
        if pct is not None:
            assert 0 <= pct <= 100, (section, pct)
    cpu = snap["cpu"].get("pct")
    if cpu is not None:
        # Hors conteneur, le % CPU peut dépasser 100 sur un hôte multicœur.
        assert cpu >= 0
    temp = snap.get("temperature")
    if temp:
        assert 0 < temp["c"] < 150


def test_get_health_shape(monkeypatch):
    monkeypatch.setattr(sh, "_ping_searxng", lambda: {"ok": None, "ms": None})
    health = sh.get_health()
    assert "current" in health and "history" in health
    assert isinstance(health["history"], list)
    if health["history"]:
        point = health["history"][-1]
        for key in ("ts", "cpu", "memory", "disk", "temp"):
            assert key in point


def test_endpoint_is_registered_before_the_static_catch_all():
    from routes.admin import router

    paths = [getattr(route, "path", "") for route in router.routes]
    assert "/admin/api/system/health" in paths
    assert paths.index("/admin/api/system/health") < paths.index("/admin/{filename:path}")


def test_endpoint_returns_health_for_admin(monkeypatch):
    import asyncio

    import routes.admin as admin
    import routes.guards as guards

    monkeypatch.setattr(guards, "is_admin_request", lambda request: True)
    result = asyncio.run(admin.system_health(None))
    assert "current" in result and "history" in result
    assert "cpu" in result["current"]
