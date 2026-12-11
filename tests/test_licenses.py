"""Notices des composants tiers : collecte et rendu Markdown."""

from __future__ import annotations

from pathlib import Path

from scripts import licenses

ROOT = Path(__file__).resolve().parent.parent


def test_collect_contains_core_packages():
    names = {row["name"].lower() for row in licenses.collect()}
    assert "fastapi" in names
    assert "uvicorn" in names


def test_render_is_a_markdown_table():
    markdown = licenses.render([
        {"name": "Paquet", "version": "1.2.3", "license": "MIT", "home": "https://exemple.fr"},
    ])
    assert "| Paquet | Version | Licence |" in markdown
    assert "| Paquet | 1.2.3 | MIT |" in markdown


def test_third_party_file_lists_fastapi():
    text = (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8")
    assert "fastapi" in text.lower()
    assert "Généré par" in text
