"""
Tests statiques de l'UI corpus — coherence HTML / JS sans navigateur.

Verifie que chaque handler inline existe, que les onglets correspondent aux
panneaux, et que les modules sont bien charges par la page admin.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "admin" / "index.html"
JS_DIR = ROOT / "admin" / "js"


def _page() -> str:
    html = INDEX.read_text(encoding="utf-8")
    start = html.index('id="page-corpus"')
    end = html.index("<!-- ═══ Models ═══ -->")
    return html[start:end]


def _js() -> str:
    parts = [path.read_text(encoding="utf-8") for path in (JS_DIR / "corpus").glob("*.js")]
    parts.append((JS_DIR / "corpus.js").read_text(encoding="utf-8"))
    return "\n".join(parts)


def test_inline_handlers_are_defined():
    page = _page()
    js = _js()
    calls = set(re.findall(r'on(?:click|change)="([A-Za-z_][A-Za-z0-9_]*)\(', page))
    defined = set(re.findall(r"(?:async\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)", js))
    assert calls, "aucun handler inline detecte"
    assert calls - defined == set()


def test_tabs_match_panels():
    page = _page()
    tabs = set(re.findall(r'data-corpus-tab="([a-z]+)"', page))
    panels = set(re.findall(r'id="corpus-panel-([a-z]+)"', page))
    assert tabs == panels
    assert tabs == {"overview", "collections", "explorer", "search", "health"}


def test_required_ids_present():
    page = _page()
    required = {
        "cv-chunks", "cv-collections", "cv-version", "cv-layer-base", "cv-layer-add",
        "cv-layer-override", "cv-layer-tomb", "corpus-collections-body",
        "cx-q", "cx-collection", "cx-domain", "cx-role", "cx-layer", "cx-body",
        "cx-reader",
        "cs-q", "cs-collection", "cs-limit", "cs-results", "cs-badges",
        "corpus-calib-list", "corpus-calib-summary", "cs-history",
        "ch-badges", "ch-issues", "cx-empty-filter",
        "btn-corpus-rebuild", "btn-corpus-verify", "btn-corpus-fix", "btn-corpus-duplicates", "ch-duplicates",
    }
    ids = set(re.findall(r'id="([^"]+)"', page))
    assert "corpus-toast" not in ids  # toast unifie (T5)
    assert required - ids == set()
    # Elements crees dynamiquement par le lecteur.
    js = _js()
    assert 'id="cx-preview"' in js
    assert 'id="cx-history"' in js


def test_modules_are_loaded():
    html = INDEX.read_text(encoding="utf-8")
    for module in (
        "state.js", "overview.js", "collections.js", "explorer.js", "search.js", "health.js",
    ):
        assert "/admin/js/corpus/" + module in html, module
    assert html.index("/admin/js/corpus/state.js") < html.index("/admin/js/corpus.js")
    assert "function corpusApplyDedup" in _js()
    assert "function corpusClearSearchHistory" in _js()
    assert "corpusApplyDedup" in _js()


def test_service_worker_cache_version_bumped():
    source = (ROOT / "admin" / "service-worker.js").read_text(encoding="utf-8")
    match = re.search(r"SW_VERSION = 'v(\d+)'", source)
    assert match and int(match.group(1)) >= 8


def test_sources_page_exposes_unified_table():
    html = (ROOT / "admin" / "index.html").read_text(encoding="utf-8")
    assert 'id="sources-banner"' in html
    assert 'id="sources-list"' in html
    js = (ROOT / "admin" / "js" / "sources.js").read_text(encoding="utf-8")
    assert "async function testSource" in js
    assert "async function loadSourceHealth" not in js

def test_deepsearch_ui_is_present():
    html = (ROOT / "admin" / "index.html").read_text(encoding="utf-8")
    assert 'id="page-deepsearch"' in html
    for tab in ("ask", "history", "models", "usage", "help"):
        assert f'data-ds-tab="{tab}"' in html, tab
        assert f'data-ds-panel="{tab}"' in html, tab
    js = (ROOT / "admin" / "js" / "deepsearch.js").read_text(encoding="utf-8")
    for fn in ("dsRun", "dsLoadModels", "dsLoadUsage", "dsRenderHistory", "dsRenderHelp"):
        assert f"function {fn}" in js, fn
    assert "catch (e) {}" not in js
    # Journalisé dans api_calls pour relier le feedback aux sources.
    assert "api('/deepsearch', " in js
    assert "marked.parse(escapeHtml(" in js
