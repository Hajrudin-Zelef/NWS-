"""
Contrats de répartition des rôles entre Dashboard, Activité, Métriques et Logs.

- Dashboard : synthèse + liens, plus d'onglets de détail.
- Activité : trafic API, appels lents, journal des appels (pas les conversations).
- Métriques : santé serveur/sources/budget/alertes (pas le trafic).
- Logs : journaux système, avec un lien vers les appels API.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADMIN = ROOT / "admin"


def _html() -> str:
    return (ADMIN / "index.html").read_text(encoding="utf-8")


def _js(name: str) -> str:
    return (ADMIN / "js" / name).read_text(encoding="utf-8")


def test_dashboard_is_a_summary_with_links():
    js = _js("dashboard.js")
    assert "DASH_TABS" not in js
    assert "dashTab(" not in js
    assert "dashHealthStrip" in js
    assert "/admin/api/system/health" in js
    for target in ("metrics", "chat"):
        assert f"dashGo('{target}')" in js, target
    assert "premiumNavigate('logs')" in js
    assert "premiumNavigate('activity')" in js
    assert "function dashGo" in js
    assert "function navigate" in _js("init.js"), "navigate() doit exister"


def test_activity_owns_slow_calls_and_call_journal():
    html = _html()
    js = _js("activity.js")
    assert 'data-tab="slow"' in html
    assert "Appels lents" in html
    assert 'data-tab="convs"' not in html
    assert "Journal des appels" in html
    assert "async function actSlow" in js
    assert "/admin/api/activity/slow" in js


def test_logs_and_service_link_to_the_owner_modules():
    html = _html()
    assert "navigate('threads')" in html, "lien Logs -> Activité manquant"
    assert "Santé serveur" in html, "lien Service -> Métriques manquant"


def test_metrics_is_not_traffic_analysis():
    js = _js("metrics.js")
    assert "/admin/api/system/health" in js
    assert "/admin/api/activity/overview" not in js
    assert "system-kpis" in _html()
