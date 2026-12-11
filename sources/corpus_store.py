"""
Store de l'overlay du corpus — ecritures sandboxees, tombstones, git.

La base (`CORPUS_DIR`) n'est jamais ecrite. Toute mutation va dans
`CORPUS_OVERLAY_DIR` : ajout, surcharge, ou tombstone. Chaque mutation est
sauvegardee puis (si disponible) committee dans le depot git de l'overlay.

Invariants :
  - un chemin relatif ne peut pas sortir de l'overlay ;
  - ecriture atomique (tempfile + os.replace + fsync) ;
  - une suppression de chunk de base est reversible (tombstone) ;
  - git est best-effort : une erreur git ne fait jamais echouer l'ecriture.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from core.logging_setup import log_event
from sources import corpus

logger = logging.getLogger("websearch-agent.corpus.store")

_lock = threading.Lock()
_GIT_AUTHOR = ("websearch-corpus", "corpus@websearch.local")


class CorpusPathError(ValueError):
    """Chemin refuse : sortie du sandbox ou emplacement interne."""


def _overlay_root() -> Path:
    return Path(corpus.CORPUS_OVERLAY_DIR)


def _base_root() -> Path:
    return Path(corpus.CORPUS_DIR)


def _validate_rel(rel: str) -> str:
    if not isinstance(rel, str) or not rel.strip():
        raise CorpusPathError("chemin vide")
    rel = rel.strip().replace("\\", "/")
    if rel.startswith("/") or "\\" in rel:
        raise CorpusPathError("chemin absolu interdit")
    parts = [part for part in rel.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise CorpusPathError("remontee de repertoire interdite")
    if not parts:
        raise CorpusPathError("chemin vide")
    if parts[0] in ("_overlay", ".git"):
        raise CorpusPathError("emplacement interne reserve")
    if not parts[-1].endswith(".md"):
        raise CorpusPathError("seuls les fichiers .md sont acceptes")
    return "/".join(parts)


def _sandbox(root: Path, rel: str) -> Path:
    root = root.resolve()
    target = (root / rel).resolve()
    if target != root and root not in target.parents:
        raise CorpusPathError("chemin hors du repertoire autorise")
    return target


def resolve_chunk_path(rel: str) -> Path:
    """Chemin d'ecriture (overlay) valide pour `rel`. Leve CorpusPathError."""
    return _sandbox(_overlay_root(), _validate_rel(rel))


