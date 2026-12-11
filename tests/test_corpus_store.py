"""
Tests de l'overlay du corpus : sandbox de chemins, CRUD, tombstones, git.

Toutes les ecritures restent dans `tmp_path`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sources import corpus, corpus_store
from sources.corpus_store import CorpusPathError


BASE_CHUNK = """---
id: demo/a
title: "Kimi K3"
domain: modeles-ia
task: reference
keywords: ["kimi"]
source: docs/RAG/demo.md
---

%s
""" % ("Kimi K3 est un modele de Moonshot AI avec un contexte long. " * 6)

NEW_CHUNK = """---
id: demo/new
title: "Nouveau chunk"
domain: reseau
task: guide
keywords: ["nouveau"]
source: docs/RAG/demo.md
---

%s
""" % ("Nouveau chunk de demonstration avec suffisamment de contenu. " * 6)


@pytest.fixture()
def roots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    base = tmp_path / "corpus"
    overlay = tmp_path / "overlay"
    (base / "demo").mkdir(parents=True)
    (base / "demo" / "a.md").write_text(BASE_CHUNK, encoding="utf-8")
    overlay.mkdir()
    monkeypatch.setattr(corpus, "CORPUS_DIR", base)
    monkeypatch.setattr(corpus, "CORPUS_OVERLAY_DIR", overlay)
    monkeypatch.setattr(corpus, "INDEX_PATH", tmp_path / "index.sqlite")
    monkeypatch.setattr(corpus_store, "_git_available", lambda: False)
    return base, overlay


def test_rejects_escaping_paths(roots):
    for rel in ("../secret.md", "/etc/passwd", "demo/../../x.md", "demo\\..\\x.md"):
        with pytest.raises(CorpusPathError):
            corpus_store.resolve_chunk_path(rel)


def test_rejects_internal_dirs(roots):
    for rel in ("_overlay/x.md", ".git/x.md"):
        with pytest.raises(CorpusPathError):
            corpus_store.resolve_chunk_path(rel)


def test_write_creates_atomic_file(roots):
    base, overlay = roots
    result = corpus_store.write_chunk("demo/new.md", NEW_CHUNK)
    assert result["layer"] == "add"
    target = overlay / "demo" / "new.md"
    assert target.read_text(encoding="utf-8") == NEW_CHUNK
    assert not list((overlay / "demo").glob("*.tmp"))


def test_write_override_copies_base_sha(roots):
    base, overlay = roots
    result = corpus_store.write_chunk("demo/a.md", NEW_CHUNK)
    assert result["layer"] == "override"
    assert result["base_sha"]
    assert (overlay / "demo" / "a.md").read_text(encoding="utf-8") == NEW_CHUNK
    assert (base / "demo" / "a.md").read_text(encoding="utf-8") == BASE_CHUNK


def test_delete_base_chunk_creates_tombstone(roots):
    base, overlay = roots
    result = corpus_store.delete_chunk("demo/a.md", reason="test")
    assert result["action"] == "tombstone"
    assert (base / "demo" / "a.md").exists()
    deletions = corpus.read_deletions()
    assert "demo/a.md" in deletions
    assert deletions["demo/a.md"]["reason"] == "test"
    assert corpus_store.read_effective("demo/a.md") == (None, None)


def test_delete_overlay_add_removes_file(roots):
    base, overlay = roots
    corpus_store.write_chunk("demo/new.md", NEW_CHUNK)
    result = corpus_store.delete_chunk("demo/new.md")
    assert result["action"] == "removed"
    assert not (overlay / "demo" / "new.md").exists()
    assert "demo/new.md" not in corpus.read_deletions()


def test_restore_base_chunk_removes_tombstone(roots):
    base, overlay = roots
    corpus_store.delete_chunk("demo/a.md")
    assert corpus_store.read_effective("demo/a.md")[1] == (None, None)[1]
    corpus_store.restore_chunk("demo/a.md")
    text, layer = corpus_store.read_effective("demo/a.md")
    assert layer == "base"
    assert text == BASE_CHUNK
    assert "demo/a.md" not in corpus.read_deletions()


def test_restore_override_falls_back_to_base(roots):
    base, overlay = roots
    corpus_store.write_chunk("demo/a.md", NEW_CHUNK)
    assert corpus_store.read_effective("demo/a.md")[1] == "override"
    corpus_store.restore_chunk("demo/a.md")
    text, layer = corpus_store.read_effective("demo/a.md")
    assert layer == "base"
    assert text == BASE_CHUNK


def test_backup_before_overwrite(roots):
    base, overlay = roots
    corpus_store.write_chunk("demo/a.md", NEW_CHUNK)
    second = NEW_CHUNK.replace("Nouveau chunk", "Nouveau chunk v2")
    corpus_store.write_chunk("demo/a.md", second)
    backups = list((overlay / "_overlay" / "backups").rglob("a.md"))
    assert backups, "une sauvegarde doit etre creee avant ecrasement"
    assert backups[0].read_text(encoding="utf-8") == NEW_CHUNK


def test_tombstones_file_is_valid_json(roots):
    base, overlay = roots
    corpus_store.delete_chunk("demo/a.md", reason="doublon")
    marker = overlay / "_overlay" / "deletions.json"
    data = json.loads(marker.read_text(encoding="utf-8"))
    assert data["deleted"][0]["path"] == "demo/a.md"


def test_effective_files_skip_tombstoned(roots):
    corpus_store.delete_chunk("demo/a.md")
    rels = {entry["rel"] for entry in corpus.effective_files()}
    assert "demo/a.md" not in rels


def test_git_commit_created_for_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import shutil
    import subprocess

    if shutil.which("git") is None:
        pytest.skip("git indisponible")
    base = tmp_path / "corpus"
    overlay = tmp_path / "overlay"
    (base / "demo").mkdir(parents=True)
    overlay.mkdir()
    monkeypatch.setattr(corpus, "CORPUS_DIR", base)
    monkeypatch.setattr(corpus, "CORPUS_OVERLAY_DIR", overlay)
    monkeypatch.setattr(corpus, "INDEX_PATH", tmp_path / "index.sqlite")

    assert corpus_store.ensure_git() is True
    corpus_store.ensure_git()  # idempotent, et configure l'identite si besoin
    corpus_store.write_chunk("demo/new.md", NEW_CHUNK)

    log = subprocess.run(
        ["git", "log", "--oneline"], cwd=str(overlay), capture_output=True, text=True
    ).stdout
    assert "add demo/new.md" in log

    name = subprocess.run(
        ["git", "config", "user.name"], cwd=str(overlay), capture_output=True, text=True
    ).stdout.strip()
    assert name


def test_history_records_add_and_edit(roots):
    base, overlay = roots
    corpus_store.write_chunk("demo/a.md", NEW_CHUNK)
    edits = corpus_store.list_history("demo/a.md")
    assert edits and edits[0]["action"] == "override"
    assert edits[0]["before_state"] == "absent"

    second = NEW_CHUNK.replace("Nouveau chunk", "Nouveau chunk v2")
    corpus_store.write_chunk("demo/a.md", second)
    edits = corpus_store.list_history("demo/a.md")
    assert edits[0]["action"] == "override"
    assert edits[0]["before_state"] == "overlay"
    assert edits[1]["before_state"] == "absent"


def test_history_restore_reverts_edit(roots):
    base, overlay = roots
    corpus_store.write_chunk("demo/a.md", NEW_CHUNK)
    second = NEW_CHUNK.replace("Nouveau chunk", "Nouveau chunk v2")
    corpus_store.write_chunk("demo/a.md", second)
    assert corpus_store.read_effective("demo/a.md")[0] == second
    entry_id = corpus_store.list_history("demo/a.md")[0]["id"]

    result = corpus_store.restore_history(entry_id)
    assert result["ok"] is True
    assert corpus_store.read_effective("demo/a.md")[0] == NEW_CHUNK


def test_history_restore_removes_override(roots):
    base, overlay = roots
    corpus_store.write_chunk("demo/a.md", NEW_CHUNK)
    entry_id = corpus_store.list_history("demo/a.md")[0]["id"]
    corpus_store.restore_history(entry_id)
    text, layer = corpus_store.read_effective("demo/a.md")
    assert layer == "base"
    assert text == BASE_CHUNK


def test_history_records_delete_and_restore(roots):
    base, overlay = roots
    corpus_store.delete_chunk("demo/a.md", reason="test")
    entries = corpus_store.list_history("demo/a.md")
    assert entries[0]["action"] == "tombstone"
    entry_id = entries[0]["id"]

    corpus_store.restore_history(entry_id)
    text, layer = corpus_store.read_effective("demo/a.md")
    assert layer == "base"
    assert text == BASE_CHUNK


def test_history_filter_by_path(roots):
    corpus_store.write_chunk("demo/a.md", NEW_CHUNK)
    corpus_store.write_chunk("demo/new.md", NEW_CHUNK)
    only_a = corpus_store.list_history("demo/a.md")
    assert only_a
    assert all(entry["path"] == "demo/a.md" for entry in only_a)


def test_restore_chunk_falls_back_to_history(roots):
    base, overlay = roots
    corpus_store.write_chunk("demo/new.md", NEW_CHUNK)
    corpus_store.delete_chunk("demo/new.md")
    assert corpus_store.read_effective("demo/new.md") == (None, None)

    result = corpus_store.restore_chunk("demo/new.md")
    assert result["action"] == "history_restored"
    text, layer = corpus_store.read_effective("demo/new.md")
    assert layer == "add"
    assert text == NEW_CHUNK


def test_restore_chunk_without_history_raises(roots):
    with pytest.raises(FileNotFoundError):
        corpus_store.restore_chunk("demo/absent.md")


def test_ensure_git_configures_identity_on_existing_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import shutil
    import subprocess

    if shutil.which("git") is None:
        pytest.skip("git indisponible")
    base = tmp_path / "corpus"
    overlay = tmp_path / "overlay"
    (base / "demo").mkdir(parents=True)
    overlay.mkdir()
    monkeypatch.setattr(corpus, "CORPUS_DIR", base)
    monkeypatch.setattr(corpus, "CORPUS_OVERLAY_DIR", overlay)
    subprocess.run(["git", "init", "-q"], cwd=str(overlay), check=True)

    assert corpus_store.ensure_git() is True
    name = subprocess.run(
        ["git", "config", "--local", "user.name"], cwd=str(overlay), capture_output=True, text=True
    ).stdout.strip()
    email = subprocess.run(
        ["git", "config", "--local", "user.email"], cwd=str(overlay), capture_output=True, text=True
    ).stdout.strip()
    assert name == "websearch-corpus"
    assert email

    ignore = (overlay / ".gitignore").read_text(encoding="utf-8")
    assert "_overlay/history/" in ignore
