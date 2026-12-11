"""
Synchronisation du corpus depuis un depot git.

Fail-open : tant que le `git pull --ff-only` n'a pas reussi, la base courante
n'est pas touchee. Le depot peut etre soit la base elle-meme (checkout), soit
une copie de travail que l'on recopie (`apply=True`).

Aucun push, aucune suppression : ce module ne fait que tirer et reindexer.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

from sources import corpus_export
import logging
logger = logging.getLogger("websearch-agent")



def _run(repo: Path, *args: str, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=str(repo), capture_output=True, text=True, timeout=timeout
    )


def _read_version(repo: Path) -> str:
    try:
        return (repo / "VERSION").read_text(encoding="utf-8").strip() or "unknown"
    except OSError:
        logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_sync.py:31"}})
        return "unknown"


def sync(
    repo: Path,
    corpus_dir: Path,
    *,
    apply: bool = False,
    reindex: Callable[..., Any] | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    """Tire le depot puis (optionnellement) recopie vers la base et reindexe."""
    repo = Path(repo).resolve()
    corpus_dir = Path(corpus_dir)
    if not (repo / ".git").is_dir():
        return {"ok": False, "skipped": True, "error": "depot git absent", "version": "unknown"}

    version = _read_version(repo)
    has_remote = False
    try:
        remotes = _run(repo, "remote", timeout=15)
        has_remote = remotes.returncode == 0 and bool(remotes.stdout.strip())
    except (OSError, subprocess.SubprocessError) as exc:
        logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_sync.py:54"}})
        return {"ok": False, "pulled": False, "error": str(exc), "version": version}

    pulled = False
    if has_remote:
        try:
            pull = _run(repo, "pull", "--ff-only", timeout=timeout)
        except (OSError, subprocess.SubprocessError) as exc:
            logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_sync.py:61"}})
            return {"ok": False, "pulled": False, "error": str(exc), "version": version}
        if pull.returncode != 0:
            return {
                "ok": False,
                "pulled": False,
                "error": (pull.stderr or pull.stdout).strip()[:400],
                "version": version,
            }
        pulled = True
        version = _read_version(repo)

    applied = False
    if apply and repo != corpus_dir.resolve():
        try:
            corpus_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_sync.py:77"}})
            return {"ok": False, "pulled": pulled, "error": str(exc), "version": version}
        if not os.access(corpus_dir, os.W_OK):
            return {
                "ok": False,
                "pulled": pulled,
                "error": "ecriture impossible dans le corpus",
                "version": version,
            }
        for path in corpus_export.plan(repo):
            rel = path.relative_to(repo)
            target = corpus_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
        source_version = repo / "VERSION"
        if source_version.is_file():
            shutil.copy2(source_version, corpus_dir / "VERSION")
        applied = True

    reindexed = False
    reindex_error = ""
    if reindex is not None:
        try:
            reindex(force=True)
            reindexed = True
        except Exception as exc:  # fail-open : les fichiers restent en place
            logger.warning("exception non bloquante ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_sync.py:102"}})
            reindex_error = str(exc)

    result = {
        "ok": not reindex_error,
        "pulled": pulled,
        "applied": applied,
        "reindexed": reindexed,
        "version": version,
    }
    if reindex_error:
        result["error"] = reindex_error
    return result
