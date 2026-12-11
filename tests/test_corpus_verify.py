"""
Tests du moteur de verification du corpus.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sources import corpus, corpus_verify


GOOD = """---
id: demo/%s
title: "%s"
domain: reseau
role: reference
task: guide
keywords: ["%s"]
source: docs/RAG/demo.md
source_lines: [1, 20]
---

%s
"""


def _good(key: str, title: str) -> str:
    return GOOD % (key, title, key, ("Contenu suffisamment long pour passer le seuil minimal. " * 8))


def _tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    base = tmp_path / "corpus"
    overlay = tmp_path / "overlay"
    (base / "demo").mkdir(parents=True)
    overlay.mkdir()
    monkeypatch.setattr(corpus, "CORPUS_DIR", base)
    monkeypatch.setattr(corpus, "CORPUS_OVERLAY_DIR", overlay)
    monkeypatch.setattr(corpus, "INDEX_PATH", tmp_path / "index.sqlite")
    monkeypatch.setattr(corpus, "_ready", False)
    monkeypatch.setattr(corpus, "_chunks", 0)
    return base, overlay


def _build():
    corpus.build_index(force=True)


def test_clean_corpus_has_no_error(tmp_path, monkeypatch):
    base, overlay = _tree(tmp_path, monkeypatch)
    (base / "demo" / "a.md").write_text(_good("a", "Kimi K3"), encoding="utf-8")
    (base / "demo" / "b.md").write_text(_good("b", "MikroTik VLAN"), encoding="utf-8")
    _build()
    report = corpus_verify.verify()
    assert report["ok"] is True
    assert report["counts"]["error"] == 0
    assert report["checked"] == 2


def test_no_frontmatter_flagged(tmp_path, monkeypatch):
    base, overlay = _tree(tmp_path, monkeypatch)
    (base / "demo" / "legacy.md").write_text(
        "# Titre legacy\n\n" + ("Texte collecte sans frontmatter. " * 12),
        encoding="utf-8",
    )
    _build()
    report = corpus_verify.verify()
    kinds = {issue["kind"] for issue in report["issues"]}
    assert "no_frontmatter" in kinds
    assert report["ok"] is True  # warn, pas error


def test_missing_required_key_flagged(tmp_path, monkeypatch):
    base, overlay = _tree(tmp_path, monkeypatch)
    broken = _good("a", "Titre").replace('title: "Titre"\n', "")
    (base / "demo" / "a.md").write_text(broken, encoding="utf-8")
    _build()
    report = corpus_verify.verify()
    issues = [i for i in report["issues"] if i["kind"] == "missing_key"]
    assert issues and issues[0]["severity"] == "error"
    assert report["ok"] is False


def test_duplicate_id_flagged(tmp_path, monkeypatch):
    base, overlay = _tree(tmp_path, monkeypatch)
    (base / "demo" / "a.md").write_text(_good("same", "A"), encoding="utf-8")
    (base / "demo" / "b.md").write_text(_good("same", "B"), encoding="utf-8")
    _build()
    report = corpus_verify.verify()
    assert any(i["kind"] == "duplicate_id" and i["severity"] == "error" for i in report["issues"])


def test_short_body_flagged(tmp_path, monkeypatch):
    base, overlay = _tree(tmp_path, monkeypatch)
    short = GOOD % ("a", "Court", "court", "Trop court.")
    (base / "demo" / "a.md").write_text(short, encoding="utf-8")
    _build()
    report = corpus_verify.verify()
    assert any(i["kind"] == "short_body" for i in report["issues"])


def test_orphan_tombstone_is_fixable(tmp_path, monkeypatch):
    base, overlay = _tree(tmp_path, monkeypatch)
    (base / "demo" / "a.md").write_text(_good("a", "A"), encoding="utf-8")
    (overlay / "_overlay").mkdir(parents=True)
    (overlay / "_overlay" / "deletions.json").write_text(
        json.dumps({"deleted": [{"path": "demo/absent.md", "at": "2026-11-18", "reason": "x"}]}),
        encoding="utf-8",
    )
    _build()
    report = corpus_verify.verify()
    orphan = [i for i in report["issues"] if i["kind"] == "orphan_tombstone"]
    assert orphan and orphan[0]["fixable"] is True

    fixed = corpus_verify.verify(fix=True)
    assert fixed["fixed"] >= 1
    assert not any(i["kind"] == "orphan_tombstone" for i in fixed["issues"])
    assert "demo/absent.md" not in corpus.read_deletions()


def test_stale_override_flagged(tmp_path, monkeypatch):
    base, overlay = _tree(tmp_path, monkeypatch)
    (base / "demo" / "a.md").write_text(_good("a", "Version base"), encoding="utf-8")
    (overlay / "demo").mkdir()
    (overlay / "demo" / "a.md").write_text(_good("a", "Version overlay"), encoding="utf-8")
    _build()
    # L'amont change apres l'indexation de la surcharge.
    (base / "demo" / "a.md").write_text(_good("a", "Version base v2"), encoding="utf-8")
    report = corpus_verify.verify()
    assert any(i["kind"] == "stale_override" for i in report["issues"])


def test_issues_persisted_in_index(tmp_path, monkeypatch):
    base, overlay = _tree(tmp_path, monkeypatch)
    (base / "demo" / "a.md").write_text("# sans fm\n\n" + ("texte " * 50), encoding="utf-8")
    _build()
    corpus_verify.verify()
    conn = corpus._connect()
    rows = conn.execute("SELECT kind FROM chunk_issues").fetchall()
    conn.close()
    assert any(row["kind"] == "no_frontmatter" for row in rows)
