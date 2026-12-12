"""
Garde-fou statique : les onglets Observabilité sont présents et branchés.

Pas de navigateur en CI : on vérifie le contrat DOM/JS (ids, handlers, endpoints)
et l'absence d'`except` silencieux côté JS.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _html() -> str:
    return (ROOT / "admin" / "index.html").read_text(encoding="utf-8")


def _js() -> str:
    return (ROOT / "admin" / "js" / "observability.js").read_text(encoding="utf-8")


def test_metrics_page_has_observability_tabs():
    html = _html()
    assert 'id="metrics-tabs"' in html
    tabs = set(re.findall(r'data-mt="([^"]+)"', html))
    assert tabs == {"server", "sources", "budget", "alerts"}
    for name in tabs:
        assert f'id="mt-pane-{name}"' in html


def test_server_tab_exposes_system_health_blocks():
    html = _html()
    assert 'id="mt-pane-server"' in html
    for keep in ("system-kpis", "system-deps", "system-saturation"):
        assert f'id="{keep}"' in html


def test_observability_script_is_loaded_after_activity():
    html = _html()
    activity = html.index("/admin/js/activity.js")
    observability = html.index("/admin/js/observability.js")
    assert activity < observability


def test_module_exposes_required_functions():
    js = _js()
    for name in (
        "obInit",
        "mtTab",
        "obSources",
        "obBudget",
        "obSlow",
        "obAlerts",
        "obSaveThresholds",
    ):
        assert re.search(rf"function {name}\s*\(", js), name


def test_module_calls_expected_endpoints():
    js = _js()
    for path in (
        "/admin/api/activity/sources",
        "/admin/api/activity/budget",
        "/admin/api/activity/slow",
        "/admin/api/activity/alerts",
        "/admin/settings",
    ):
        assert path in js, path


def test_polling_is_stopped_outside_live_tab():
    js = _js()
    assert "stopMetricsPolling" in js
    assert "startMetricsPolling" in js


def test_no_silent_js_catch():
    assert "catch (e) {}" not in _js()
    assert "catch(e){}" not in _js()


def test_css_scopes_act_variables_to_metrics_page():
    css = (ROOT / "admin" / "premium.css").read_text(encoding="utf-8")
    assert "#page-threads,#page-metrics," in css and ".act-drawer{--act-bd:" in css


def test_nav_hook_calls_ob_init_from_premium():
    premium = (ROOT / "admin" / "js" / "premium.js").read_text(encoding="utf-8")
    init = (ROOT / "admin" / "js" / "init.js").read_text(encoding="utf-8")
    assert "obInit" in premium
    assert "metrics: 'page-metrics'" in premium
    assert "obInit" not in init


def test_dashboard_uses_activity_overview():
    html = _html()
    assert 'id="dash-root"' in html
    js = (ROOT / "admin" / "js" / "dashboard.js").read_text(encoding="utf-8")
    assert "/admin/api/activity/overview" in js
    for legacy in ('id="stats-grid"', 'id="health-grid"', 'id="health-status"', 'id="recent-threads"'):
        assert legacy not in html, legacy
    assert 'id="page-dashboard"' in html