def base_path(rel: str) -> Path:
    return _sandbox(_base_root(), _validate_rel(rel))


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha_file(path: Path) -> str:
    try:
        return _sha(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_store.py:91"}})
        return ""


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        os.chmod(tmp, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_store.py:108"}})
            pass
        raise


def _backup(path: Path, rel: str) -> None:
    """Copie de securite avant ecrasement/suppression, sous _overlay/backups."""
    if not path.is_file():
        return
    stamp = time.strftime("%Y%m%d_%H%M%S")
    dest = _overlay_root() / "_overlay" / "backups" / stamp / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, dest)


def _deletions_path() -> Path:
    return _overlay_root() / "_overlay" / "deletions.json"


def _write_deletions(deletions: dict[str, dict[str, Any]]) -> None:
    payload = {"deleted": sorted(deletions.values(), key=lambda item: item.get("path", ""))}
    _atomic_write(_deletions_path(), json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def add_deletion(rel: str, reason: str = "") -> dict[str, Any]:
    rel = _validate_rel(rel)
    base = base_path(rel)
    entry = {
        "path": rel,
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "reason": reason,
        "base_sha": _sha_file(base),
    }
    with _lock:
        deletions = corpus.read_deletions()
        deletions[rel] = entry
        _write_deletions(deletions)
    return entry


def remove_deletion(rel: str) -> bool:
    rel = _validate_rel(rel)
    with _lock:
        deletions = corpus.read_deletions()
        if rel not in deletions:
            return False
        deletions.pop(rel)
        _write_deletions(deletions)
    return True


def read_effective(rel: str) -> tuple[str | None, str | None]:
    """Contenu effectif et couche ('base'|'add'|'override'), ou (None, None)."""
    rel = _validate_rel(rel)
    if rel in corpus.read_deletions():
        return None, None
    overlay_file = _sandbox(_overlay_root(), rel)
    base_file = _sandbox(_base_root(), rel)
    if overlay_file.is_file():
        return overlay_file.read_text(encoding="utf-8", errors="replace"), (
            "override" if base_file.is_file() else "add"
        )
    if base_file.is_file():
        return base_file.read_text(encoding="utf-8", errors="replace"), "base"
    return None, None


# ---------------------------------------------------------------------------
# Historique natif (journal + snapshots) — ne depend pas de git
# ---------------------------------------------------------------------------


def _history_root() -> Path:
    return _overlay_root() / "_overlay" / "history"


def _history_index() -> Path:
    return _history_root() / "index.jsonl"


def _capture_before(rel: str) -> tuple[str | None, str]:
    overlay_file = _sandbox(_overlay_root(), rel)
    if overlay_file.is_file():
        return overlay_file.read_text(encoding="utf-8", errors="replace"), "overlay"
    return None, "absent"


def _record(
    action: str,
    rel: str,
    before: str | None,
    before_state: str,
    reason: str = "",
) -> dict[str, Any]:
    entry_id = "%020d" % time.time_ns()
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    entry = {
        "id": entry_id,
        "action": action,
        "path": rel,
        "at": at,
        "reason": reason,
        "before_state": before_state,
        "before_sha": _sha(before) if before is not None else "",
    }
    directory = _history_root() / entry_id
    _atomic_write(directory / "meta.json", json.dumps(entry, ensure_ascii=False, indent=2) + "\n")
    if before is not None:
        _atomic_write(directory / "before.md", before)
    with _lock:
        index = _history_index()
        index.parent.mkdir(parents=True, exist_ok=True)
        with open(index, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    return entry


def list_history(rel: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    """Entrees d'historique, de la plus recente a la plus ancienne."""
    entries: list[dict[str, Any]] = []
    index = _history_index()
    if index.is_file():
        try:
            for line in index.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_store.py:239"}})
                    continue
        except OSError:
            logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_store.py:241"}})
            entries = []
    if not entries and _history_root().is_dir():
        for meta in _history_root().glob("*/meta.json"):
            try:
                entries.append(json.loads(meta.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_store.py:247"}})
                continue
    if rel:
        normalized = _validate_rel(rel)
        entries = [entry for entry in entries if entry.get("path") == normalized]
    entries.sort(key=lambda entry: entry.get("id", ""), reverse=True)
    return entries[: max(1, int(limit))]


def _write_overlay(rel: str, text: str) -> None:
    target = _sandbox(_overlay_root(), rel)
    with _lock:
        if target.is_file():
            _backup(target, rel)
        _atomic_write(target, text)


def _remove_overlay(rel: str) -> bool:
    target = _sandbox(_overlay_root(), rel)
    with _lock:
        if not target.is_file():
            return False
        _backup(target, rel)
        target.unlink()
        return True


def restore_history(entry_id: str) -> dict[str, Any]:
    """Rejoue l'etat d'avant une mutation. Une entree de restauration est ajoutee."""
    if not entry_id.isdigit():
        raise CorpusPathError("identifiant d'historique invalide")
    directory = _history_root() / entry_id
    meta_file = directory / "meta.json"
    try:
        entry = json.loads(meta_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise FileNotFoundError(entry_id)
    rel = _validate_rel(str(entry.get("path")))
    before_file = directory / "before.md"
    before_text = before_file.read_text(encoding="utf-8") if before_file.is_file() else None

    current, current_state = _capture_before(rel)
    base_exists = _sandbox(_base_root(), rel).is_file()

    if entry.get("before_state") == "overlay":
        if before_text is None:
            raise FileNotFoundError(entry_id)
        _write_overlay(rel, before_text)
    else:
        # Etat precedent : pas de surcharge. On retire la surcharge et/ou le tombstone.
        _remove_overlay(rel)
        if base_exists:
            remove_deletion(rel)

    _record("restore", rel, current, current_state, "restauration de " + entry_id)
    _git_commit("restore %s -> %s" % (rel, entry_id))
    return {"ok": True, "path": rel, "restored": entry_id, "action": "restored"}


def write_chunk(rel: str, text: str, *, message: str | None = None) -> dict[str, Any]:
    """Ecrit un chunk dans l'overlay (ajout ou surcharge)."""
    rel = _validate_rel(rel)
    base_file = _sandbox(_base_root(), rel)
    base_exists = base_file.is_file()
    before, before_state = _capture_before(rel)
    _write_overlay(rel, text)
    layer = "override" if base_exists else "add"
    history = _record(layer, rel, before, before_state, message or "")
    log_event(logger, "corpus.mutation.write", msg="chunk ecrit", path=rel, layer=layer)
    _git_commit(message or "%s %s" % (layer, rel))
    return {
        "path": rel,
        "layer": layer,
        "sha256": _sha(text),
        "base_sha": _sha_file(base_file) if base_exists else "",
        "history": history["id"],
    }


def delete_chunk(rel: str, *, reason: str = "") -> dict[str, Any]:
    """Supprime un chunk. Base -> tombstone reversible ; overlay -> fichier."""
    rel = _validate_rel(rel)
    base_file = _sandbox(_base_root(), rel)
    base_exists = base_file.is_file()
    before, before_state = _capture_before(rel)

    if base_exists:
        _remove_overlay(rel)
        entry = add_deletion(rel, reason)
        _record("tombstone", rel, before, before_state, reason)
        log_event(logger, "corpus.mutation.delete", msg="tombstone pose", path=rel, reason=reason)
        _git_commit("delete (tombstone) %s" % rel)
        return {"action": "tombstone", "path": rel, "deletion": entry}

    if before_state == "overlay":
        _remove_overlay(rel)
        _record("removed", rel, before, before_state, reason)
        log_event(logger, "corpus.mutation.delete", msg="chunk overlay supprime", path=rel, reason=reason)
        _git_commit("delete %s" % rel)
        return {"action": "removed", "path": rel}

    raise FileNotFoundError(rel)


def restore_chunk(rel: str) -> dict[str, Any]:
    """Annule un tombstone, ou retire une surcharge (retour a la base)."""
    rel = _validate_rel(rel)
    before, before_state = _capture_before(rel)

    if remove_deletion(rel):
        _record("restore", rel, before, before_state, "retrait du tombstone")
        log_event(logger, "corpus.mutation.restore", msg="tombstone retire", path=rel)
        _git_commit("restore %s" % rel)
        return {"action": "untombstoned", "path": rel}

    base_file = _sandbox(_base_root(), rel)
    if before_state == "overlay" and base_file.is_file():
        _remove_overlay(rel)
        _record("restore", rel, before, before_state, "retrait de la surcharge")
        _git_commit("reset override %s" % rel)
        return {"action": "override_removed", "path": rel}

    # Ajout supprime : le contenu ne vit plus que dans l'historique.
    for entry in list_history(rel):
        if entry.get("action") == "removed" and entry.get("before_state") == "overlay":
            restore_history(str(entry["id"]))
            return {"action": "history_restored", "path": rel, "restored": entry["id"]}

    raise FileNotFoundError(rel)


# ---------------------------------------------------------------------------
# Git (best-effort)
# ---------------------------------------------------------------------------


def _git_available() -> bool:
    return shutil.which("git") is not None


def _run_git(*args: str) -> subprocess.CompletedProcess[str] | None:
    if not _git_available():
        return None
    try:
        return subprocess.run(
            ["git", *args],
            cwd=str(_overlay_root()),
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("git %s: %s", args[0] if args else "", exc)
        return None


def ensure_git() -> bool:
    """Initialise le depot git de l'overlay si absent. Best-effort."""
    if not _git_available():
        return False
    root = _overlay_root()
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError:
        logger.debug("valeur ignoree", exc_info=True, extra={"event": "exception.suppressed", "fields": {"location": "sources/corpus_store.py:406"}})
        return False
    created = False
    if not (root / ".git").is_dir():
        init = _run_git("init", "-q")
        if init is None or init.returncode != 0:
            return False
        created = True

    # Identite locale : un depot preexistant peut ne pas en avoir, et git
    # refuse alors chaque commit (« Please tell me who you are »).
    name = _run_git("config", "--local", "user.name")
    if name is None or not name.stdout.strip():
        _run_git("config", "--local", "user.name", _GIT_AUTHOR[0])
    email = _run_git("config", "--local", "user.email")
    if email is None or not email.stdout.strip():
        _run_git("config", "--local", "user.email", _GIT_AUTHOR[1])

    ignore = root / ".gitignore"
    wanted = ["_overlay/backups/", "_overlay/history/", "*.tmp"]
    existing = ignore.read_text(encoding="utf-8").splitlines() if ignore.exists() else []
    missing = [line for line in wanted if line not in existing]
    if missing:
        _atomic_write(ignore, "\n".join(existing + missing) + "\n")

    if created:
        _git_commit("initialise overlay")
    return True


def _git_commit(message: str) -> None:
    if not _git_available() or not (_overlay_root() / ".git").is_dir():
        return
    added = _run_git("add", "-A")
    if added is None or added.returncode != 0:
        return
    result = _run_git("commit", "-q", "-m", message)
    if result is not None and result.returncode not in (0, 1):
        logger.warning("git commit a echoue: %s", result.stderr.strip()[:200])
