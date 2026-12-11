"""
Contrats UI mobile du corpus : détail dans un modal natif.

Le lecteur était rendu sous une liste scrollable, hors écran. On le déplace
dans un <dialog> (top layer) : X, backdrop, Échap, bouton retour Android,
focus natif. Le vrai nœud est déplacé, jamais cloné (IDs d'édition uniques).
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADMIN = ROOT / "admin"
MODULES = ADMIN / "js" / "corpus"


def _html() -> str:
    return (ADMIN / "index.html").read_text(encoding="utf-8")


def _css() -> str:
    return (ADMIN / "corpus.css").read_text(encoding="utf-8")


def _module(name: str) -> str:
    return (MODULES / name).read_text(encoding="utf-8")


def _state() -> str:
    return _module("state.js")


def _all_js() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in MODULES.glob("*.js"))


def _media_700(css: str) -> str:
    blocks = re.findall(r"@media\s*\(max-width:\s*700px\)\s*\{(.*?)\n\}", css, re.S)
    assert blocks, "aucun bloc @media(max-width:700px) dans corpus.css"
    return "\n".join(blocks)


def test_modal_is_a_native_dialog():
    html = _html()
    assert re.search(r"<dialog[^>]*id=\"corpus-modal\"", html), "le modal doit être un <dialog> natif"
    assert "id=\"corpus-modal-body\"" in html
    assert "id=\"corpus-modal-title\"" in html


def test_modal_is_accessible_and_has_close_button():
    html = _html()
    assert "aria-modal=\"true\"" in html
    assert "aria-labelledby=\"corpus-modal-title\"" in html
    assert "id=\"corpus-modal-x\"" in html
    assert re.search(r"id=\"corpus-modal-x\"[^>]*aria-label=\"Fermer", html)


def test_modal_is_fullscreen_on_phones():
    rules = _media_700(_css())
    assert re.search(r"\.corpus-modal\s*\{[^}]*padding:\s*0", rules), "le dialog doit coller aux bords"
    assert re.search(r"\.corpus-modal-panel\s*\{[^}]*height:\s*100dvh", rules), "panneau plein écran attendu"
    assert "::backdrop" in _css()


def test_modal_scrolls_body_not_reader():
    css = _css()
    assert re.search(r"\.corpus-modal-body\s*\{[^}]*overflow-y:\s*auto", css)
    assert re.search(r"\.corpus-modal\s+\.corpus-reader\s*\{[^}]*max-height:\s*none", css), \
        "le lecteur ne doit pas avoir son propre scroll dans le modal"


def test_real_reader_node_is_moved_not_cloned():
    state = _state()
    assert "appendChild(panel)" in state
    assert "insertBefore(panel" in state
    assert "innerHTML = panel.innerHTML" not in state, "un clone dupliquerait les IDs d'édition"


def test_close_paths_are_wired():
    state = _state()
    assert "showModal" in state
    assert "addEventListener('close'" in state
    assert "addEventListener('cancel'" in state
    assert "popstate" in state
    assert "event.target === modal" in state  # clic sur le backdrop


def test_dirty_editor_is_protected_on_close():
    assert "Modifications non enregistrées" in _state()


def test_detail_is_revealed_from_both_modules():
    assert _module("collections.js").count("corpusRevealDetail(panel)") >= 2
    assert "corpusRevealDetail(panel)" in _module("explorer.js")


def test_legacy_master_detail_and_back_button_are_gone():
    assert "corpusDetailBack" not in _all_js()
    assert "corpus-back" not in _all_js()
    assert "has-selection" not in _css()
    assert "has-selection" not in _all_js()


def test_mobile_tables_still_fit_without_horizontal_scroll():
    rules = _media_700(_css())
    assert re.search(r"\.corpus-table\s*\{\s*min-width:\s*0", rules)
    assert re.search(r"#corpus-panel-collections[^{]*nth-child\(n\+3\)", rules)
    assert re.search(r"#corpus-panel-explorer[^{]*nth-child\(2\)", rules)
