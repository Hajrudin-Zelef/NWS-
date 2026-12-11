"""
Contrats du module Métriques : santé du serveur (et non trafic API).

Le trafic vit dans Activité API ; Métriques répond à « la machine tient-elle ? »
via /admin/api/system/health (cgroup v2 + /proc, sans psutil).
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADMIN = ROOT / "admin"


def _html() -> str:
    return (ADMIN / "index.html").read_text(encoding="utf-8")


def _metrics() -> str:
    return (ADMIN / "js" / "metrics.js").read_text(encoding="utf-8")


def _css() -> str:
    return (ADMIN / "premium.css").read_text(encoding="utf-8")


def _health() -> str:
    return (ROOT / "core" / "system_health.py").read_text(encoding="utf-8")


def test_live_badge_only_green_after_a_successful_fetch():
    js = _metrics()
    assert "function setMetricsLive" in js
    assert "setMetricsLive(false" in js
    start = js.split("function startMetricsPolling", 1)[1].split("\nfunction ", 1)[0]
    assert "classList.add('connected')" not in start
    assert 'id="metrics-live-text"' in _html()


def test_metrics_use_the_system_health_endpoint():
    js = _metrics()
    assert "/admin/api/system/health" in js
    assert "/admin/api/activity/overview" not in js
    assert 'id="system-kpis"' in _html()
    assert 'id="system-deps"' in _html()
    assert 'id="system-saturation"' in _html()
    assert 'id="system-cache"' in _html()
    assert 'id="system-rate"' in _html()
    assert "renderSystemResources" in js
    assert "api('/metrics')" in js


def test_system_health_collects_resources_without_psutil():
    health = _health()
    for needle in ("cpu.stat", "memory.current", "memory.events", "disk_usage",
                   "thermal_zone", "loadavg", "pids.current", "start_sampler"):
        assert needle in health, needle
    assert "import psutil" not in health
    assert "psutil." not in health


def test_system_health_endpoint_is_protected_and_started():
    admin = (ROOT / "routes" / "admin.py").read_text(encoding="utf-8")
    assert "/admin/api/system/health" in admin
    assert "is_admin_request" in admin
    server = (ROOT / "server.py").read_text(encoding="utf-8")
    assert "start_sampler" in server


def test_metrics_server_tab_has_thresholds_and_dependencies():
    js = _metrics()
    assert "sysStatus" in js
    assert "Base de données" in js and "SearXNG" in js
    assert "OOM kills" in js
    assert "throttled" in js


def test_metrics_ui_keeps_compact_mobile_rules():
    css = _css()
    assert ".metrics-notice[hidden]" in css
    blocks = re.findall(r"@media\s*\(max-width:\s*640px\)\s*\{(.*?)\n\}", css, re.S)
    assert any(".metrics-notice" in b for b in blocks)
