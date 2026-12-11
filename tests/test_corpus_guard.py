"""
Garde-fou : un rebuild ne doit jamais vider l'index quand le corpus est absent.

Incident du 2026-11-21 : un process lance hors conteneur (CORPUS_DIR par defaut
= <repo>/corpus, inexistant ; CORPUS_INDEX_PATH = l'index de prod) a supprime
les 19 416 chunks de base en un rebuild. `build_index` refuse desormais la purge.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from sources import corpus

CHUNK = """---
id: demo/a
title: "Demo A"
domain: demo
role: reference
---

""" + "Un contenu suffisamment long pour passer le filtre de taille. " * 10


@pytest.fixture()
def index(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "corpus"
    (root / "demo").mkdir(parents=True)
    (root / "demo" / "a.md").write_text(CHUNK, encoding="utf-8")
    monkeypatch.setattr(corpus, "CORPUS_DIR", root)
    monkeypatch.setattr(corpus, "CORPUS_OVERLAY_DIR", tmp_path / "overlay")
    monkeypatch.setattr(corpus, "INDEX_PATH", tmp_path / "index.sqlite")
    monkeypatch.setattr(corpus, "_ready", False)
    monkeypatch.setattr(corpus, "_chunks", 0)
    monkeypatch.delenv("RAG_ALLOW_EMPTY_CORPUS", raising=False)
    assert corpus.build_index(force=True)["chunks"] == 1
    return tmp_path / "index.sqlite"


def _count(db: Path) -> int:
    conn = sqlite3.connect(db)
    try:
        return conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    finally:
        conn.close()


def test_rebuild_refuse_quand_corpus_absent(
    index: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(corpus, "CORPUS_DIR", tmp_path / "absent")
    result = corpus.build_index(force=True)
    assert result["ok"] is False
    assert result["blocked"] is True
    assert _count(index) == 1  # rien n'a ete supprime

    conn = sqlite3.connect(index)
    try:
        trigger, chunks, error = conn.execute(
            "SELECT trigger, chunks, error FROM index_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
    finally:
        conn.close()
    assert trigger == "manual"
    assert chunks == 1
    assert "index preserve" in error


def test_rebuild_refuse_quand_corpus_devient_vide(
    index: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    empty = tmp_path / "vide"
    empty.mkdir()
    monkeypatch.setattr(corpus, "CORPUS_DIR", empty)
    result = corpus.build_index(force=True)
    assert result["ok"] is False
    assert _count(index) == 1


def test_echappement_explicite_autorise_la_purge(
    index: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(corpus, "CORPUS_DIR", tmp_path / "absent")
    monkeypatch.setenv("RAG_ALLOW_EMPTY_CORPUS", "1")
    result = corpus.build_index(force=True)
    assert result["ok"] is True
    assert result["removed"] == 1
    assert _count(index) == 0
