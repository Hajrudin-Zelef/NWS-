"""
Tests de la synchro du corpus depuis un depot git.

Fail-open : un pull en echec ne touche jamais la base courante.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from sources import corpus_sync


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=str(repo), check=True, capture_output=True)


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "demo").mkdir(parents=True)
    (repo / "demo" / "a.md").write_text("# a\n\ncontenu\n", encoding="utf-8")
    (repo / "VERSION").write_text("v2026-11-18\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "test")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


def test_skips_without_git_repo(tmp_path: Path):
    called = []
    result = corpus_sync.sync(tmp_path / "absent", tmp_path / "corpus", reindex=lambda **kw: called.append(kw))
    assert result["ok"] is False
    assert result["skipped"] is True
    assert called == []


def test_reads_version_and_skips_pull_without_remote(tmp_path: Path):
    repo = _repo(tmp_path)
    called = []
    result = corpus_sync.sync(repo, tmp_path / "corpus", reindex=lambda **kw: called.append(kw))
    assert result["ok"] is True
    assert result["version"] == "v2026-11-18"
    assert result["pulled"] is False
    assert called == [{"force": True}]


def test_pull_failure_keeps_corpus_untouched(tmp_path: Path):
    repo = _repo(tmp_path)
    _git(repo, "remote", "add", "origin", str(tmp_path / "introuvable.git"))
    corpus_dir = tmp_path / "corpus"
    corpus_dir.mkdir()
    (corpus_dir / "keep.md").write_text("base actuelle\n", encoding="utf-8")

    called = []
    result = corpus_sync.sync(repo, corpus_dir, reindex=lambda **kw: called.append(kw))
    assert result["ok"] is False
    assert result["pulled"] is False
    assert called == []
    assert (corpus_dir / "keep.md").read_text(encoding="utf-8") == "base actuelle\n"


def test_apply_copies_files_then_reindexes(tmp_path: Path):
    repo = _repo(tmp_path)
    corpus_dir = tmp_path / "corpus"
    called = []
    result = corpus_sync.sync(
        repo, corpus_dir, apply=True, reindex=lambda **kw: called.append(kw)
    )
    assert result["ok"] is True
    assert result["applied"] is True
    assert (corpus_dir / "demo" / "a.md").is_file()
    assert (corpus_dir / "VERSION").read_text(encoding="utf-8").strip() == "v2026-11-18"
    assert called == [{"force": True}]


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0,
                    reason="root ignore les permissions POSIX (chmod 0500)")
def test_apply_refuses_unwritable_corpus(tmp_path: Path):
    repo = _repo(tmp_path)
    corpus_dir = tmp_path / "corpus"
    corpus_dir.mkdir()
    corpus_dir.chmod(0o500)
    try:
        result = corpus_sync.sync(repo, corpus_dir, apply=True, reindex=lambda **kw: None)
        assert result["ok"] is False
        assert "ecriture" in (result.get("error") or "").lower()
    finally:
        corpus_dir.chmod(0o700)
