"""Contrats de l'onglet Alertes : liste compacte + panneau de détail."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _js() -> str:
    return (ROOT / "admin" / "js" / "observability.js").read_text(encoding="utf-8")


def _css() -> str:
    return (ROOT / "admin" / "premium.css").read_text(encoding="utf-8")


def _fn(name: str, stop: str) -> str:
    return _js().split(f"function {name}", 1)[1].split(stop, 1)[0]


def test_alerts_are_a_compact_list_without_inline_messages():
    js = _js()
    assert "function obAlertRow" in js
    assert "obAlertOpen(" in js
    alerts = js.split("async function obAlerts", 1)[1].split("async function obSaveThresholds", 1)[0]
    assert "act-table" not in alerts, "l'ancien tableau d'historique doit disparaître"
    assert "ob-msg" not in alerts, "le message ne doit plus être dans la ligne"
    assert "section('Actives'" in alerts
    assert "section('Historique'" in alerts


def test_alert_opens_a_detail_drawer():
    detail = _fn("obAlertOpen", "async function obAlerts")
    assert "actEnsureDrawer" in detail
    assert "act-drawer" in detail or "act-dh" in detail
    assert "ob-alert-message" in detail
    assert "Seuil" in detail and "Dépassement" in detail
    assert "actCloseDrawer" in detail


def test_alert_rows_collapse_to_two_lines_on_mobile():
    css = _css()
    assert re.search(r"\.ob-alert-row\s*\{[^}]*grid-template-columns", css)
    blocks = re.findall(r"@media\s*\(max-width:\s*640px\)\s*\{(.*?)\n\}", css, re.S)
    assert any("grid-template-areas" in block and "ob-alert-chev" in block for block in blocks), \
        "les lignes d'alerte doivent se replier en 2 lignes sur mobile"


def test_alert_rows_are_sober():
    row = _fn("obAlertRow", "function obAlertOpen")
    assert "ob-alert-dot" in row
    assert "ob-alert-sev" not in row, "plus de badge dans la liste"
    css = _css()
    assert "border-left:3px solid var(--warning)" not in css
    assert "border-left:3px solid var(--danger)" not in css
    assert ".ob-alert-dot.critical" in css
