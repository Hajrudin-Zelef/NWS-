"""
Contrats UI du dashboard admin — lisibilité mobile et rendu des graphes.

Même approche que test_observability_ui / test_corpus_ui : pas de navigateur en
CI, on verrouille par des assertions statiques les invariants qui ont cassé en
production (graduations d'axe dupliquées, donut à 0 %, KPI empilés, sparkline
plate, double carte vide).
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADMIN = ROOT / "admin"


def _css() -> str:
    return (ADMIN / "premium.css").read_text(encoding="utf-8")


def _activity() -> str:
    return (ADMIN / "js" / "activity.js").read_text(encoding="utf-8")


def _dashboard() -> str:
    return (ADMIN / "js" / "dashboard.js").read_text(encoding="utf-8")


def test_mobile_kpi_grid_is_two_compact_columns():
    css = _css()
    block = re.search(r"@media\s*\(max-width:\s*640px\)\s*\{(.*?)\n\}", css, re.S)
    assert block, "règle mobile 640px absente"
    rules = block.group(1)
    assert re.search(r"\.act-kpis\s*\{[^}]*repeat\(2,\s*1fr\)", rules)
    # les cartes doivent être plus compactes qu'en desktop
    compact = re.search(r"\.act-kpi\s*\{([^}]*)\}", rules)
    assert compact and re.search(r"padding:\s*(8|10|12)px", compact.group(1))


def test_chart_axis_uses_integer_ticks():
    js = _activity()
    assert re.search(r"function actNice\s*\(", js), "actNice() manquant"
    bars = js.split("function actBars", 1)[1]
    assert "actNice(" in bars, "actBars n'utilise pas actNice()"
    # plus d'étiquettes calculées par max*t/4 (0,25 -> arrondi 0)
    assert "max * t / 4" not in bars


def test_chart_uses_narrow_viewbox_on_mobile():
    bars = _activity().split("function actBars", 1)[1]
    assert re.search(r"innerWidth\s*<\s*640", bars), "pas de viewBox adapté au mobile"


def test_sparkline_is_skipped_when_series_is_flat():
    js = _activity()
    body = js.split("function actSpark", 1)[1].split("function actDelta", 1)[0]
    assert re.search(r"\.some\s*\(", body), "une série plate doit être ignorée"


def test_donut_does_not_paint_a_cap_at_zero():
    js = _dashboard()
    body = js.split("function dashDonut", 1)[1].split("function dashKpi", 1)[0]
    assert "p > 0 ?" in body, "stroke-linecap doit être conditionné à p > 0"


def test_donut_percent_has_no_needless_decimal():
    js = _dashboard()
    assert "c.okRate.toFixed(1)" not in js, "100,0 % au lieu de 100 %"
    assert "actPct(c.okRate)" in js, "le libellé du donut doit passer par actPct()"
    assert "actPct(c.cacheRate)" in js, "le libellé du donut cache doit passer par actPct()"


def test_empty_llm_panels_are_collapsed():
    assert "noLlm" in _dashboard(), "Tokens/Coût vides doivent être fusionnés"


def test_dashboard_does_not_duplicate_metric_colors_on_sparklines():
    js = _dashboard()
    kpis = js.split("const kpis", 1)[1].split("].join('')", 1)[0]
    for color in ("#3b82f6", "#a855f7", "#f59e0b", "#14b8a6", "#64748b"):
        assert color not in kpis, f"sparkline encore colorée arbitrairement ({color})"
