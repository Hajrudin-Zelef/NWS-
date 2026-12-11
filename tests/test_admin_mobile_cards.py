"""
Contrats UI mobile des autres pages à cartes (hors dashboard).

Même intention que test_dashboard_ui.py : aligner Clés API, Apps, Logs,
Métriques et Corpus sur le rendu mobile du dashboard (grille 2 colonnes,
cartes compactes), et supprimer les cartes vides des classements.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADMIN = ROOT / "admin"


def _css() -> str:
    return (ADMIN / "premium.css").read_text(encoding="utf-8")


def _dashboard() -> str:
    return (ADMIN / "js" / "dashboard.js").read_text(encoding="utf-8")


def _media_640(css: str) -> str:
    blocks = re.findall(r"@media\s*\(max-width:\s*640px\)\s*\{(.*?)\n\}", css, re.S)
    assert blocks, "aucun bloc @media(max-width:640px) dans premium.css"
    return "\n".join(blocks)


def test_grid4_becomes_two_columns_on_phones():
    rules = _media_640(_css())
    assert re.search(r"\.grid\.grid-4\s*\{[^}]*repeat\(2,\s*1fr\)", rules), \
        "les grilles 4 colonnes doivent passer à 2 colonnes, pas 1"


def test_premium_css_is_loaded_after_styles():
    html = (ADMIN / "index.html").read_text(encoding="utf-8")
    assert html.index("premium.css") > html.index("styles.css"), \
        "l'override mobile doit être chargé après styles.css"


def test_stat_cards_are_compact_on_phones():
    rules = _media_640(_css())
    for sel in (".apikeys-stat-card", ".clients-stat-card", ".logs-stat-card"):
        block = re.search(re.escape(sel) + r"\s*\{([^}]*)\}", rules)
        assert block, f"{sel} non compactée"
        assert re.search(r"padding:\s*12px", block.group(1)), sel
    for sel in (".apikeys-stat-value", ".clients-stat-value", ".logs-stat-value"):
        block = re.search(re.escape(sel) + r"\s*\{([^}]*)\}", rules)
        assert block and re.search(r"font-size:\s*20px", block.group(1)), sel


def test_corpus_cards_are_compact_on_phones():
    rules = _media_640(_css())
    assert re.search(r"#corpus-panel-overview[^{]*\.grid-4>\.card\s*\{[^}]*padding:\s*12px", rules)


def test_empty_ranking_cards_are_collapsed():
    js = _dashboard()
    assert "Aucun classement" in js, "état vide global des classements manquant"
    assert re.search(r"\.filter\(\(\[, items\]\) => items\.length\)", js), \
        "les classements vides doivent être filtrés"


def test_error_kpi_sub_label_is_explicit():
    js = _dashboard()
    assert "aucune erreur" in js
    assert "dont " in js and "client (4xx)" in js


def test_ranking_row_bar_is_discreet():
    css = _css()
    block = re.search(r"\.act-toprow-bar\s*\{([^}]*)\}", css)
    assert block, "règle .act-toprow-bar absente"
    assert re.search(r"var\(--act-acc\)\s*8%", block.group(1)), \
        "la barre de fond ne doit plus ressembler à une ligne sélectionnée"
