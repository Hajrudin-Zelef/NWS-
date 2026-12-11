"""
Tests de l'export du corpus vers un depot versionne.

Exclusions : archives, vecteurs, overlay, historique, outils.
Determinisme : deux exports de la meme source produisent le meme manifeste.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from sources import corpus_export


def _source(tmp_path: Path) -> Path:
    root = tmp_path / "corpus"
    (root / "demo" / "sub").mkdir(parents=True)
    (root / "demo" / "a.md").write_text("# a\n\n" + "contenu " * 40, encoding="utf-8")
    (root / "demo" / "sub" / "b.md").write_text("# b\n\n" + "autre " * 40, encoding="utf-8")
    (root / "demo" / "INDEX.md").write_text("# index demo\n", encoding="utf-8")
    (root / "demo" / "manifest.json").write_text('{"corpus": "demo"}', encoding="utf-8")
    (root / "manifest.json").write_text('{"corpora": []}', encoding="utf-8")
    (root / "suggested-questions.yaml").write_text("- question\n", encoding="utf-8")
    (root / "README.md").write_text("racine, hors corpus\n", encoding="utf-8")
    (root / "archive.tar.gz").write_bytes(b"archive")
    (root / "vectors.bin").write_bytes(b"bin")
    (root / "demo" / "d.bin").write_bytes(b"bin")
    (root / "_tools").mkdir()
    (root / "_tools" / "build.py").write_text("print(1)\n", encoding="utf-8")
    (root / "_overlay").mkdir()
    (root / "_overlay" / "deletions.json").write_text('{"deleted": []}', encoding="utf-8")
    return root


def test_plan_excludes_archives_vectors_and_tools(tmp_path: Path):
    root = _source(tmp_path)
    files = corpus_export.plan(root)
    names = {str(path.relative_to(root)) for path in files}
    assert "demo/a.md" in names
    assert "demo/sub/b.md" in names
    assert "demo/INDEX.md" in names
    assert "demo/manifest.json" in names
    assert "manifest.json" in names
    assert "suggested-questions.yaml" in names
    assert "README.md" not in names
    assert not any(name.endswith(".tar.gz") for name in names)
    assert not any(name.endswith(".bin") for name in names)
    assert not any(name.startswith("_tools/") for name in names)
    assert not any(name.startswith("_overlay/") for name in names)


def test_export_copies_expected_files(tmp_path: Path):
    root = _source(tmp_path)
    out = tmp_path / "export"
    result = corpus_export.export(root, out, version="v2026-11-18")
    assert result["ok"] is True
    assert (out / "demo" / "a.md").is_file()
    assert (out / "demo" / "manifest.json").is_file()
    assert (out / "manifest.json").is_file()
    assert (out / "suggested-questions.yaml").is_file()
    assert (out / "VERSION").read_text(encoding="utf-8").strip() == "v2026-11-18"
    assert (out / "CHANGELOG.md").is_file()
    assert (out / "MANIFEST.sha256").is_file()
    assert not (out / "archive.tar.gz").exists()


def test_export_manifest_is_deterministic(tmp_path: Path):
    root = _source(tmp_path)
    first = tmp_path / "export1"
    second = tmp_path / "export2"
    corpus_export.export(root, first, version="v1")
    corpus_export.export(root, second, version="v1")
    assert (first / "MANIFEST.sha256").read_bytes() == (second / "MANIFEST.sha256").read_bytes()


def test_manifest_entries_match_file_hashes(tmp_path: Path):
    root = _source(tmp_path)
    out = tmp_path / "export"
    corpus_export.export(root, out, version="v1")
    for line in (out / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines():
        digest, _, rel = line.partition("  ")
        assert hashlib.sha256((out / rel).read_bytes()).hexdigest() == digest


def test_dry_run_writes_nothing(tmp_path: Path):
    root = _source(tmp_path)
    out = tmp_path / "export"
    result = corpus_export.dry_run(root)
    assert result["files"] > 0
    assert result["bytes"] > 0
    assert not out.exists()


def test_export_refuses_non_empty_without_force(tmp_path: Path):
    root = _source(tmp_path)
    out = tmp_path / "export"
    out.mkdir()
    (out / "stale.txt").write_text("x", encoding="utf-8")
    with pytest.raises(FileExistsError):
        corpus_export.export(root, out)
    result = corpus_export.export(root, out, force=True)
    assert result["ok"] is True


def test_export_refuses_destination_inside_source(tmp_path: Path):
    root = _source(tmp_path)
    with pytest.raises(ValueError):
        corpus_export.export(root, root / "export")


def test_effective_export_respects_override_and_tombstone(tmp_path: Path, monkeypatch):
    from sources import corpus, corpus_store

    base = tmp_path / "corpus"
    overlay = tmp_path / "overlay"
    (base / "demo").mkdir(parents=True)
    (base / "demo" / "a.md").write_text("---\nid: demo/a\ntitle: A\n---\n\nbase A\n", encoding="utf-8")
    (base / "demo" / "b.md").write_text("---\nid: demo/b\ntitle: B\n---\n\nbase B\n", encoding="utf-8")
    (base / "demo" / "manifest.json").write_text(
        '{"corpus": "demo", "chunk_count": 2, "chunks": [{"path": "demo/a.md"}, {"path": "demo/b.md"}]}',
        encoding="utf-8",
    )
    (base / "manifest.json").write_text('{"corpora": []}', encoding="utf-8")
    overlay.mkdir()
    (overlay / "demo").mkdir()
    (overlay / "demo" / "a.md").write_text("---\nid: demo/a\ntitle: A\n---\n\nsurcharge A\n", encoding="utf-8")

    monkeypatch.setattr(corpus, "CORPUS_DIR", base)
    monkeypatch.setattr(corpus, "CORPUS_OVERLAY_DIR", overlay)
    monkeypatch.setattr(corpus, "INDEX_PATH", tmp_path / "index.sqlite")
    corpus_store.delete_chunk("demo/b.md", reason="doublon")

    out = tmp_path / "export"
    result = corpus_export.export_effective(out, version="v2")
    assert result["ok"] is True
    assert "surcharge A" in (out / "demo" / "a.md").read_text(encoding="utf-8")
    assert not (out / "demo" / "b.md").exists()

    manifest = __import__("json").loads((out / "demo" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["chunk_count"] == 1
    assert [entry["path"] for entry in manifest["chunks"]] == ["demo/a.md"]
