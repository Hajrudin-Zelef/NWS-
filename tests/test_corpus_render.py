"""
Contrats du rendu documentaire du corpus (Markdown lisible et structuré).

Vérifie la typographie restaurée (le reset global supprimait marges/indents),
la structure du lecteur (contenu avant historique, fiche métadonnées, sommaire)
et la sûreté du rendu (sanitisation après `marked`, pas de pré-échappement).
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADMIN = ROOT / "admin"


def _css() -> str:
    return (ADMIN / "corpus.css").read_text(encoding="utf-8")


def _state() -> str:
    return (ADMIN / "js" / "corpus" / "state.js").read_text(encoding="utf-8")


def _explorer() -> str:
    return (ADMIN / "js" / "corpus" / "explorer.js").read_text(encoding="utf-8")


def test_markdown_is_parsed_before_being_escaped():
    state = _state()
    assert re.search(r"marked\.parse\((?!escapeHtml)", state), "le markdown doit être parsé tel quel"
    assert "escapeHtml(markdown" not in state, \
        "pré-échapper casse les citations et double-échappe le code"


def test_render_is_sanitized_after_parsing():
    state = _state()
    assert "DOMParser" in state, "sanitisation DOM attendue"
    assert "querySelectorAll" in state
    for blocked in ("script", "iframe", "object", "embed", "form"):
        assert blocked in state, f"balise non bloquée : {blocked}"
    assert "startsWith('on')" in state, "les attributs on* doivent être retirés"
    assert "javascript" in state and "vbscript" in state
    assert "noopener" in state, "liens externes en noopener attendus"


def test_metadata_section_becomes_a_definition_card():
    state = _state()
    assert "md-meta" in state
    assert "metadata" in state.lower(), "détection de la section Metadata attendue"
    assert "tadonn" in state, "variante française attendue"
    assert "<dt" not in state and "createElement('dt')" in state


def test_toc_is_generated_from_headings():
    state = _state()
    assert "md-toc" in state
    assert "h2, h3" in state
    assert "Sommaire" in state


def test_duplicate_h1_is_dropped():
    state = _state()
    assert "corpusStripDuplicateTitle" in state
    assert "h1" in state


def test_reader_shows_content_before_history():
    js = _explorer()
    preview = js.index('id="cx-preview"')
    history = js.index('id="cx-history"')
    assert preview < history, "le document doit précéder l'historique"
    assert js.count("<details") >= 2, "informations et historique doivent être repliables"
    assert "corpus-fold" in js


def test_typography_restores_document_spacing():
    css = _css()
    assert re.search(r"\.corpus-preview\s*\{[^}]*font-size:\s*(15px|0\.9375rem)", css), \
        "corps de texte trop petit sur mobile"
    assert re.search(r"\.corpus-preview\s*\{[^}]*line-height:\s*1\.7", css)
    assert re.search(r"\.corpus-preview p\s*\{[^}]*margin:\s*0 0 1em", css), \
        "les paragraphes doivent être espacés"
    assert re.search(r"\.corpus-preview (ul|ol)[^{]*\{[^}]*padding-left", css), \
        "les listes doivent être indentées"
    assert re.search(r"\.corpus-preview blockquote\s*\{[^}]*border-left", css)
    assert re.search(r"\.corpus-preview pre\s*\{[^}]*overflow", css)
    assert "md-table-wrap" in css
    assert "overflow-wrap: anywhere" in css or "overflow-wrap:anywhere" in css
