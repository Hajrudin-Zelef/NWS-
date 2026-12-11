"""
Tests du schéma corpus v2 : frontmatter complet + fusion base/overlay.

Aucune écriture hors de `tmp_path`. Aucun acces reseau.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from sources import corpus


FM_FULL = """---
id: demo/a
title: "Kimi K3 — fiche technique"
domain: modeles-ia
role: deep-dive
task: reference
section: "Modeles frontieres"
actors: ["Moonshot AI", "OpenAI"]
dates: ["2026-09-22", "2026-10-01"]
keywords: ["kimi", "k3", "moonshot"]
source: docs/RAG/demo.md
source_anchor: "kimi-k3"
source_lines: [12, 48]
---

Kimi K3 est un modele de Moonshot AI. Il propose un contexte long et un
raisonnement renforce. Les benchmarks publics le placent devant la generation
precedente sur le code et les mathematiques. Sa fenetre de contexte atteint
plusieurs centaines de milliers de tokens, et le modele est disponible via
plusieurs fournisseurs compatibles avec l'API OpenAI.
"""


def _chunk(title: str, keyword: str, body: str) -> str:
    return (
        "---\n"
        'id: demo/%s\n'
        'title: "%s"\n'
        "domain: reseau\n"
        "role: reference\n"
        "task: guide\n"
        'keywords: ["%s"]\n'
        "source: docs/RAG/demo.md\n"
        "source_lines: [1, 10]\n"
        "---\n\n"
        "%s\n" % (keyword, title, keyword, body)
    )


def _make_tree(tmp_path: Path) -> tuple[Path, Path]:
    base = tmp_path / "corpus"
    overlay = tmp_path / "overlay"
    (base / "demo").mkdir(parents=True)
    (base / "demo" / "a.md").write_text(FM_FULL, encoding="utf-8")
    (base / "demo" / "b.md").write_text(
        _chunk("MikroTik VLAN", "mikrotik", "Configuration des VLAN sur RouterOS avec bridge et trunk. " * 8),
        encoding="utf-8",
    )
    (overlay / "demo").mkdir(parents=True)
    (overlay / "_overlay").mkdir(parents=True)
    return base, overlay


def _build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, base: Path, overlay: Path):
    monkeypatch.setattr(corpus, "CORPUS_DIR", base)
    monkeypatch.setattr(corpus, "CORPUS_OVERLAY_DIR", overlay)
    monkeypatch.setattr(corpus, "INDEX_PATH", tmp_path / "index.sqlite")
    monkeypatch.setattr(corpus, "RERANK_URL", "")
    monkeypatch.setattr(corpus, "RERANK_KEY", "")
    monkeypatch.setattr(corpus, "_ready", False)
    monkeypatch.setattr(corpus, "_chunks", 0)
    corpus.build_index(force=True)
    return corpus


def test_parse_chunk_reads_every_frontmatter_field():
    parsed = corpus.parse_chunk(FM_FULL)
    assert parsed["id"] == "demo/a"
    assert parsed["role"] == "deep-dive"
    assert parsed["section"] == "Modeles frontieres"
    assert parsed["actors"] == "Moonshot AI, OpenAI"
    assert parsed["dates"] == "2026-09-22, 2026-10-01"
    assert parsed["source"] == "docs/RAG/demo.md"
    assert parsed["source_anchor"] == "kimi-k3"
    assert parsed["source_lines"] == [12, 48]


def test_schema_is_v2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    base, overlay = _make_tree(tmp_path)
    _build(tmp_path, monkeypatch, base, overlay)
    conn = sqlite3.connect(str(tmp_path / "index.sqlite"))
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
    columns = {row[1] for row in conn.execute("PRAGMA table_info(chunks)")}
    for expected in (
        "doc_id", "role", "section", "actors", "dates", "source",
        "source_anchor", "source_lines", "base_sha", "layer",
        "body_len", "tokens_est",
    ):
        assert expected in columns, expected
    assert conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='collections'"
    ).fetchone()
    assert conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='index_runs'"
    ).fetchone()
    assert conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='chunk_issues'"
    ).fetchone()
    conn.close()


def test_overlay_override_add_and_tombstone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    base, overlay = _make_tree(tmp_path)
    # Surcharge de demo/a.md
    (overlay / "demo" / "a.md").write_text(
        _chunk("Kimi K3 corrige", "kimi", "Version corrigee du chunk Kimi K3 avec un contexte long et raisonne. " * 6),
        encoding="utf-8",
    )
    # Ajout overlay-only
    (overlay / "nouveau").mkdir()
    (overlay / "nouveau" / "c.md").write_text(
        _chunk("Nautobot 3.2", "nautobot", "Nautobot 3.2 apporte de nouvelles fonctionnalites de decouverte reseau. " * 6),
        encoding="utf-8",
    )
    # Tombstone sur demo/b.md
    (overlay / "_overlay" / "deletions.json").write_text(
        json.dumps({"deleted": [{"path": "demo/b.md", "at": "2026-11-18", "reason": "test", "base_sha": ""}]}),
        encoding="utf-8",
    )

    _build(tmp_path, monkeypatch, base, overlay)
    conn = sqlite3.connect(str(tmp_path / "index.sqlite"))
    rows = {
        row[0]: (row[1], row[2])
        for row in conn.execute("SELECT path, layer, title FROM chunks")
    }
    conn.close()

    assert set(rows) == {"demo/a.md", "nouveau/c.md"}
    assert rows["demo/a.md"][0] == "override"
    assert "corrige" in rows["demo/a.md"][1]
    assert rows["nouveau/c.md"][0] == "add"

    status = corpus.status()
    assert status["chunks"] == 2
    assert status["layers"] == {"base": 0, "add": 1, "override": 1, "tombstones": 1}


def test_override_keeps_base_sha(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    base, overlay = _make_tree(tmp_path)
    (overlay / "demo" / "a.md").write_text(
        _chunk("Kimi K3 corrige", "kimi", "Version corrigee du chunk Kimi K3 avec un contexte long et raisonne. " * 6),
        encoding="utf-8",
    )
    _build(tmp_path, monkeypatch, base, overlay)
    conn = sqlite3.connect(str(tmp_path / "index.sqlite"))
    base_sha, layer = conn.execute(
        "SELECT base_sha, layer FROM chunks WHERE path='demo/a.md'"
    ).fetchone()
    conn.close()
    import hashlib
    expected = hashlib.sha256(FM_FULL.encode("utf-8")).hexdigest()
    assert layer == "override"
    assert base_sha == expected


def test_collection_metadata_from_manifest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    base, overlay = _make_tree(tmp_path)
    (base / "manifest.json").write_text(
        json.dumps({
            "corpora": [
                {
                    "corpus": "demo",
                    "title": "Demo Corpus",
                    "source": "docs/RAG/demo.md",
                    "relationship": "base",
                }
            ]
        }),
        encoding="utf-8",
    )
    _build(tmp_path, monkeypatch, base, overlay)
    conn = sqlite3.connect(str(tmp_path / "index.sqlite"))
    row = conn.execute(
        "SELECT title, source, relationship, chunk_count FROM collections WHERE corpus='demo'"
    ).fetchone()
    conn.close()
    assert row == ("Demo Corpus", "docs/RAG/demo.md", "base", 2)
